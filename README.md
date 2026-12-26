# godot-micro-server

Micro servidor para partidas en Godot 4: crea salas con un **código único de 6 caracteres** (ej. `K7P2QX`) y retransmite los datos entre los jugadores. Sin base de datos, sin cuentas: las salas viven en memoria.

Sirve para jugar por internet entre PC, Android e iPhone/Web, no solo en la misma Wi-Fi (como tu proyecto LAN actual).

## Qué trae

| Archivo | Qué es |
|---|---|
| `server/app.py` | El servidor WebSocket (Python + `websockets`). Código de sala al azar, relay directo/difusión, límite de jugadores, limpieza automática. |
| `server/requirements.txt` / `server/Dockerfile` | Dependencias y contenedor para desplegarlo donde quieras. |
| `server/test_server.py` | Prueba automática: crea sala, entra invitado, manda datos directo y en difusión, rechaza códigos malos. |
| `godot/RelayClient.gd` | Cliente listo para pegar en tu proyecto Godot 4.3+ (también en `.txt` para descargar). |
| `godot/EjemploLobby.gd` | Ejemplo de menú: crear sala, unirse con código, lista de jugadores. |
| `.github/workflows/test.yml` | En cada push a GitHub se corre la prueba del servidor sola. |

## Cómo funciona

1. El anfitrión pulsa **CREAR SALA** → el servidor genera un código único de 6 caracteres. El anfitrión es el jugador `1`.
2. Los demás escriben el código y pulsan **UNIRSE** → entran como `2, 3, 4…`.
3. Durante la partida, cada jugador manda sus datos con `broadcast()` (a todos) o `send_to(peer_id, …)` (a uno). El servidor solo los retransmite; tu juego decide qué significan (posición, disparos, chat…).

Si sale el anfitrión, la sala se cierra. Las salas vacías o con más de 4 horas se borran solas.

## Probarlo en tu PC (local)

```bash
cd server
pip install -r requirements.txt
python app.py
```

Deja `http://127.0.0.1:8765/health` abierto para ver que responde. En otra terminal, la prueba completa:

```bash
python server/test_server.py
```

En Godot, deja `RelayClient.server_url = "ws://127.0.0.1:8765"` y úsalo igual que en internet. Para probar con el teléfono en la misma Wi-Fi, usa la IP local de tu PC (ej. `ws://192.168.1.10:8765`).

## Ponerlo en internet (gratis)

El servidor se despliega tal cual en cualquier servicio que corra Python o Docker. La opción más simple sin tarjeta:

**Render (gratis, se duerme si no se usa):**
1. Sube este repo a tu GitHub.
2. En [render.com](https://render.com) → *New → Web Service* → elige el repo.
3. Tipo: **Background Worker no; Web Service**. Build Command: `pip install -r server/requirements.txt`. Start Command: `python server/app.py`. Puerto: Render ya pone la variable `PORT` solo.
4. Al terminar te da una URL tipo `https://godot-micro-server.onrender.com`.

**Fly.io / Railway / tu propio VPS:** igual, con el `Dockerfile` incluido (`docker build -t micro .` y `docker run -p 8765:8765 micro`).

> Ojo: en Render el plan gratis se duerme tras unos minutos sin uso y la primera conexión puede tardar ~30 s. Para jugar en serio, un VPS chico (1 GB) o Fly.io va mejor.

## Conectarlo en Godot (2 minutos)

1. Copia `godot/RelayClient.gd` (o el `.txt`, renombrado a `.gd`) a tu proyecto, junto a tus scripts.
2. En tu escena principal:

```gdscript
var net := RelayClient.new()
net.server_url = "wss://tu-servidor.onrender.com"   # la URL que te dio el despliegue
add_child(net)
net.room_created.connect(func(code, _id): print("Comparte este código: ", code))
net.join_room("K7P2QX", "Ana")   # para entrar a una sala existente
```

3. Cuando quieras mandar la posición de tu jugador: `net.broadcast(packed_bytes)`.
4. Cuando llegue algo: `net.data_received.connect(_on_data)` — ahí recibes quién lo mandó (`from_peer_id`) y los bytes.

**Importante sobre `wss://`:** fuera de tu PC, la URL debe ser `wss://` (WebSocket seguro). Los servicios de arriba ya dan HTTPS/WSS automático. Si tu juego corre en navegador (exportación Web), Google exige `wss://`; en Android/PC nativo Godot acepta `ws://` local.

## Subirlo a GitHub

Este repo ya es un proyecto git listo para subir. Es el camino más rápido:

1. Crea un token en GitHub: *Settings → Developer settings → Personal access tokens → Fine-grained*, permiso **Contents: Read and write** solo en este repo (o clásico con scope `repo`).
2. En tu PC, dentro de la carpeta:

```bash
git init
git add .
git commit -m "Micro servidor de salas para Godot con código unico"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/godot-micro-server.git
git push -u origin main
```

(Te va a pedir usuario y el token como contraseña.)

O sin terminal: en github.com → *New repository* → nombre `godot-micro-server` → *Upload files* y arrastra todo el contenido de esta carpeta.

O con GitHub CLI, si lo tienes: `gh repo create godot-micro-server --public --source=. --push`

Al subirlo, el workflow de `.github/workflows/` corre `test_server.py` solo y te marca verde si todo pasa.

## Configuración (variables de entorno)

| Variable | Default | Qué hace |
|---|---|---|
| `PORT` | `8765` | Puerto que escucha (Render/Fly ya lo ponen). |
| `HOST` | `0.0.0.0` | Interfaz donde escucha. |
| `MAX_PLAYERS` | `8` | Jugadores por sala. |
| `MAX_MESSAGE_SIZE` | `262144` | Tamaño máximo de un mensaje en bytes. |

## Límites honestos

- Es un *relay*, no un servidor autoritativo: no valida trampas ni guarda partidas. Perfecto para prototipos y partidas entre amigos; si luego quieres ranking o anti-trampas, ahí sí toca backend con cuentas y base de datos.
- Las salas no se guardan: si el servidor se reinicia, se pierden (el código deja de existir). Para un juego entre amigos es lo normal.
- Todavía **no** está conectado al `NetManager.gd` de tu proyecto LAN (`godot_multijugador_3d_completo`): aquel usa el `MultiplayerAPI` de Godot (con autoridad de RPCs), y este micro servidor es un relay de bytes propio. Si quieres, el siguiente paso es adaptar `Main.gd` para que use `RelayClient` como transporte (posiciones/chat por bytes) y mantener tu lobby de Ready/Start tal cual. Pídemelo y te lo dejo integrado en un solo script, como sueles preferir.
