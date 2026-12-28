extends Node2D

var started: bool = false
var t: float = 0.0
var movers: Array = []

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.12, 0.22, 0.42, 1.0)
	bg.size = Vector2(800, 450)
	add_child(bg)
	var title := Label.new()
	title.name = "TitleLabel"
	title.text = "WebExport-Probe: MENÜ"
	title.position = Vector2(180, 120)
	title.add_theme_font_size_override("font_size", 36)
	add_child(title)
	var btn := Button.new()
	btn.name = "StartButton"
	btn.text = "SPIEL STARTEN"
	btn.position = Vector2(300, 230)
	btn.size = Vector2(220, 64)
	btn.pressed.connect(_on_start)
	add_child(btn)
	for i in range(5):
		var m := ColorRect.new()
		m.color = Color(1.0, 0.75, 0.15, 1.0)
		m.size = Vector2(64, 64)
		m.position = Vector2(110 + i * 120, 350)
		m.visible = false
		add_child(m)
		movers.append(m)

func _on_start() -> void:
	started = true
	var lbl := get_node_or_null("TitleLabel") as Label
	if lbl:
		lbl.text = "IM SPIEL - WebExport laeuft!"
		lbl.position = Vector2(150, 50)
	var b := get_node_or_null("StartButton") as Button
	if b:
		b.visible = false
	for m in movers:
		m.visible = true

func _process(delta: float) -> void:
	t += delta
	if started:
		for i in range(movers.size()):
			var m := movers[i] as ColorRect
			m.position = Vector2(100.0 + i * 120.0 + sin(t * 3.0 + i) * 30.0, 340.0 + cos(t * 2.5 + i) * 25.0)
