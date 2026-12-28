extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.08, 0.12, 0.28, 1.0)
	bg.size = Vector2(800, 450)
	add_child(bg)

	var title := Label.new()
	title.name = "TitleLabel"
	title.text = "ASTRO-WERKSTATT — HAUPTMENÜ"
	title.position = Vector2(120, 90)
	title.add_theme_font_size_override("font_size", 32)
	add_child(title)

	var btn := Button.new()
	btn.name = "StartButton"
	btn.text = "SPIEL STARTEN"
	btn.position = Vector2(280, 210)
	btn.size = Vector2(240, 64)
	btn.pressed.connect(_on_start)
	add_child(btn)

func _on_start() -> void:
	print("[FIXTURE] SPIEL STARTEN gedrueckt -> lade level_one.tscn")
	get_tree().change_scene_to_file("res://level_one.tscn")
