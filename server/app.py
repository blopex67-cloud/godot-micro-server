#!/usr/bin/env python3
"""Micro servidor de salas para Godot — RelayClient.

Crea salas con un código único de 6 caracteres (ej. K7P2QX) y retransmite
los mensajes binarios entre los jugadores de la misma sala.
No guarda nada en disco: las salas viven en memoria mientras el servidor corre.

Protocolo:
  Cliente -> servidor (texto JSON):
    {"t":"create","name":"Brayan"}
    {"t":"join","code":"K7P2QX","name":"Ana"}
    {"t":"ping"}
  Cliente -> servidor (binario):
    byte 0      : 1 = directo, 2 = difusión (broadcast)
    bytes 1-4   : peer destino (uint32, big-endian) — solo si es directo
    bytes 5..   : payload libre (lo que mande el juego)
  Servidor -> cliente (binario):
    byte 0      : 1 = datos
    bytes 1-4   : peer remitente (uint32 BE)
    byte 5      : 1 si el mensaje era difusión, 0 si era directo
    bytes 6..   : payload
  Servidor -> cliente (texto JSON):
    {"t":"created","code":"K7P2QX","peer_id":1,"is_host":true}
    {"t":"joined","code":"...","peer_id":n,"host_id":1,"players":[...]}
    {"t":"player_joined","peer_id":n,"name":"...","players":[...]}
    {"t":"player_left","peer_id":n}
    {"t":"room_closed"}          (cuando sale el anfitrión)
    {"t":"pong"}
    {"t":"error","message":"..."}
"""
import asyncio
import json
import os
import secrets
import struct
import time

from websockets.asyncio.server import serve, ServerConnection

# Alfabeto sin caracteres confusos (0/O, 1/I/L) para dictar el código por voz.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 6
MAX_PLAYERS = int(os.environ.get("MAX_PLAYERS", "8"))
MAX_MESSAGE_SIZE = int(os.environ.get("MAX_MESSAGE_SIZE", str(256 * 1024)))
ROOM_MAX_LIFETIME = int(os.environ.get("ROOM_MAX_LIFETIME", str(4 * 3600)))  # 4 h

rooms = {}  # code -> {"created": float, "next_id": int, "peers": {id: Client}}
lock = asyncio.Lock()
stats = {"rooms_created": 0, "joins": 0, "messages": 0}


class Client:
    def __init__(self, ws: ServerConnection):
        self.ws = ws
        self.peer_id = 0
        self.name = "Jugador"
        self.room_code = ""


def new_room_code() -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if code not in rooms:
            return code


def normalize_code(raw: str) -> str:
    return "".join(ch for ch in (raw or "").upper() if ch.isalnum())


def room_players(room) -> list:
    return [
        {"id": pid, "name": c.name} for pid, c in sorted(room["peers"].items())
    ]


async def send_json(client: Client, payload: dict) -> None:
    try:
        await client.ws.send(json.dumps(payload))
    except Exception:
        pass


async def send_error(client: Client, message: str) -> None:
    await send_json(client, {"t": "error", "message": message})


async def broadcast(room, payload: dict, exclude_id: int | None = None) -> None:
    for pid, c in list(room["peers"].items()):
        if pid != exclude_id:
            await send_json(c, payload)


async def handle_create(client: Client, data: dict) -> None:
    if client.room_code:
        await send_error(client, "Ya estás en una sala.")
        return
    name = str(data.get("name") or "Anfitrión")[:24]
    async with lock:
        code = new_room_code()
        client.peer_id = 1
        client.name = name
        client.room_code = code
        rooms[code] = {
            "created": time.monotonic(),
            "next_id": 2,
            "peers": {1: client},
        }
    stats["rooms_created"] += 1
    await send_json(
        client,
        {"t": "created", "code": code, "peer_id": 1, "is_host": True, "name": name},
    )


async def handle_join(client: Client, data: dict) -> None:
    if client.room_code:
        await send_error(client, "Ya estás en una sala.")
        return
    code = normalize_code(str(data.get("code") or ""))
    name = str(data.get("name") or "Jugador")[:24]
    async with lock:
        room = rooms.get(code)
        if room is None:
            await send_error(client, "Esa sala no existe. Revisa el código.")
            return
        if len(room["peers"]) >= MAX_PLAYERS:
            await send_error(client, "La sala está llena.")
            return
        peer_id = room["next_id"]
        room["next_id"] += 1
        client.peer_id = peer_id
        client.name = name
        client.room_code = code
        room["peers"][peer_id] = client
        players = room_players(room)
    stats["joins"] += 1
    await send_json(
        client,
        {
            "t": "joined",
            "code": code,
            "peer_id": peer_id,
            "host_id": 1,
            "players": players,
        },
    )
    await broadcast(
        room,
        {"t": "player_joined", "peer_id": peer_id, "name": name, "players": players},
        exclude_id=peer_id,
    )


