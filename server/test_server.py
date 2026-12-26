#!/usr/bin/env python3
"""Prueba automática: crea una sala, entra otro jugador y se mandan datos."""
import asyncio
import json
import os
import struct
import sys

import websockets

WS_URL = os.environ.get("WS_URL", "ws://127.0.0.1:8765")


async def recv_id(ws, want):
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout=10)
        if isinstance(raw, str):
            msg = json.loads(raw)
            if msg.get("t") == want:
                return msg
        else:
            return {"t": "_binary", "raw": raw}


async def run():
    # Anfitrión
    host = await websockets.connect(WS_URL)
    await host.send(json.dumps({"t": "create", "name": "Brayan"}))
    created = await recv_id(host, "created")
    assert created["peer_id"] == 1 and len(created["code"]) == 6, created
    code = created["code"]
    print(f"OK sala creada: {code}")

    # Invitado
    guest = await websockets.connect(WS_URL)
    await guest.send(json.dumps({"t": "join", "code": code.lower(), "name": "Ana"}))
    joined = await recv_id(guest, "joined")
    assert joined["peer_id"] == 2, joined
    seen = await recv_id(host, "player_joined")
    assert seen["peer_id"] == 2, seen
    print("OK invitado entró y el anfitrión lo vio")

    # Datos directo: invitado -> anfitrión
    payload = b"hola desde el juego"
    await guest.send(bytes([1]) + struct.pack(">I", 1) + payload)
    got = await recv_id(host, "_binary")
    raw = got["raw"]
    assert raw[0] == 1 and struct.unpack(">I", raw[1:5])[0] == 2 and raw[5] == 0, raw
    assert raw[6:] == payload, raw
    print("OK mensaje directo invitado -> anfitrión")

    # Datos difusión: anfitrión -> todos
    await host.send(bytes([2]) + b"posicion-ok")
    got = await recv_id(guest, "_binary")
    raw = got["raw"]
    assert struct.unpack(">I", raw[1:5])[0] == 1 and raw[5] == 1 and raw[6:] == b"posicion-ok", raw
    print("OK mensaje en difusión anfitrión -> invitado")

    # Código malo
    stranger = await websockets.connect(WS_URL)
    await stranger.send(json.dumps({"t": "join", "code": "ZZZZZZ", "name": "X"}))
    err = await recv_id(stranger, "error")
    assert "no existe" in err["message"], err
    print("OK código inexistente rechazado")
    await stranger.close()

    # Si sale el anfitrión, la sala se cierra
    await host.close()
    closed = await recv_id(guest, "room_closed")
    print("OK la sala se cerró al salir el anfitrión")
    await guest.close()
    print("TODAS LAS PRUEBAS PASARON")


if __name__ == "__main__":
    asyncio.run(run())
