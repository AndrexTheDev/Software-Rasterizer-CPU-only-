extends Node2D

var _t := 0.0
var _roids: Array = []

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.05, 0.18, 0.32, 1.0)
	bg.size = Vector2(800, 450)
	add_child(bg)

	var lbl := Label.new()
	lbl.name = "LevelLabel"
	lbl.text = "HAFEN — LEVEL 1 LÄUFT (Asteroiden unterwegs)"
	lbl.position = Vector2(90, 40)
	lbl.add_theme_font_size_override("font_size", 26)
	add_child(lbl)

	var ship := Polygon2D.new()
	ship.polygon = PackedVector2Array([Vector2(0, -18), Vector2(26, 14), Vector2(-26, 14)])
	ship.color = Color(1.0, 0.55, 0.1)
	ship.position = Vector2(400, 250)
	add_child(ship)

	for i in range(7):
		var r := Polygon2D.new()
		r.polygon = PackedVector2Array([Vector2(-12, -10), Vector2(14, -6), Vector2(9, 13), Vector2(-14, 8)])
		r.color = Color(0.65, 0.7, 0.8)
		r.position = Vector2(80 + i * 100, 120 + (i % 3) * 90)
		add_child(r)
		_roids.append(r)

func _process(delta: float) -> void:
	_t += delta
	for i in range(_roids.size()):
		var r: Node2D = _roids[i]
		r.position.x = 80 + i * 100 + sin(_t * 1.4 + i) * 28
		r.rotation += delta * (0.6 + i * 0.1)
