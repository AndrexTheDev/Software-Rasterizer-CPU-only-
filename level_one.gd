extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.1, 0.16, 0.36, 1.0)
	bg.size = Vector2(960, 540)
	add_child(bg)
	var lbl := Label.new()
	lbl.text = "TOUCH HAFEN LEVEL 1 LÄUFT — Gespielt ohne Maustaste-Knopf!"
	lbl.position = Vector2(110, 150)
	lbl.add_theme_font_size_override("font_size", 28)
	add_child(lbl)
