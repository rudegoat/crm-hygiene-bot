"""HTML for the public demo. Sample numbers come from the saved pipeline run."""
import html
import json
import re

from app import config
from app import ratelimit

_NUM = re.compile(r"\+?\d[\d,]*")


def load_sample() -> dict | None:
    path = config.FIXTURES_DIR / "sample_run.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def _esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _cell(value, mono: bool = False) -> str:
    text = "" if value is None else str(value)
    classes = []
    if mono:
        classes.append("mono")
    if text and _NUM.fullmatch(text):
        classes.append("num")
    shown = _esc(text) if text else "—"
    attr = f' class="{" ".join(classes)}"' if classes else ""
    return f"<td{attr}>{shown}</td>"


def _table(rows: list[dict], caption: str) -> str:
    if not rows:
        return '<p class="banner">No findings in this run.</p>'
    body = []
    for row in rows:
        status = row.get("status") or "Normalize"
        kind = {"Normalize": "normalize", "Merge": "merge", "Missing": "missing"}.get(status, "normalize")
        body.append(
            "<tr>"
            f'<td><span class="pill {kind}">{_esc(status)}</span></td>'
            + _cell(row.get("record"), mono=True)
            + _cell(row.get("field"), mono=True)
            + _cell(row.get("before"))
            + _cell(row.get("after"), mono=True)
            + _cell(row.get("rule"), mono=True)
            + "</tr>"
        )
    return (
        f'<div class="tablewrap"><table aria-label="{_esc(caption)}">'
        "<thead><tr>"
        "<th>Status</th><th>Record</th><th>Field</th>"
        "<th>Before</th><th>After</th><th>Rule</th>"
        "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table></div>"
    )


def _would(lines: list[str]) -> str:
    if not lines:
        return ""
    items = "".join(f"<li><code>{_esc(line)}</code></li>" for line in lines)
    return (
        '<div class="would"><h3>External writes</h3>'
        "<p>Nothing was sent to HubSpot or Slack.</p>"
        f"<ul>{items}</ul></div>"
    )


def _metrics(sample: dict | None) -> str:
    if not sample:
        cards = [("—", "Contacts in the sample"), ("—", "Companies in the sample"),
                 ("—", "Findings"), ("—", "Normalizations")]
    else:
        cards = [
            (sample.get("contacts", 0), "Contacts in the sample"),
            (sample.get("companies", 0), "Companies in the sample"),
            (sample.get("findings", 0), "Findings"),
            (sample.get("normalized", 0), "Normalizations"),
        ]
    keys = ("contacts", "companies", "findings", "normalized")
    parts = []
    for key, (value, label) in zip(keys, cards):
        shown = _esc(value)
        parts.append(
            f'<p class="metric"><b data-metric="{key}">{shown}</b><span>{_esc(label)}</span></p>'
        )
    return '<div class="metrics">' + "".join(parts) + "</div>"


def _equation(sample: dict | None) -> str:
    if not sample:
        return "Sample results are not available right now."
    normalized = int(sample.get("normalized") or 0)
    merged = int(sample.get("merged") or 0)
    missing = int(sample.get("skipped_missing") or 0)
    findings = int(sample.get("findings") or 0)
    total = normalized + merged + missing
    text = (f"{normalized} normalizations + {merged} merges + "
            f"{missing} missing fields = {total} findings")
    if total != findings:
        text += f". The stored finding total is {findings}, which does not match."
    return text


def _sample_panel(sample: dict | None) -> str:
    if not sample:
        return ('<div class="panel-body"><p class="alert">Sample results are not available right now.</p></div>')
    label = sample.get("sample_label") or "Sample data."
    rows = sample.get("rows") or []
    total = int(sample.get("rows_total") or len(rows))
    shown = f"Showing {len(rows)} of {total} findings." if total != len(rows) else f"Showing all {total} findings."
    return (
        '<div class="panel-body">'
        f'<p class="banner">{_esc(label)}</p>'
        f'<p class="equation" data-equation="sample">{_esc(_equation(sample))}</p>'
        f'<p class="hint">{_esc(shown)} Swipe the table sideways on a small screen.</p>'
        + _table(rows, "Sample hygiene findings")
        + _would(sample.get("would_write") or [])
        + "</div>"
    )


