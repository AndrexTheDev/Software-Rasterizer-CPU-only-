using Godot;

public partial class Main : Node2D
{
    private bool _missionActive = false;
    private float _time = 0.0f;
    private ColorRect[] _movers = new ColorRect[5];

    public override void _Ready()
    {
        var bg = new ColorRect { Name = "Bg" };
        bg.Color = new Color(0.16f, 0.13f, 0.38f);
        bg.Size = new Vector2(900, 500);
        AddChild(bg);

        var title = new Label { Name = "MainLabel", Text = "C# HALBFERTIGES SPIEL - MENÜ" };
        title.Position = new Vector2(175, 105);
        title.AddThemeFontSizeOverride("font_size", 34);
        AddChild(title);

        for (int i = 0; i < 5; i++)
        {
            var sq = new ColorRect();
            sq.Color = new Color(1.0f, 0.62f, 0.12f);
            sq.Size = new Vector2(68, 68);
            sq.Position = new Vector2(170 + i * 120, 345);
            sq.Visible = false;
            AddChild(sq);
            _movers[i] = sq;
        }

        var btn = new Button { Name = "StartButton", Text = "STARTE C# MISSION" };
        btn.Position = new Vector2(300, 235);
        btn.Size = new Vector2(300, 72);
        btn.Pressed += OnStartPressed;
        AddChild(btn);
        GD.Print("[FIXTURE-CS] Main.cs _Ready() wurde ausgeführt!");
    }

    private void OnStartPressed()
    {
        _missionActive = true;
        var lbl = GetNodeOrNull<Label>("MainLabel");
        if (lbl != null)
        {
            lbl.Text = "C# MISSION 1 LÄUFT — Skript aktiv!";
            lbl.Position = new Vector2(155, 70);
        }
        var btn = GetNodeOrNull<Button>("StartButton");
        if (btn != null) btn.Visible = false;
        foreach (var sq in _movers) sq.Visible = true;
        GD.Print("[FIXTURE-CS] C# Button-Event ausgelöst -> Mission läuft!");
    }

    public override void _Process(double delta)
    {
        _time += (float)delta;
        if (_missionActive)
        {
            for (int i = 0; i < _movers.Length; i++)
            {
                _movers[i].Position = new Vector2(170 + i * 120 + Mathf.Sin(_time * 4f + i) * 35, 345 + Mathf.Cos(_time * 3f + i) * 35);
            }
        }
    }
}
