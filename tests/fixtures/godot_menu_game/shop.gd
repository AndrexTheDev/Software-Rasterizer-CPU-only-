extends Control

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.18, 0.22, 0.12)
	bg.size = Vector2(800, 450)
	add_child(bg)
	var lbl := Label.new()
	lbl.text = "Werkstatt / Hangar (unfertiges Upgrade-Menue)"
	lbl.position = Vector2(40, 30)
	lbl.add_theme_font_size_override("font_size", 24)
	add_child(lbl)
	for i in range(3):
		var b := Button.new()
		b.text = "Upgrade Stufe " + str(i + 1) + " (TODO)"
		b.position = Vector2(60, 110 + i * 85)
		b.size = Vector2(340, 60)
		add_child(b)
