extends Node
## Ejemplo mínimo de uso. Pégalo en el script de tu escena principal
## y conecta los nodos de abajo (botones y etiquetas), o copia la idea suelta.
##
## Nodos esperados en la escena:
##   CanvasLayer
##     Panel
##       VBox
##         NameInput (LineEdit)
##         CodeInput (LineEdit)        <- para escribir el código de 6 caracteres
##         CreateButton (Button) "CREAR SALA"
##         JoinButton (Button) "UNIRSE CON CÓDIGO"
##         StatusLabel (Label)
##         RosterLabel (Label)
##         LeaveButton (Button) "SALIR"

const RelayClientScript := preload("res://RelayClient.gd")

var net: RelayClient

func _ready() -> void:
	net = RelayClientScript.new()
	# CAMBIA ESTA URL por la de tu servidor desplegado. En local deja esta:
	net.server_url = "wss://godot-micro-server.onrender.com"
	add_child(net)

	net.connected_to_relay.connect(func(): _status("Conectado al servidor…"))
	net.disconnected_from_relay.connect(func(): _status("Desconectado del servidor."))
	net.room_created.connect(_on_room_created)
	net.room_joined.connect(_on_room_joined)
	net.player_joined.connect(_on_player_joined)
	net.player_left.connect(_on_player_left)
	net.room_closed.connect(func(): _status("El anfitrión salió. La sala se cerró."))
	net.relay_error.connect(func(m): _status("Error: " + m))
	net.data_received.connect(_on_data)

	$Panel/VBox/CreateButton.pressed.connect(func():
		net.create_room($Panel/VBox/NameInput.text))
	$Panel/VBox/JoinButton.pressed.connect(func():
		net.join_room($Panel/VBox/CodeInput.text, $Panel/VBox/NameInput.text))
	$Panel/VBox/LeaveButton.pressed.connect(func():
		net.leave()
		_status("Saliste de la sala."))

func _on_room_created(code: String, _peer_id: int) -> void:
	_status("Sala creada. Código único: " + code + "  (pásalo a tus amigos)")
	_refresh_roster()

func _on_room_joined(code: String, _peer_id: int, _players: Array) -> void:
	_status("Entraste a la sala " + code)
	_refresh_roster()

func _on_player_joined(peer_id: int, player_name: String, _players: Array) -> void:
	_status("%s entró a la sala (id %d)" % [player_name, peer_id])
	_refresh_roster()

func _on_player_left(peer_id: int, _players: Array) -> void:
	_status("Salió el jugador %d" % peer_id)
	_refresh_roster()

func _on_data(from_peer_id: int, is_broadcast: bool, data: PackedByteArray) -> void:
	var texto := data.get_string_from_utf8()
	print("Recibí de ", from_peer_id, " (difusión=", is_broadcast, "): ", texto)

func _status(msg: String) -> void:
	$Panel/VBox/StatusLabel.text = msg

func _refresh_roster() -> void:
	var lines: Array[String] = []
	for p in net.players:
		var label := "ANFITRIÓN" if int(p["id"]) == 1 else "JUGADOR"
		var who := str(p.get("name", ""))
		if int(p["id"]) == net.peer_id:
			who = "Tú"
		lines.append("● %s %d — %s" % [label, int(p["id"]), who])
	$Panel/VBox/RosterLabel.text = "\n".join(lines)

# --- Lo que mandarías desde tu juego ---
func ejemplo_enviar_posicion(pos: Vector3) -> void:
	# Difundir posición de mi jugador a todos (binariocompacto: 3 floats)
	var bytes := PackedByteArray()
	bytes.resize(12)
	bytes.encode_half(0, pos.x)
	bytes.encode_half(4, pos.y)
	bytes.encode_half(8, pos.z)
	net.broadcast(bytes)

func ejemplo_mandar_mensaje(texto: String) -> void:
	net.broadcast_text(texto)
