extends Node2D

func _ready() -> void:
	# Absichtlicher Parse-Fehler in dieser Zeile (Syntax kaputt):
	var kaputt: = = 42
	print(kaputt)