def _mode_note() -> str:
    if config.MOCK:
        return ("This server is in mock mode. A live run reads the committed sample fixture, "
                "not a HubSpot portal. HubSpot and Slack are not written unless ENABLE_WRITES is on.")
    return ("A live run reads the connected HubSpot portal. This demo stores invented contacts. "
            "HubSpot and Slack are not written unless ENABLE_WRITES is on.")


_SHELL = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>@@TITLE@@</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root {
  --bg: #FAFAFA;
  --surface: #FFFFFF;
  --border: #E5E7EB;
  --text: #0A0A0A;
  --muted: #6B7280;
  --accent: #4F46E5;
  --accent-ink: #3730A3;
  --accent-soft: #EEF2FF;
  --danger: #991B1B;
  --danger-bg: #FEF2F2;
  --danger-border: #FECACA;
  --shadow: 0 1px 2px rgba(10, 10, 10, .04), 0 8px 24px rgba(10, 10, 10, .04);
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  --sans: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.5;
}
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.skip {
  position: absolute; left: 16px; top: -48px; z-index: 40;
  background: var(--surface); color: var(--text); padding: 8px 12px;
  border-radius: 8px; border: 1px solid var(--border);
}
.skip:focus { top: 8px; }
a { color: var(--accent); }
.container { width: min(1120px, calc(100% - 32px)); margin: 0 auto; }
.topbar {
  position: sticky; top: 0; z-index: 20;
  background: rgba(250, 250, 250, .92);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--border);
}
.bar {
  min-height: 56px; padding: 10px 0;
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px 16px; flex-wrap: wrap;
}
.brand {
  display: inline-flex; align-items: center; gap: 8px;
  color: var(--text); text-decoration: none; font-weight: 600; letter-spacing: -0.02em;
}
.brand svg { display: block; }
.nav { display: flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; }
.nav a.link { color: var(--text); text-decoration: none; font-size: 14px; font-weight: 500; }
.nav a.link:hover { color: var(--accent); }
.btn {
  display: inline-flex; align-items: center; justify-content: center;
  border-radius: 8px; padding: 8px 14px; font: inherit; font-size: 14px; font-weight: 600;
  text-decoration: none; border: 1px solid transparent; cursor: pointer; line-height: 1.2;
}
.btn-primary { background: var(--accent); color: #fff; }
.btn-primary:hover { background: #4338CA; }
.btn-ghost { background: var(--surface); color: var(--text); border-color: var(--border); }
.btn-ghost:hover { border-color: #C7C9D1; }
.btn:disabled { opacity: .6; cursor: wait; }
.hero { padding: 56px 0 16px; }
.eyebrow {
  margin: 0 0 12px; color: var(--accent); font-size: 12px; font-weight: 600;
  letter-spacing: .08em; text-transform: uppercase;
}
h1 { margin: 0; max-width: 18em; font-size: clamp(32px, 4vw, 44px); line-height: 1.12; letter-spacing: -0.03em; font-weight: 600; }
.lede { margin: 16px 0 0; max-width: 62ch; color: var(--muted); font-size: 17px; }
.metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-top: 28px; }
.metric {
  margin: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; box-shadow: var(--shadow); padding: 20px;
}
.metric b { display: block; font-size: 32px; line-height: 1.1; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; font-weight: 600; }
.metric span { display: block; margin-top: 6px; color: var(--muted); font-size: 13px; }
.section { padding: 28px 0; }
h2 { margin: 0 0 8px; font-size: 20px; letter-spacing: -0.02em; }
.pipeline { list-style: none; display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin: 16px 0 0; padding: 0; }
.pipeline li {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  box-shadow: var(--shadow); padding: 16px;
}
.step {
  display: inline-flex; width: 24px; height: 24px; align-items: center; justify-content: center;
  border-radius: 999px; background: var(--accent-soft); color: var(--accent-ink);
  font-size: 12px; font-weight: 600;
}
.pipeline h3 { margin: 12px 0 4px; font-size: 14px; letter-spacing: -0.01em; }
.pipeline p { margin: 0; color: var(--muted); font-size: 13px; }
.panel {
  margin-top: 16px; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; box-shadow: var(--shadow); padding: 8px 8px 24px;
}
.tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border); padding: 0 8px; }
.tabs button {
  appearance: none; background: transparent; border: 0; border-bottom: 2px solid transparent;
  margin-bottom: -1px; padding: 12px 14px; font: inherit; font-weight: 600; font-size: 14px;
  color: var(--muted); cursor: pointer; border-radius: 0;
}
.tabs button[aria-selected="true"] { color: var(--text); border-bottom-color: var(--accent); }
.panel-body { padding: 20px 16px 0; }
.banner, .hint, .equation { margin: 0 0 12px; font-size: 14px; }
.banner { background: var(--bg); border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; color: var(--text); }
.equation { font-variant-numeric: tabular-nums; }
.hint { color: var(--muted); }
.tablewrap { max-height: 460px; overflow: auto; border: 1px solid var(--border); border-radius: 12px; }
table { width: 100%; min-width: 640px; border-collapse: collapse; font-size: 14px; }
th, td { padding: 10px 12px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--border); overflow-wrap: anywhere; }
th {
  position: sticky; top: 0; z-index: 1; background: var(--bg); color: var(--muted);
  font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase;
  box-shadow: inset 0 -1px 0 var(--border);
}
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.mono, code { font-family: var(--mono); font-size: 12px; }
tbody tr:nth-child(even) td { background: #FCFCFD; }
tbody tr:hover td { background: #F5F3FF; }
.pill {
  display: inline-block; border-radius: 999px; padding: 2px 8px;
  font-size: 12px; font-weight: 600; line-height: 1.5; white-space: nowrap;
}
.pill.normalize { background: var(--accent-soft); color: var(--accent-ink); }
.pill.merge { background: #F3F4F6; color: #111827; }
.pill.missing { background: #FEF3C7; color: #92400E; }
.would { margin-top: 16px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg); padding: 16px; }
.would h3 { margin: 0 0 4px; font-size: 14px; }
.would p { margin: 0 0 8px; color: var(--muted); font-size: 14px; }
.would ul { list-style: none; margin: 0; padding: 0; max-height: 220px; overflow: auto; }
.would li { padding: 6px 0; border-top: 1px solid var(--border); }
.would code { color: var(--text); word-break: break-word; }
.keybar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 0 8px; }
.keybar label { font-size: 13px; font-weight: 600; }
.keybar input {
  flex: 1 1 220px; min-width: 0; padding: 10px 12px;
  border: 1px solid var(--border); border-radius: 8px; font: inherit; color: var(--text); background: #fff;
}
.keybar input.bad { border-color: #B91C1C; }
.lock { font-size: 12px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; border-radius: 999px; padding: 4px 8px; border: 1px solid var(--border); }
.lock.on { background: var(--accent-soft); color: var(--accent-ink); border-color: #C7D2FE; }
.lock.off { background: var(--bg); color: var(--muted); }
.keyhint { color: var(--muted); font-size: 14px; margin: 0 0 16px; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 8px; }
.alert { margin: 12px 0 0; border: 1px solid var(--danger-border); background: var(--danger-bg); color: var(--danger); border-radius: 8px; padding: 12px 14px; font-size: 14px; }
.stats { display: flex; flex-wrap: wrap; gap: 16px 24px; margin: 8px 0 12px; }
.stats b { display: block; font-size: 24px; font-variant-numeric: tabular-nums; letter-spacing: -0.03em; }
.stats span { color: var(--muted); font-size: 12px; }
.skel { height: 14px; border-radius: 6px; margin: 10px 0; background: #E5E7EB; animation: pulse 1.2s ease infinite; }
.skel.short { width: 55%; }
@keyframes pulse { 50% { opacity: .45; } }
.frame { margin-top: 16px; width: 100%; aspect-ratio: 16 / 9; background: #0A0A0A; border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
.frame video { width: 100%; height: 100%; display: block; background: #0A0A0A; }
.groups { margin-top: 16px; }
.stack-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 0 12px; }
.lbl { min-width: 108px; font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.chip { display: inline-flex; align-items: center; border: 1px solid var(--border); background: var(--surface); border-radius: 999px; padding: 4px 10px; font-size: 13px; color: var(--text); }
.note { max-width: 75ch; color: var(--muted); font-size: 14px; }
.note p { margin: 0 0 12px; }
.foot {
  display: flex; justify-content: space-between; gap: 12px 24px; flex-wrap: wrap;
  padding: 24px 0 40px; margin-top: 12px; border-top: 1px solid var(--border);
  color: var(--muted); font-size: 14px;
}
.foot p { margin: 0; }
.foot a { color: var(--text); font-weight: 500; text-decoration: none; margin-right: 16px; }
.foot a:hover { color: var(--accent); }
@media (max-width: 960px) {
  .pipeline { grid-template-columns: 1fr 1fr; }
  .metrics { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 640px) {
  .container { width: min(1120px, calc(100% - 32px)); }
  .pipeline { grid-template-columns: 1fr; }
  .hero { padding-top: 32px; }
  h1 { font-size: 32px; }
}
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  .skel { animation: none; }
}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="topbar">
  <div class="container bar">
    <a class="brand" href="/">
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <rect width="20" height="20" rx="5" fill="#4F46E5"/>
        <path d="M5.2 10.3l3.1 3.1 6.5-6.6" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      CRM Hygiene
    </a>
    <nav class="nav" aria-label="Product">
      <a class="link" href="https://github.com/rudegoat/crm-hygiene-bot" target="_blank" rel="noopener noreferrer">GitHub</a>
      <a class="link" href="https://gtm-hub-bice.vercel.app" target="_blank" rel="noopener noreferrer">All projects</a>
      <a class="btn btn-primary" href="mailto:surajsantlaniwork@gmail.com">Request access</a>
    </nav>
  </div>
</header>
<main id="main">
@@MAIN@@
</main>
<footer>
  <div class="container foot">
    <p>Built by Suraj Santlani — Growth &amp; GTM</p>
    <p>
      <a href="https://in.linkedin.com/in/freelancersuraj" target="_blank" rel="noopener noreferrer">LinkedIn</a>
      <a href="https://github.com/rudegoat" target="_blank" rel="noopener noreferrer">GitHub</a>
    </p>
  </div>
</footer>
@@SCRIPT@@
</body>
</html>
"""


_SCRIPT = """
<script>
(function(){
  var KEY_STORE = 'gtm_demo_key';
  try {
    var incoming = new URLSearchParams(location.search).get('key');
    if (incoming) {
      localStorage.setItem(KEY_STORE, incoming.trim());
      history.replaceState({}, '', location.pathname);
    }
  } catch (e) {}
  function demoKey(){
    try { return (localStorage.getItem(KEY_STORE) || '').trim(); }
    catch (e) { return ''; }
  }
  function renderKeyState(){
    var locked = !demoKey();
    var badge = document.getElementById('lockstate');
    badge.textContent = locked ? 'Locked' : 'Unlocked';
    badge.className = 'lock ' + (locked ? 'off' : 'on');
    var input = document.getElementById('keyinput');
    if (locked) input.value = '';
    else if (!input.value) input.value = demoKey();
  }
  function clearKeyError(){
    document.getElementById('keyinput').classList.remove('bad');
    var msg = document.getElementById('keymsg');
    msg.hidden = true;
    msg.textContent = '';
  }
  function saveKey(){
    var input = document.getElementById('keyinput');
    var value = (input.value || '').trim();
    try {
      if (value) localStorage.setItem(KEY_STORE, value);
      else localStorage.removeItem(KEY_STORE);
    } catch (e) {}
    clearKeyError();
    renderKeyState();
  }
  function showKeyError(){
    var input = document.getElementById('keyinput');
    var msg = document.getElementById('keymsg');
    input.classList.add('bad');
    msg.hidden = false;
    msg.textContent = 'The access key was missing or not accepted. Enter it in the access key field above and click Save key, then try again.';
    input.focus();
  }
  document.getElementById('keyform').addEventListener('submit', function(event){
    event.preventDefault();
    saveKey();
  });
  renderKeyState();

  var tabs = [document.getElementById('tab-sample'), document.getElementById('tab-live')];
  function selectTab(id){
    tabs.forEach(function(tab){
      var on = tab.id === id;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden = !on;
    });
  }
  tabs.forEach(function(tab){
    tab.addEventListener('click', function(){ selectTab(tab.id); });
  });
  document.querySelector('[role="tablist"]').addEventListener('keydown', function(event){
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    var current = 0;
    tabs.forEach(function(tab, index){
      if (tab.getAttribute('aria-selected') === 'true') current = index;
    });
    var next = tabs[(current + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
    selectTab(next.id);
    next.focus();
  });

  function esc(value){
    return String(value == null ? '' : value).replace(/[&<>"']/g, function(ch){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch];
    });
  }
  function friendly(status, detail){
    if (status === 401) return 'The access key was missing or not accepted. Enter it in the access key field above and click Save key, then try again.';
    if (typeof detail === 'string' && detail) return detail;
    if (status === 429) return 'Too many live runs. This demo is rate limited. Try again later.';
    if (status === 413) return 'That request is too large for this demo.';
    return 'The run could not be completed. Nothing was changed. Try again in a minute.';
  }
  function skeleton(){
    return '<div class="skel"></div><div class="skel"></div><div class="skel short"></div><p class="hint">Scanning records and matching duplicates.</p>';
  }
  function pill(status){
    var kind = status === 'Merge' ? 'merge' : status === 'Missing' ? 'missing' : 'normalize';
    return '<span class="pill ' + kind + '">' + esc(status || 'Normalize') + '</span>';
  }
  function renderLive(data){
    var normalized = Number(data.normalized || 0);
    var merged = Number(data.merged || 0);
    var missing = Number(data.skipped_missing || 0);
    var findings = Number(data.findings || 0);
    var equation = normalized + ' normalizations + ' + merged + ' merges + ' + missing + ' missing fields = ' + (normalized + merged + missing) + ' findings';
    var rows = data.rows || [];
    var head = '<div class="stats">'
      + '<div><b>' + esc(data.contacts) + '</b><span>Contacts</span></div>'
      + '<div><b>' + esc(data.companies) + '</b><span>Companies</span></div>'
      + '<div><b>' + esc(findings) + '</b><span>Findings</span></div>'
      + '<div><b>' + esc(normalized) + '</b><span>Normalizations</span></div>'
      + '</div><p class="equation">' + esc(equation) + '</p>';
    var table = '';
    if (rows.length) {
      var body = rows.map(function(row){
        return '<tr><td>' + pill(row.status) + '</td><td class="mono">' + esc(row.record) + '</td><td class="mono">' + esc(row.field) + '</td><td>' + esc(row.before || '—') + '</td><td class="mono">' + esc(row.after || '—') + '</td><td class="mono">' + esc(row.rule) + '</td></tr>';
      }).join('');
      var note = data.rows_total && data.rows_total !== rows.length
        ? 'Showing ' + rows.length + ' of ' + data.rows_total + ' findings.'
        : 'Showing ' + rows.length + ' findings.';
      table = '<p class="hint">' + esc(note) + '</p><div class="tablewrap"><table aria-label="Live hygiene findings"><thead><tr><th>Status</th><th>Record</th><th>Field</th><th>Before</th><th>After</th><th>Rule</th></tr></thead><tbody>' + body + '</tbody></table></div>';
    }
    var writes = '';
    var lines = data.would_write || [];
    if (!data.writes_enabled || lines.length) {
      var items = lines.map(function(line){ return '<li><code>' + esc(line) + '</code></li>'; }).join('');
      var lead = data.writes_enabled
        ? 'HubSpot was not updated' + (data.slack_posted ? '. A Slack summary was posted.' : '. No Slack post was sent.')
        : 'ENABLE_WRITES is off. Nothing was sent to HubSpot or Slack.';
      writes = '<div class="would"><h3>External writes</h3><p>' + esc(lead) + '</p><ul>' + items + '</ul></div>';
    } else if (data.writes_applied) {
      writes = '<div class="would"><h3>External writes</h3><p>HubSpot updates were applied' + (data.slack_posted ? ' and a Slack summary was posted.' : '.') + '</p></div>';
    }
    return head + table + writes;
  }
  var result = document.getElementById('result');
  async function go(dry){
    var buttons = [document.getElementById('dry'), document.getElementById('fix')];
    buttons.forEach(function(button){ button.disabled = true; });
    clearKeyError();
    result.hidden = false;
    result.setAttribute('aria-busy', 'true');
    result.innerHTML = skeleton();
    try {
      var response = await fetch('/run', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Webhook-Secret': demoKey()},
        body: JSON.stringify({dry_run: dry})
      });
      var payload = {};
      try { payload = await response.json(); } catch (e) { payload = {}; }
      if (!response.ok) {
        if (response.status === 401) showKeyError();
        result.textContent = '';
        var alert = document.createElement('p');
        alert.className = 'alert';
        alert.textContent = friendly(response.status, payload && payload.detail);
        result.appendChild(alert);
      } else {
        result.innerHTML = renderLive(payload);
      }
    } catch (e) {
      result.textContent = '';
      var failed = document.createElement('p');
      failed.className = 'alert';
      failed.textContent = 'The run could not be completed. Check your connection and try again.';
      result.appendChild(failed);
    }
    result.setAttribute('aria-busy', 'false');
    buttons.forEach(function(button){ button.disabled = false; });
  }
  document.getElementById('dry').addEventListener('click', function(){ go(true); });
  document.getElementById('fix').addEventListener('click', function(){
    if (confirm('Preview a fix pass? HubSpot and Slack change only if this server has ENABLE_WRITES turned on.')) go(false);
  });

  var section = document.getElementById('walkthrough');
  var video = document.getElementById('walkthrough-video');
  function hideWalkthrough(){ section.hidden = true; }
  video.addEventListener('error', hideWalkthrough);
  fetch('/walkthrough.mp4', {method: 'HEAD'}).then(function(response){
    if (!response.ok) { hideWalkthrough(); return; }
    fetch('/walkthrough-poster.png', {method: 'HEAD'}).then(function(poster){
      if (poster.ok) video.setAttribute('poster', '/walkthrough-poster.png');
    }).catch(function(){});
    section.hidden = false;
  }).catch(hideWalkthrough);
})();
</script>
"""


def _static_sections(rate_hour: int, rate_day: int, max_records: int) -> str:
    return f"""
<section class="hero">
  <div class="container">
    <p class="eyebrow">Live demo instance on demo data</p>
    <h1>Clean duplicate and messy CRM records on a schedule.</h1>
    <p class="lede">Finds duplicate contacts and inconsistent titles, phones, and countries, then proposes a fix for each one it can explain.</p>
    {_metrics(load_sample())}
  </div>
</section>
<section class="section">
  <div class="container">
    <h2>How it works</h2>
    <p class="lede">Five steps, from a portal scan to a report. External writes are a separate switch.</p>
    <ol class="pipeline">
      <li><span class="step">1</span><h3>Scan the portal</h3><p>HubSpot CRM API v3</p></li>
      <li><span class="step">2</span><h3>Match duplicates</h3><p>Email, then rapidfuzz</p></li>
      <li><span class="step">3</span><h3>Normalize fields</h3><p>Title, phone, and country tables</p></li>
      <li><span class="step">4</span><h3>Backfill gaps</h3><p>Company country only. Nothing invented.</p></li>
      <li><span class="step">5</span><h3>Report</h3><p>Markdown trail. Writes need ENABLE_WRITES.</p></li>
    </ol>
  </div>
</section>
<section class="section" id="demo">
  <div class="container">
    <h2>Demo</h2>
    <p class="lede">Sample results need no key. A live run reads the portal and lists what it would write.</p>
    <div class="panel">
      <div class="tabs" role="tablist" aria-label="Demo">
        <button type="button" role="tab" id="tab-sample" aria-controls="panel-sample" aria-selected="true">Sample results</button>
        <button type="button" role="tab" id="tab-live" aria-controls="panel-live" aria-selected="false" tabindex="-1">Run live</button>
      </div>
      <div role="tabpanel" id="panel-sample" aria-labelledby="tab-sample">
        {_sample_panel(load_sample())}
      </div>
      <div role="tabpanel" id="panel-live" aria-labelledby="tab-live" hidden>
        <div class="panel-body">
          <p class="hint">{_esc(_mode_note())}</p>
          <form id="keyform" class="keybar" autocomplete="off">
            <span id="lockstate" class="lock off">Locked</span>
            <label for="keyinput">Demo access key</label>
            <input id="keyinput" type="password" placeholder="Demo access key" aria-label="Demo access key" autocomplete="off" spellcheck="false">
            <button id="savekey" class="btn btn-primary" type="submit">Save key</button>
          </form>
          <p class="keyhint">No key? Request access: <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a></p>
          <p id="keymsg" class="alert" hidden></p>
          <div class="actions">
            <button type="button" id="dry" class="btn btn-ghost">Run audit</button>
            <button type="button" id="fix" class="btn btn-primary">Preview fix pass</button>
          </div>
          <p class="hint">HubSpot updates and Slack posts stay off unless ENABLE_WRITES is set on the server.</p>
          <div id="result" aria-live="polite"></div>
        </div>
      </div>
    </div>
    <noscript><p class="hint">Switching to a live run needs JavaScript. Sample results are already on this page.</p></noscript>
  </div>
</section>
<section class="section" id="walkthrough" hidden>
  <div class="container">
    <h2>Walkthrough</h2>
    <p class="lede">A short tour of an audit.</p>
    <div class="frame">
      <video id="walkthrough-video" controls preload="metadata" playsinline src="/walkthrough.mp4"></video>
    </div>
  </div>
</section>
<section class="section">
  <div class="container">
    <h2>Built with</h2>
    <div class="groups">
      <div class="stack-row"><span class="lbl">Runtime</span><span class="chip">Python 3.12</span><span class="chip">FastAPI</span><span class="chip">Vercel</span></div>
      <div class="stack-row"><span class="lbl">CRM</span><span class="chip">HubSpot CRM API v3</span><span class="chip">Native merge</span></div>
      <div class="stack-row"><span class="lbl">Messaging</span><span class="chip">Slack webhooks</span></div>
      <div class="stack-row"><span class="lbl">Scheduling</span><span class="chip">GitHub Actions cron</span></div>
      <div class="stack-row"><span class="lbl">Libraries</span><span class="chip">httpx</span><span class="chip">rapidfuzz</span><span class="chip">tenacity</span><span class="chip">Faker</span><span class="chip">pytest</span></div>
    </div>
  </div>
</section>
<section class="section">
  <div class="container">
    <h2>Limits and honesty</h2>
    <div class="note">
      <p>Sample results are synthetic data from the committed fixture, produced by a real dry run of this pipeline. They are not a live portal scan and not facts about real companies or people. There is no LLM in this demo. Ten-digit phone numbers are assumed to be US and prefixed with +1. That is a formatting rule, not a lookup. The 555 numbers in the sample are fictional.</p>
      <p>An earlier write-up of a seeded portal run cited 168 contacts, 168 companies, 876 findings, 341 normalizations, 147 duplicate merges, and 288 missing fields. Those parts sum to 776, not 876, and that export is not in this repo. The counts above are from the committed sample: they add up.</p>
      <p>Live runs need the access key. They are limited to {int(rate_hour)} runs per IP per hour and {int(rate_day)} runs per day across all visitors. When UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN are set, those caps are shared. Otherwise each serverless instance keeps its own in-memory counters. A request body is capped at 8 KB and a live run reads at most {int(max_records)} records. HubSpot updates and Slack posts happen only when ENABLE_WRITES is true. With writes off, the result lists would write lines and changes nothing.</p>
    </div>
  </div>
</section>
"""


def render_index() -> str:
    main = _static_sections(
        ratelimit.DEMO_RATE_PER_HOUR,
        ratelimit.DEMO_DAILY_CAP,
        config.DEMO_MAX_RECORDS,
    )
    # _metrics and _sample_panel call load_sample again inside _static_sections.
    # Rebuild is unnecessary; the function already did it. Keep one pass above.
    return (_SHELL
            .replace("@@TITLE@@", "CRM Hygiene — live demo on demo data")
            .replace("@@MAIN@@", main)
            .replace("@@SCRIPT@@", _SCRIPT))


def render_not_found() -> str:
    main = """
<section class="section">
  <div class="container">
    <div class="panel">
      <div class="panel-body">
        <h1>Page not found</h1>
        <p class="lede">That address is not part of this demo. The hygiene dashboard is on the home page.</p>
        <p><a class="btn btn-primary" href="/">Back to the demo</a></p>
      </div>
    </div>
  </div>
</section>
"""
    return (_SHELL
            .replace("@@TITLE@@", "Page not found — CRM Hygiene")
            .replace("@@MAIN@@", main)
            .replace("@@SCRIPT@@", ""))