async def handle_text(client: Client, text: str) -> None:
    try:
        data = json.loads(text)
    except Exception:
        await send_error(client, "JSON inválido.")
        return
    kind = data.get("t")
    if kind == "create":
        await handle_create(client, data)
    elif kind == "join":
        await handle_join(client, data)
    elif kind == "ping":
        await send_json(client, {"t": "pong"})
    else:
        await send_error(client, f"Tipo de mensaje desconocido: {kind}")


async def handle_binary(client: Client, frame: bytes) -> None:
    if not client.room_code or len(frame) < 1:
        await send_error(client, "Primero crea o únete a una sala.")
        return
    room = rooms.get(client.room_code)
    if room is None:
        return
    kind = frame[0]
    stats["messages"] += 1
    if kind == 2:  # difusión a todos menos al remitente
        payload = frame[1:]
        out = struct.pack(">BI B", 1, client.peer_id, 1) + payload
        for pid, c in list(room["peers"].items()):
            if pid != client.peer_id:
                try:
                    await c.ws.send(out)
                except Exception:
                    pass
    elif kind == 1:  # directo a un peer
        if len(frame) < 5:
            await send_error(client, "Mensaje directo inválido.")
            return
        (target_id,) = struct.unpack(">I", frame[1:5])
        target = room["peers"].get(target_id)
        if target is None:
            await send_error(client, f"El jugador {target_id} ya no está en la sala.")
            return
        out = struct.pack(">BI B", 1, client.peer_id, 0) + frame[5:]
        try:
            await target.ws.send(out)
        except Exception:
            pass
    else:
        await send_error(client, "Tipo de frame binario desconocido.")


async def cleanup_client(client: Client) -> None:
    code = client.room_code
    if not code:
        return
    async with lock:
        room = rooms.get(code)
        if room is None:
            return
        room["peers"].pop(client.peer_id, None)
        if not room["peers"]:
            rooms.pop(code, None)
            return
        players = room_players(room)
        others = list(room["peers"].items())
        was_host = client.peer_id == 1
    if was_host:
        # Sin anfitrión la sala se cierra.
        for _, c in others:
            await send_json(c, {"t": "room_closed"})
            try:
                await c.ws.close(code=1001, reason="El anfitrión salió de la sala")
            except Exception:
                pass
        async with lock:
            rooms.pop(code, None)
    else:
        for _, c in others:
            await send_json(
                c,
                {"t": "player_left", "peer_id": client.peer_id, "players": players},
            )
    client.room_code = ""


async def room_reaper() -> None:
    while True:
        await asyncio.sleep(60)
        now = time.monotonic()
        expired = [
            code
            for code, room in list(rooms.items())
            if not room["peers"] or now - room["created"] > ROOM_MAX_LIFETIME
        ]
        for code in expired:
            room = rooms.pop(code, None)
            if room:
                for c in list(room["peers"].values()):
                    await send_json(c, {"t": "room_closed"})
                    try:
                        await c.ws.close(code=1001, reason="Sala expirada")
                    except Exception:
                        pass
                    c.room_code = ""


async def handler(ws: ServerConnection) -> None:
    client = Client(ws)
    try:
        async for raw in ws:
            if isinstance(raw, str):
                await handle_text(client, raw)
            else:
                await handle_binary(client, bytes(raw))
    except Exception:
        pass
    finally:
        await cleanup_client(client)


def process_request(connection, request):
    path = request.path.split("?")[0]
    if path == "/health":
        payload = json.dumps(
            {
                "service": "godot-micro-server",
                "status": "ok",
                "rooms_active": len(rooms),
                "max_players_per_room": MAX_PLAYERS,
            }
        )
        response = connection.respond(200, payload)
        response.headers["Content-Type"] = "application/json"
        return response
    return None  # deja pasar el handshake WebSocket


async def main() -> None:
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "0.0.0.0")
    asyncio.create_task(room_reaper())
    async with serve(
        handler,
        host,
        port,
        process_request=process_request,
        max_size=MAX_MESSAGE_SIZE + 1024,
        ping_interval=20,
        ping_timeout=20,
    ):
        print(f"godot-micro-server escuchando en {host}:{port}", flush=True)
        await asyncio.Future()  # correr para siempre


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
