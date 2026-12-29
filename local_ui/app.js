'use strict';
const $ = id => document.getElementById(id);
const S = {runId: null, es: null, count: 0, result: null, sort: {key: null, dir: 'asc'}, q: '', running: false, cfg: {mode: 'live'}, finished: false};
const STAGES = [{k: 'census', t: 'Census & Demographics', d: 'Population and age data'}, {k: 'osm', t: 'OSM Anchors', d: 'Transit, offices, schools, hospitals, parking'},
                {k: 'places', t: 'Google Maps Competitors', d: 'Competitor search'}, {k: 'scoring', t: 'Scoring & Summary', d: 'X-Y-Z scores and summary'}];
const NA = 'NA';

/* ---------- small helpers (all untrusted text goes through textContent) ---------- */
function h(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v; else if (k.startsWith('on')) n.addEventListener(k.slice(2), v); else if (k === 'text') n.textContent = v; else n.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) if (c != null) n.append(c.nodeType ? c : document.createTextNode(String(c)));
  return n;
}
const num = (v, nd = 1) => v == null ? NA : (Number.isInteger(v) ? v.toLocaleString('en-IN') : v.toLocaleString('en-IN', {maximumFractionDigits: nd}));
const safeUrl = u => { try { const x = new URL(u); return (x.protocol === 'https:' || x.protocol === 'http:') ? x.href : null; } catch { return null; } };
const tip = (() => { const t = $('tip'); return {
  show(x, y, lines) { if (!lines) return; t.replaceChildren(...lines.map((l, i) => h(i ? 'div' : 'strong', {text: l}))); t.hidden = false; const w = t.offsetWidth; t.style.left = Math.max(8, Math.min(innerWidth - w - 8, x - w / 2)) + 'px'; t.style.top = Math.max(8, y - t.offsetHeight - 10) + 'px'; },
  hide() { t.hidden = true; } }; })();
async function api(path, opts) {
  const r = await fetch(path, opts); const ct = r.headers.get('content-type') || '';
  const body = ct.includes('json') ? await r.json() : null;
  if (!r.ok) throw new Error((body && (body.detail || body.error)) || ('Request failed (' + r.status + ')'));
  return body;
}

