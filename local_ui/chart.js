/* X-Y-Z bubble chart (hand-rolled SVG). Positions/colours only: every number shown comes from the result JSON. */
function renderChart(host, scores, tip) {
  const W = 420, H = 360, m = {l: 48, r: 16, t: 14, b: 44}, pw = W - m.l - m.r, ph = H - m.t - m.b;
  const ns = 'http://www.w3.org/2000/svg';
  const e = (n, a = {}, t) => { const x = document.createElementNS(ns, n); for (const k in a) x.setAttribute(k, a[k]); if (t != null) x.textContent = t; return x; };
  const svg = e('svg', {viewBox: `0 0 ${W} ${H}`, width: '100%', role: 'img', 'aria-label': 'Chart: competition level on the horizontal axis, footfall and convenience on the vertical axis, bubble size and colour show customer fit'});
  const px = v => m.l + v / 100 * pw, py = v => m.t + (1 - v / 100) * ph;
  svg.append(e('rect', {x: m.l, y: m.t, width: pw, height: ph, fill: '#fafbfc', stroke: '#e1e4ea'}));
  svg.append(e('rect', {x: m.l, y: m.t, width: pw / 2, height: ph / 2, fill: '#eaf7ef'}));      // low friction, high pull
  for (const v of [0, 25, 50, 75, 100]) {
    svg.append(e('line', {x1: px(v), x2: px(v), y1: m.t, y2: m.t + ph, stroke: '#e8ebf0'}), e('line', {x1: m.l, x2: m.l + pw, y1: py(v), y2: py(v), stroke: '#e8ebf0'}));
    svg.append(e('text', {x: px(v), y: H - m.b + 16, 'text-anchor': 'middle', 'font-size': 11, fill: '#5d6676'}, v), e('text', {x: m.l - 8, y: py(v) + 4, 'text-anchor': 'end', 'font-size': 11, fill: '#5d6676'}, v));
  }
  svg.append(e('text', {x: m.l + pw / 2, y: H - 8, 'text-anchor': 'middle', 'font-size': 12, fill: '#1b1f27'}, 'Competition level (higher = harder to enter)'));
  const yl = e('text', {transform: `translate(14 ${m.t + ph / 2}) rotate(-90)`, 'text-anchor': 'middle', 'font-size': 12, fill: '#1b1f27'}, 'Footfall & convenience (higher = more walk-in traffic)'); svg.append(yl);
  const ql = (x0, y0, anchor, fill, t) => svg.append(e('text', {x: x0, y: y0, 'text-anchor': anchor, 'font-size': 10.5, fill}, t));
  ql(m.l + 6, m.t + 14, 'start', '#1a8a4a', 'easier entry, stronger pull'); ql(m.l + pw - 6, m.t + 14, 'end', '#8a6d00', 'harder entry, stronger pull');
  ql(m.l + 6, m.t + ph - 8, 'start', '#8a6d00', 'easier entry, weaker pull'); ql(m.l + pw - 6, m.t + ph - 8, 'end', '#b3261e', 'harder entry, weaker pull');
  const x = scores.x_saturation_friction, y = scores.y_infrastructure_pull, z = scores.z_demographic_fit;
  if (x == null || y == null) {
    svg.append(e('text', {x: W / 2, y: H / 2, 'text-anchor': 'middle', 'font-size': 13, fill: '#b26a00'}, 'Chart needs both competition and footfall scores (one is NA)'));
  } else {
    const r = z == null ? 14 : 10 + z / 100 * 20, hue = z == null ? null : Math.round(30 + z / 100 * 100);
    const b = e('circle', {cx: px(x), cy: py(y), r, class: 'bubble', tabindex: 0, fill: z == null ? 'none' : `hsl(${hue} 65% 48% / .75)`, stroke: z == null ? '#8a93a3' : `hsl(${hue} 65% 32%)`, 'stroke-width': 2, 'stroke-dasharray': z == null ? '4 3' : ''});
    b.dataset.tip = 'tip'; svg.append(b); svg._bubble = b;
  }
  host.replaceChildren(svg);
  const show = ev => { const b = svg._bubble; if (!b) return; const r = b.getBoundingClientRect(); tip.show(r.left + r.width / 2, r.top, svg._tipLines); };
  svg._tipLines = null; svg.setTip = lines => { svg._tipLines = lines; if (svg._bubble) { svg._bubble.addEventListener('mouseenter', show); svg._bubble.addEventListener('focus', show); svg._bubble.addEventListener('mouseleave', tip.hide); svg._bubble.addEventListener('blur', tip.hide); } };
  return svg;
}
