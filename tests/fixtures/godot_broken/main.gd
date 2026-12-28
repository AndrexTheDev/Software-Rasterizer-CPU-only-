extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.14, 0.1, 0.24, 1.0)
	bg.size = Vector2(800, 450)
	add_child(bg)

	var lbl := Label.new()
	lbl.text = "KAPUTTES SPIEL (mit Absicht)"
	lbl.position = Vector2(140, 60)
	lbl.add_theme_font_size_override("font_size", 30)
	add_child(lbl)

	# Absichtlicher Laufzeitfehler: Aufruf einer Methode auf einem null-Objekt
	# -> Godot meldet "SCRIPT ERROR: Invalid call. Nonexistent function ... in base 'Nil'."
	var fehlt := get_node_or_null("DieserKnotenExistiertNicht")
	fehlt.bitte_starte_das_spiel()
