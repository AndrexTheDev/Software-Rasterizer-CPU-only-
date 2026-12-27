extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.25, 0.11, 0.33, 1.0)
	bg.size = Vector2(900, 500)
	add_child(bg)
	var lbl := Label.new()
	lbl.text = "DUNGEON PROD: Nur Tastatur-Start möglich — Leertaste drücken!"
	lbl.position = Vector2(90, 200)
	lbl.add_theme_font_size_override("font_size", 26)
	add_child(lbl)

func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_SPACE or event.keycode == KEY_ENTER or event.is_action_pressed("ui_accept"):
			get_tree().change_scene_to_file("res://level_one.tscn")
