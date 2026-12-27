extends Node2D

func _ready() -> void:
	# Halbfertiges mobiles Spiel: Startknopf ist ein TouchScreenButton (KEIN Button / BaseButton)!
	var bg := ColorRect.new()
	bg.color = Color(0.08, 0.24, 0.2, 1.0)
	bg.size = Vector2(960, 540)
	add_child(bg)

	var lbl := Label.new()
	lbl.text = "TOUCH-MENÜ: DRÜCKE DEN GRÜNEN FELD-FÄCHER"
	lbl.position = Vector2(170, 120)
	lbl.add_theme_font_size_override("font_size", 28)
	add_child(lbl)

	var im := Image.create(300, 90, false, Image.FORMAT_RGBA8)
	im.fill(Color(0.22, 0.85, 0.35, 1.0))
	var ts := TouchScreenButton.new()
	ts.name = "TouchStart"
	ts.position = Vector2(480, 290)
	ts.texture_normal = ImageTexture.create_from_image(im)
	var r := RectangleShape2D.new()
	r.size = Vector2(300, 90)
	ts.shape = r
	# Nur das Signal "pressed" nutzen (kein unregistrierter InputMap-Action-Name noetig):
	ts.action = ""
	add_child(ts)
	ts.pressed.connect(_on_touch_pressed)

func _on_touch_pressed() -> void:
	print("[FIXTURE] TouchScreenButton gedrueckt -> lade Hafenlevel")
	get_tree().change_scene_to_file("res://level_one.tscn")
