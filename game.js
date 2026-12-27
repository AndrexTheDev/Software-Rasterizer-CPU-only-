const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
let running = false, t = 0, score = 0;
document.getElementById('startBtn').addEventListener('click', () => {
  running = true;
  document.getElementById('menu').style.display = 'none';
  console.log('SPIEL LÄUFT JETZT');
});
function draw() {
  t += 0.05;
  ctx.fillStyle = '#10264d';
  ctx.fillRect(0, 0, 800, 500);
  for (let i = 0; i < 60; i++) {
    const sx = (i * 97 + t * 80) % 800;
    const sy = (i * 53) % 500;
    ctx.fillStyle = '#aee3ff';
    ctx.fillRect(800 - sx, sy, 3, 3);
  }
  // Grüne Plattformen / Hindernisse:
  for (let j = 0; j < 5; j++) {
    ctx.fillStyle = '#4ade80';
    ctx.fillRect(100 + j * 140 - (running ? (t * 60) % 140 : 0), 400 - j * 30, 90, 20);
  }
  // Raumschiff:
  const py = 230 + Math.sin(t * 2) * 50;
  ctx.fillStyle = '#f97316';
  ctx.beginPath();
  ctx.moveTo(220, py);
  ctx.lineTo(150, py - 24);
  ctx.lineTo(150, py + 24);
  ctx.closePath();
  ctx.fill();
  if (running) score += 1;
  ctx.fillStyle = '#ffffff';
  ctx.font = '28px sans-serif';
  ctx.fillText('Punkte: ' + score + (running ? '  [LAUFEND]' : '  [MENÜ]'), 28, 44);
  requestAnimationFrame(draw);
}
draw();
