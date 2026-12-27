extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.12, 0.32, 0.48, 1.0)
	bg.size = Vector2(900, 500)
	add_child(bg)
	var lbl := Label.new()
	lbl.text = "DUNGEON LEVEL 1 AKTIV — Tastatureingabe erfolgreich!"
	lbl.position = Vector2(120, 210)
	lbl.add_theme_font_size_override("font_size", 26)
	add_child(lbl)