/* ---------- input validation (same rules as the harness) ---------- */
function validate(bt, loc, level = 'pin', area = '') {
  bt = bt.trim(); loc = loc.trim();
  if (bt.length < 1 || bt.length > 60) return 'Business type must be 1-60 characters.';
  if (!/^[\p{L}\p{N}_ &'’\-./,()+]+$/u.test(bt)) return 'Business type contains characters that are not allowed.';
  if (!loc) return 'Enter a 6-digit PIN code or a suburb name.';
  if (/^\d[\d ]*$/.test(loc)) return /^[1-9]\d{5}$/.test(loc.replace(/ /g, '')) ? '' : 'PIN code must be 6 digits and cannot start with 0.';
  if (loc.length < 2 || loc.length > 60 || !/^[\p{L}][\p{L}\p{N}_ .,'’\-]*$/u.test(loc)) return 'Suburb name must be 2-60 letters (optionally with a city).';
  if (level === 'area') { area = area.trim(); if (!area) return 'Enter a street, address or landmark, or choose “Whole PIN code area”.'; if (area.length < 2 || area.length > 80 || !/^[\p{L}\p{N}_ .,'’\-/#&()]+$/u.test(area)) return 'Street / address must be 2-80 characters (letters, digits and . , - / # & ( ) only).'; }
  return '';
}
function setError(msg) { const e = $('formError'); e.hidden = !msg; e.textContent = msg || ''; }
function setRunning(on) { S.running = on; $('run').disabled = on; $('cancel').hidden = !on; $('bt').disabled = on; $('loc').disabled = on; $('area').disabled = on; document.querySelectorAll('input[name=lvl]').forEach(x => x.disabled = on); }
const level = () => (document.querySelector('input[name=lvl]:checked') || {}).value || 'pin';

/* ---------- progress ---------- */
function resetProgress() {
  $('stages').replaceChildren(...STAGES.map(s => h('li', {class: 'stage', id: 'st-' + s.k, 'data-st': 'pending'}, h('div', {class: 't', text: s.t}), h('div', {class: 's', text: 'Waiting'}), h('div', {class: 'sd muted', text: s.d}))));
  $('log').replaceChildren(); $('runLine').textContent = ''; $('progress').hidden = false;
}
const LABEL = {pending: 'Waiting', running: 'Running…', done: 'Done', partial: 'Partial (some data NA)', failed: 'Failed (NA)'};
function setStage(k, st) {
  const el = $('st-' + k); if (!el) return; el.dataset.st = st;
  const s = el.querySelector('.s'); s.replaceChildren(...(st === 'running' ? [h('span', {class: 'spin'}), 'Running…'] : [LABEL[st]]));
}
function stageWarn(k, msg) { const el = $('st-' + k); if (el) el.append(h('div', {class: 'w', text: msg})); }

function onEvent(ev) {
  S.count++; if (ev.type === 'tool_call' || ev.type === 'tool_result') { $('log').append(h('li', {text: ev.message + (ev.data && ev.data.info && Object.keys(ev.data.info).length ? '  ' + JSON.stringify(ev.data.info) : '')})); return; }
  const st = ev.stage, d = ev.data || {};
  if (ev.type === 'stage_started') {
    if (d.step === 'geocode' || st === 'run') { $('runLine').textContent = ev.message; return; }
    setStage(st, 'running');
  } else if (ev.type === 'layer_done') {
    if (d.step === 'geocode') { $('runLine').textContent = 'Location: ' + (d.display_name || ''); return; }
    if (st === 'scoring') setStage('scoring', 'done'); else setStage(st, d.status === 'ok' ? 'done' : d.status);
  } else if (ev.type === 'warning') {
    if (st === 'run') $('runLine').textContent = ev.message; else stageWarn(st, ev.message);
  } else if (ev.type === 'question') { showQuestion(ev);
  } else if (ev.type === 'result') { S.finished = true; closeStream(); setRunning(false); $('question').hidden = true; $('runLine').textContent = 'Scan complete.'; showResult(ev.data);
  } else if (ev.type === 'error') {
    closeStream(); setRunning(false); S.finished = true;
    if (d.cancelled) { $('progress').hidden = true; setError('Run cancelled.'); } else setError(ev.message);
  }
}
function showQuestion(ev) {
  $('qText').textContent = ev.data.question || ev.message; $('qOptions').replaceChildren(...ev.data.options.map(o => h('button', {type: 'button', onclick: async () => { $('question').hidden = true; try { await api(`/api/scan/${S.runId}/answer`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({answer: o.id})}); } catch (e) { setError(e.message); } }, text: o.label})));
  $('question').hidden = false;
}

/* ---------- streaming ---------- */
function closeStream() { if (S.es) { S.es.close(); S.es = null; } }
function openStream(runId, from = 0) {
  closeStream(); S.es = new EventSource(`/api/scan/${runId}/events?from=${from}`);
  S.es.onmessage = m => { $('conn').hidden = true; onEvent(JSON.parse(m.data)); };
  S.es.addEventListener('end', () => closeStream());
  S.es.onerror = () => { if (S.finished) return; closeStream(); $('conn').hidden = false; };
}
async function startScan(e) {
  e.preventDefault(); setError(''); S.finished = false;
  const sc = $('scenario').value, bt = $('bt').value;
  const loc = sc === 'ambiguous' ? 'demo-ambiguous' : $('loc').value;
  const lvl = level(), bad = validate(bt, loc, lvl, $('area').value); $('area').classList.toggle('bad', /street/i.test(bad)); $('bt').classList.toggle('bad', /Business/.test(bad)); $('loc').classList.toggle('bad', bad && !/Business/.test(bad));
  if (bad) return setError(bad);
  setRunning(true); $('results').hidden = true; $('conn').hidden = true; resetProgress(); S.count = 0;
  try {
    const r = await api('/api/scan', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({business_type: bt.trim(), location: loc.trim(), level: lvl, area: lvl === 'area' ? $('area').value.trim() : '', disable: ['census', 'osm', 'places', 'zero', 'llm'].includes(sc) ? [sc] : []})});
    S.runId = r.run_id; openStream(S.runId, 0);
  } catch (err) { setRunning(false); $('progress').hidden = true; setError(err.message); }
}

/* ---------- results ---------- */
const MEAN = {x_saturation_friction: 'How crowded the market is. Higher = more competition, harder to stand out.', y_infrastructure_pull: 'How many places bring people to the area (offices, schools, hospitals, transit, parking). Higher = more walk-in traffic.', z_demographic_fit: 'How well the local people match your customers. Higher = better fit.'};
const HOW = {x_saturation_friction: 'Based on shops per 10,000 residents, how many are well-reviewed and busy, and nearby substitutes.', y_infrastructure_pull: 'Based on how many of these places sit within the search radius, weighted by what matters for this business.', z_demographic_fit: 'Based on 60% share of residents in your customers\' age group and 40% how densely people live.'};
const WHY = {x_saturation_friction: 'Competitor data unavailable.', y_infrastructure_pull: 'Not enough nearby-place data (OpenStreetMap) came back to score this reliably.', z_demographic_fit: 'Census (WorldPop) data unavailable.'};
const SK = {x_saturation_friction: 'x', y_infrastructure_pull: 'y', z_demographic_fit: 'z'};

function areaLine(r) {
  const ai = r.analysis_area, km2 = ai && ai.area_km2 != null ? ' (about ' + num(ai.area_km2, 1) + ' km²)' : '';
  if (!ai) return h('div', {class: 'muted', text: r.query.resolved.display_name});
  if (ai.level === 'address') return h('div', {}, h('div', {}, h('b', {text: 'Analysis area: '}), (ai.radius_m >= 1000 ? ai.radius_m / 1000 + ' km' : ai.radius_m + ' m') + ' radius (standard) around ' + ai.label + km2), h('div', {class: 'muted', text: 'Inside ' + (ai.parent_label || r.query.location_input) + '. Competitors, population and nearby places are all measured in this area.'}));
  return h('div', {}, h('div', {}, h('b', {text: 'Analysis area: '}), 'whole ' + (ai.parent_label || r.query.location_input) + ' area' + km2),
    ai.fallback_reason ? h('div', {class: 'notes', style: 'margin-top:6px'}, 'Street / address level was not possible: ' + ai.fallback_reason + ' The whole ' + (ai.parent_label || r.query.location_input) + ' area was used instead.') : null,
    h('div', {class: 'muted', text: r.query.resolved.display_name}));
}

function quadrantWhy(r) {
  const x = r.xyz_scores.x_saturation_friction, y = r.xyz_scores.y_infrastructure_pull, si = r.score_inputs, nb = r.neighborhood_summary;
  if (x == null || y == null) return h('p', {class: 'muted', text: 'No quadrant shown because one of the two scores is NA.'});
  const easy = x < 50, strong = y >= 50, label = (easy ? 'Easier entry' : 'Harder entry') + ', ' + (strong ? 'stronger pull' : 'weaker pull');
  const total = Object.values(nb.anchors || {}).reduce((a, v) => a + (v || 0), 0);
  const comp = (easy ? 'Competition is moderate' : 'Competition is heavy') + ` (score ${x}: ${num(si.competitors_direct)} direct competitors, ${num(si.competitors_per_10k, 2)} per 10,000 residents)`;
  const pull = (strong ? 'nearby offices, schools, hospitals and transit bring good walk-in traffic' : 'few nearby offices, schools, hospitals or transit stops bring people to the area') + ` (score ${y}, ${total} such places found${nb.anchor_radius_m ? ' within ' + nb.anchor_radius_m + ' m' : ''})`;
  return h('div', {class: 'verdict', style: 'margin-top:8px'}, h('b', {text: label + '. '}), h('span', {text: comp + ', and ' + pull + '.'}));
}

function showResult(r, isSample = false) {
  S.result = r; S.sort = {key: null, dir: 'asc'}; S.q = '';
  const nb = r.neighborhood_summary, si = r.score_inputs, x = r.xyz_scores, dq = r.data_quality, host = $('results');
  const scoreCard = (k, lbl) => h('div', {class: 'score'}, h('h3', {text: lbl}), h('div', {class: 'n' + (x[k] == null ? ' na' : ''), text: x[k] == null ? NA : x[k]}), h('div', {class: 'm', text: MEAN[k]}), h('div', {class: 'm', style: 'font-size:12px;opacity:.8', text: HOW[k]}),
    x[k] == null ? h('div', {class: 'r', text: WHY[k]}) : (r.xyz_status && r.xyz_status[SK[k]] === 'partial' ? h('div', {class: 'r', text: 'Partial: some inputs are NA.'}) : null));
  const chartHost = h('div');
  const anchors = Object.entries(nb.anchors).map(([k, v]) => h('span', {class: 'chip' + (v == null ? ' na' : '')}, k + ': ' + num(v)));
  const na = n => num(n);
  const names = (lbl, arr) => arr && arr.length ? h('div', {style: 'margin-top:8px'}, h('b', {text: lbl + ': '}), h('span', {text: arr.join(' · ')})) : null;
  const summary = h('div', {class: 'card'}, h('h2', {text: 'Neighborhood summary'}),
    h('div', {class: 'stats'},
      h('div', {class: 'stat'}, h('span', {class: 'muted', text: 'Population'}), h('b', {text: na(nb.population)}), h('span', {class: 'muted', text: 'Density ' + na(nb.density_per_sq_km) + ' / km²'})),
      h('div', {class: 'stat'}, h('span', {class: 'muted', text: 'Likely customers' + (nb.target_age_range ? ' (age ' + nb.target_age_range.min + '–' + nb.target_age_range.max + ')' : '')}), h('b', {text: nb.target_age_share_pct == null ? NA : nb.target_age_share_pct + '% of residents'}), h('span', {class: 'muted', text: (nb.target_age_reason || '') + ' Age mix is estimated at PIN / regional level, not street-level.'})),
      h('div', {class: 'stat'}, h('span', {class: 'muted', text: 'Competitors'}), h('b', {text: na(si.competitors_direct)}), h('span', {class: 'muted', text: 'direct · ' + na(si.competitors_substitute) + ' substitute · ' + na(si.competitors_per_10k, 3) + ' per 10k residents'}))),
    h('div', {class: 'muted', style: 'margin-top:10px', text: 'Infrastructure anchors' + (nb.anchor_radius_m ? ' within ' + nb.anchor_radius_m + ' m' : '') + ':'}), h('div', {class: 'anch'}, anchors), names('Education nearby', nb.anchor_names && nb.anchor_names.education), names('Hospitals & clinics nearby', nb.anchor_names && nb.anchor_names.hospitals),
    nb.narrative ? h('div', {style: 'margin-top:12px'}, h('p', {text: nb.narrative})) :
      h('p', {class: 'muted', style: 'margin-top:12px', text: 'Written summary unavailable for this scan (scores and table are unaffected).'}));
  const strip = h('div', {class: 'notes'}, h('div', {class: 'asof', text: 'Data as of ' + r.meta.generated_at + (r.meta.mode === 'replay' ? ' (recorded sample data)' : '')}));
  const banner = isSample ? h('div', {class: 'card', style: 'display:flex;align-items:center;justify-content:space-between;gap:12px;background:#fff8e1;border:1px solid #f0c36d'},
    h('div', {}, h('b', {text: 'SAMPLE OUTPUT'}), h('span', {text: ' · Cake Shop at 600116 (recorded data, not a live scan). Close this to start your own search.'})),
    h('button', {type: 'button', class: 'ghost', 'aria-label': 'Close sample', title: 'Close sample', style: 'font-size:20px;line-height:1;padding:2px 10px', onclick: () => { host.hidden = true; host.replaceChildren(); }, text: '×'})) : null;
  host.replaceChildren(...[banner,
    h('div', {class: 'card'}, h('h2', {text: `${r.query.business_type} in ${r.query.location_input}`}), areaLine(r),
      h('div', {class: 'grid2', style: 'margin-top:12px'}, h('div', {}, chartHost, quadrantWhy(r), h('p', {class: 'muted', text: 'Bubble size and colour show customer fit. Hover or focus the bubble for the numbers behind it.'})),
        h('div', {}, h('div', {class: 'scores'}, scoreCard('x_saturation_friction', 'Competition level'), scoreCard('y_infrastructure_pull', 'Footfall & convenience'), scoreCard('z_demographic_fit', 'Customer fit')), h('div', {style: 'margin-top:12px'}, strip)))),
    summary,
    h('div', {class: 'card'}, h('h2', {text: 'Competitors'}), h('div', {id: 'tools'}), h('div', {class: 'tablewrap', id: 'tableHost'}))].filter(Boolean));
  host.hidden = false;
  const svg = renderChart(chartHost, x, tip);
  svg.setTip([`Competition ${num(x.x_saturation_friction)} · Footfall ${num(x.y_infrastructure_pull)} · Customer fit ${num(x.z_demographic_fit)}`,
    `Direct competitors ${num(si.competitors_direct)}, ${num(si.competitors_per_10k, 3)} per 10k residents`, `Established share ${si.established_share_pct == null ? NA : si.established_share_pct + '%'}`,
    `Target-age share ${si.target_age_share_pct == null ? NA : si.target_age_share_pct + '%'}, density ${num(si.density)} / km²`, `Anchor counts: ` + Object.entries(nb.anchors).map(([k, v]) => k + ' ' + num(v)).join(', ')]);
  buildTools(); renderTable(); if (!isSample) host.scrollIntoView({behavior: 'smooth', block: 'start'});
}

function view() {
  const rows = S.result.competitors.filter(c => !S.q || [c.name, c.category, c.street_address, c.kind].join(' ').toLowerCase().includes(S.q.toLowerCase()));
  const {key, dir} = S.sort;
  if (key) rows.sort((a, b) => { const va = a[key], vb = b[key]; if (va == null) return 1; if (vb == null) return -1; const c = typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb)); return dir === 'desc' ? -c : c; });
  return rows;
}
function buildTools() {
  const r = S.result, none = r.competitors.length === 0;
  const search = h('input', {type: 'search', placeholder: 'Search name, category, address…', 'aria-label': 'Search competitors', oninput: e => { S.q = e.target.value; renderTable(); }});
  const scope = h('select', {id: 'scope', 'aria-label': 'Export scope'}, h('option', {value: 'all', text: 'All competitors'}), h('option', {value: 'view', text: 'Current view (search + sort)'}));
  const go = fmt => () => { const p = new URLSearchParams({format: fmt, scope: scope.value, q: S.q, sort: S.sort.key ? S.sort.key + ':' + S.sort.dir : ''}); location.href = `/api/scan/${r.meta.run_id}/export?` + p; };
  const pop = h('div', {class: 'pop', hidden: true}, h('label', {}, 'Scope', scope),
    h('button', {type: 'button', disabled: none, title: none ? 'No competitors found' : '', onclick: go('csv'), text: 'Export CSV'}), h('button', {type: 'button', onclick: go('pdf'), text: 'Export PDF field sheet'}));
  const btn = h('button', {type: 'button', 'aria-haspopup': 'true', onclick: () => { pop.hidden = !pop.hidden; }, text: 'Export ▾'});
  $('tools').replaceChildren(h('div', {class: 'tools'}, search, h('div', {class: 'menu'}, btn, pop)));
}
const COLS = [['name', 'Business'], ['category', 'Category'], ['street_address', 'Address'], ['rating', 'Rating & reviews'], ['price_tier', 'Price'], ['kind', 'Type']];
function renderTable() {
  const rows = view(), host = $('tableHost');
  if (!S.result.competitors.length) return host.replaceChildren(h('div', {class: 'empty', text: S.result.data_quality.places === 'failed' ? 'Competitor data is unavailable (NA) because the Google Places search failed. X is NA.' : 'No competitors were found for this search. That is a valid result, not an error: X is computed as 0 competition.'}));
  const th = ([k, l]) => h('th', {tabindex: 0, 'aria-sort': S.sort.key === k ? (S.sort.dir === 'asc' ? 'ascending' : 'descending') : 'none', onclick: () => sortBy(k), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sortBy(k); } }, text: l});
  const body = rows.map(c => { const u = safeUrl(c.google_maps_uri);
    return h('tr', {}, h('td', {}, u ? h('a', {href: u, target: '_blank', rel: 'noopener noreferrer', text: c.name}) : c.name, c.business_status !== 'OPERATIONAL' ? h('div', {class: 'muted', text: c.business_status}) : null),
      h('td', {text: c.category || NA}), h('td', {text: c.street_address || NA}), h('td', {text: c.rating == null ? NA : `${c.rating} (${num(c.review_count)})`}),
      h('td', {text: c.price_tier ? c.price_tier + (c.price_range ? ' · ' + c.price_range : '') : NA}), h('td', {}, h('span', {class: 'kind ' + c.kind, text: c.kind}))); });
  host.replaceChildren(h('table', {}, h('thead', {}, h('tr', {}, COLS.map(th))), h('tbody', {}, body.length ? body : h('tr', {}, h('td', {colspan: 6, class: 'muted', text: 'No rows match your search.'})))));
}
function sortBy(k) { S.sort = {key: k, dir: S.sort.key === k && S.sort.dir === 'asc' ? 'desc' : 'asc'}; renderTable(); }
document.addEventListener('click', e => { document.querySelectorAll('.menu .pop').forEach(p => { if (!p.parentElement.contains(e.target)) p.hidden = true; }); });

/* ---------- init ---------- */
$('form').addEventListener('submit', startScan);
document.querySelectorAll('input[name=lvl]').forEach(x => x.addEventListener('change', () => { $('areaFields').hidden = level() !== 'area'; }));
$('cancel').addEventListener('click', async () => { try { await api(`/api/scan/${S.runId}/cancel`, {method: 'POST'}); } catch (e) { setError(e.message); } });
$('retry').addEventListener('click', async () => {
  $('conn').hidden = true;
  try { const r = await api('/api/scan/' + S.runId); S.finished = true; setRunning(false); showResult(r.result); }
  catch { S.finished = false; openStream(S.runId, S.count); }
});
(async function init() {
  try { S.cfg = await api('/api/config'); } catch {}
  if (S.cfg.mode === 'sample') {
    const b = $('modeBadge'); b.hidden = false; b.textContent = 'Sample data mode: no API cost';
    $('bt').value = 'Cake Shop'; $('loc').value = '600116';
    const hint = $('sampleHint'); hint.hidden = false; hint.textContent = 'Sample data covers “Cake Shop” at PIN 600116 only (recorded in Phase 1). Offices and transit are NA because OpenStreetMap was rate-limited when the data was recorded.';
    $('scenarios').hidden = false;
  }
  try { const s = await api('/api/scan/sample'); showResult(s.result, true); } catch { /* sample is optional */ }
})();
