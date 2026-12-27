extends Node2D

var _frames := 0

func _ready() -> void:
	var l := Label.new()
	l.text = "Bald hängt es hier ...!"
	l.position = Vector2(120, 160)
	add_child(l)

func _process(_delta: float) -> void:
	_frames += 1
	queue_redraw()
	if _frames >= 6:
		print("[HANG-TEST] Starte jetzt absichtlich eine Endlosschleife auf dem Haupt-Thread!")
		while true:
			OS.delay_msec(50)

func _draw() -> void:
	draw_rect(Rect2(0, 0, 640, 360), Color(0.25, 0.4, 0.1))
	draw_circle(Vector2(80 + _frames * 15, 180), 22, Color(1, 0.8, 0.1))
