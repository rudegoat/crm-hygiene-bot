"""HTML for the public demo.

Homepage rows come from fixtures/public_run.json, a real fetch of public
homepages. The CRM table is the synthetic snapshot: private portals are not
a public source.
"""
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


def load_public() -> dict | None:
    path = config.FIXTURES_DIR / "public_run.json"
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


def _table(rows: list[dict], caption: str, source: bool = False) -> str:
    if not rows:
        return '<p class="banner">No changes in this run.</p>'
    body = []
    for row in rows:
        status = row.get("status") or "Normalize"
        kind = {"Normalize": "normalize", "Merge": "merge", "Missing": "missing"}.get(status, "normalize")
        extra = f'<td class="source">{_esc(row.get("quote") or "")}</td>' if source else ""
        body.append(
            "<tr>"
            f'<td><span class="pill {kind}">{_esc(status)}</span></td>'
            + _cell(row.get("record"), mono=True)
            + _cell(row.get("field"), mono=True)
            + _cell(row.get("before"))
            + _cell(row.get("after"), mono=True)
            + _cell(row.get("rule"), mono=True)
            + extra
            + "</tr>"
        )
    source_head = "<th>Source</th>" if source else ""
    return (
        f'<div class="tablewrap"><table aria-label="{_esc(caption)}">'
        "<thead><tr>"
        "<th>Status</th><th>Record</th><th>Field</th>"
        f"<th>Before</th><th>After</th><th>Rule</th>{source_head}"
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
                 ("—", "Findings in the sample"), ("—", "Normalizations in the sample")]
    else:
        cards = [
            (sample.get("contacts", 0), "Contacts in the sample"),
            (sample.get("companies", 0), "Companies in the sample"),
            (sample.get("findings", 0), "Findings in the sample"),
            (sample.get("normalized", 0), "Normalizations in the sample"),
        ]
    keys = ("contacts", "companies", "findings", "normalized")
    parts = []
    for key, (value, label) in zip(keys, cards):
        parts.append(
            f'<p class="metric"><b data-metric="{key}">{_esc(value)}</b>'
            f"<span>{_esc(label)}</span></p>"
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


def _public_block(data: dict | None) -> str:
    if not data or not data.get("runs"):
        return '<p class="banner">A saved public-page run is not available right now.</p>'
    rows = []
    pages = []
    for run in data["runs"]:
        domain = run.get("domain") or ""
        title = run.get("page_title") or ""
        pages.append(f"<li><span class=\"mono\">{_esc(domain)}</span> — {_esc(title)}</li>")
        rows.extend(run.get("rows") or [])
    label = data.get("label") or "Real run"
    notice = data.get("notice") or ""
    return (
        f'<p class="banner">{_esc(label)}. {_esc(notice)}</p>'
        f'<ul class="pages">{"".join(pages)}</ul>'
        + _table(rows, "Real homepage findings", source=True)
    )


def _sample_panel(sample: dict | None) -> str:
    if not sample:
        return '<p class="banner">Sample results are not available right now.</p>'
    label = sample.get("sample_label") or "Sample data."
    rows = sample.get("rows") or []
    return (
        "<details class=\"synth\">"
        "<summary>Synthetic CRM sample</summary>"
        f'<p class="small">{_esc(label)}</p>'
        f'<p class="equation" data-equation="sample">{_esc(_equation(sample))}</p>'
        + _table(rows, "Sample hygiene findings")
        + _would(sample.get("would_write") or [])
        + "</details>"
    )


def _access_note() -> str:
    if config.MOCK:
        return ("This server is in mock mode, so a demo-key run reads the synthetic snapshot, "
                "not a HubSpot portal.")
    return "A demo-key run reads the connected HubSpot portal. Writes stay off unless ENABLE_WRITES is on."


_SHELL = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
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
  line-height: 26px;
}
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.skip {
  position: absolute; left: 16px; top: -48px; z-index: 40;
  background: var(--surface); color: var(--text); padding: 8px 12px;
  border-radius: 8px; border: 1px solid var(--border);
}
.skip:focus { top: 8px; }
a { color: var(--accent); }
.shell {
  width: 100%;
  max-width: 1120px;
  margin-inline: auto;
  padding-left: max(24px, env(safe-area-inset-left));
  padding-right: max(24px, env(safe-area-inset-right));
}
.topbar {
  position: sticky; top: 0; z-index: 20;
  background: rgba(250, 250, 250, .92);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--border);
}
.bar {
  min-height: 64px;
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px 16px; flex-wrap: wrap;
}
.brand {
  display: inline-flex; align-items: center; gap: 8px;
  color: var(--text); text-decoration: none; font-weight: 600; letter-spacing: -0.02em;
}
.brand svg { display: block; }
.nav { display: flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; }
.nav a.link { color: var(--text); text-decoration: none; font-size: 14px; font-weight: 500; line-height: 20px; }
.nav a.link:hover { color: var(--accent); }
.btn {
  display: inline-flex; align-items: center; justify-content: center;
  border-radius: 8px; padding: 8px 14px; font: inherit; font-size: 14px; font-weight: 600;
  line-height: 20px; text-decoration: none; border: 1px solid transparent; cursor: pointer;
}
.btn-primary { background: var(--accent); color: #fff; }
.btn-primary:hover { background: #4338CA; }
.btn-ghost { background: transparent; color: var(--text); border-color: var(--border); }
.btn-ghost:hover { background: #F3F4F6; }
.btn:disabled { opacity: .65; cursor: wait; }
.hero, .section { padding-top: 96px; }
.eyebrow {
  margin: 0 0 12px; color: var(--accent); font-size: 13px; font-weight: 600;
  line-height: 20px; letter-spacing: .08em; text-transform: uppercase;
}
h1 {
  margin: 0; max-width: 14em;
  font-size: 48px; line-height: 56px; letter-spacing: -0.03em; font-weight: 600;
}
h2 { margin: 0; font-size: 28px; line-height: 36px; letter-spacing: -0.02em; font-weight: 600; }
h3 { margin: 12px 0 0; font-size: 16px; line-height: 26px; font-weight: 600; }
.sub { margin: 16px 0 0; max-width: 38em; font-size: 16px; line-height: 26px; }
.ctas { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.metrics {
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px; margin-top: 48px;
}
.metric {
  margin: 0; min-width: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; box-shadow: var(--shadow); padding: 24px;
}
.metric b {
  display: block; font-size: 32px; line-height: 40px; letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums; font-weight: 600;
}
.metric span { display: block; margin-top: 8px; color: var(--muted); font-size: 13px; line-height: 20px; }
.stepper {
  list-style: none; display: flex; gap: 16px; margin: 24px 0 0; padding: 0 0 4px;
  overflow-x: auto; max-width: 100%; min-width: 0;
}
.stepper li {
  flex: 1 0 180px; min-width: 0; background: var(--surface);
  border: 1px solid var(--border); border-radius: 12px; box-shadow: var(--shadow); padding: 24px;
}
.step {
  display: inline-flex; width: 28px; height: 28px; align-items: center; justify-content: center;
  border-radius: 999px; background: var(--accent-soft); color: var(--accent-ink);
  font-size: 13px; line-height: 20px; font-weight: 600;
}
.stepper p { margin: 8px 0 0; color: var(--muted); font-size: 13px; line-height: 20px; }
.panel {
  margin-top: 24px; min-width: 0; background: var(--surface);
  border: 1px solid var(--border); border-radius: 12px; box-shadow: var(--shadow);
  padding: 24px; display: flex; flex-direction: column; gap: 24px;
}
.segment {
  display: flex; flex-wrap: wrap; gap: 4px; width: fit-content; max-width: 100%;
  padding: 4px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg);
}
.segment button {
  appearance: none; border: 0; background: transparent; color: var(--muted);
  font: inherit; font-size: 14px; font-weight: 600; line-height: 20px;
  padding: 8px 14px; border-radius: 8px; cursor: pointer;
}
.segment button[aria-selected="true"] { background: var(--accent); color: #fff; }
.badge {
  display: inline-block; margin-left: 8px; padding: 0 6px; border-radius: 999px;
  background: var(--accent-soft); color: var(--accent-ink);
  font-size: 11px; line-height: 18px; font-weight: 600; vertical-align: 1px;
}
.segment button[aria-selected="true"] .badge { background: rgba(255,255,255,.22); color: #fff; }
.stack { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.fieldblock { position: relative; display: flex; flex-direction: column; gap: 8px; }
.keyline, .fieldhead { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
label { font-size: 13px; line-height: 20px; font-weight: 600; }
input[type="text"], input[type="password"] {
  width: 100%; min-width: 0; padding: 10px 12px;
  border: 1px solid var(--border); border-radius: 8px;
  font: inherit; font-size: 16px; line-height: 26px; color: var(--text); background: #fff;
}
input.bad { border-color: #B91C1C; }
.info {
  width: 28px; height: 28px; border-radius: 999px; border: 1px solid var(--border);
  background: #fff; color: var(--accent); font: inherit; font-size: 13px; font-weight: 700;
  font-style: italic; line-height: 20px; cursor: pointer;
}
.info[aria-expanded="true"] { background: var(--accent-soft); border-color: #C7D2FE; }
.popover {
  position: absolute; z-index: 6; top: calc(100% + 8px); left: 0;
  width: min(360px, 100%);
  background: #fff; border: 1px solid var(--border); border-radius: 12px;
  box-shadow: var(--shadow); padding: 16px;
}
.popover p { margin: 0 0 8px; font-size: 13px; line-height: 20px; }
.popover p:last-child { margin: 0; }
.popover ol { margin: 0; padding-left: 18px; font-size: 13px; line-height: 20px; }
.popover li { margin: 4px 0; }
.check { display: flex; gap: 8px; align-items: center; font-size: 13px; line-height: 20px; font-weight: 500; }
.small { margin: 0; color: var(--muted); font-size: 13px; line-height: 20px; }
.banner {
  margin: 0; background: var(--bg); border: 1px solid var(--border);
  border-radius: 12px; padding: 12px 14px; font-size: 16px; line-height: 26px;
}
.pages { margin: 0; padding-left: 18px; font-size: 13px; line-height: 20px; }
.pages li { margin: 4px 0; }
.equation { margin: 0; font-size: 16px; line-height: 26px; font-variant-numeric: tabular-nums; }
.tablewrap { max-width: 100%; min-width: 0; max-height: 480px; overflow: auto; border: 1px solid var(--border); border-radius: 12px; }
table { width: max-content; min-width: 100%; border-collapse: collapse; font-size: 14px; line-height: 20px; }
th, td { padding: 10px 12px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--border); }
th, td.mono { white-space: nowrap; }
td.source { white-space: normal; min-width: 240px; max-width: 420px; overflow-wrap: anywhere; }
th {
  position: sticky; top: 0; z-index: 1; background: var(--bg); color: var(--muted);
  font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase;
  box-shadow: inset 0 -1px 0 var(--border);
}
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.mono, code { font-family: var(--mono); font-size: 12px; }
tbody tr:nth-child(even) td { background: #FCFCFD; }
tbody tr:hover td { background: #F5F3FF; }
.pill {
  display: inline-block; border-radius: 999px; padding: 2px 8px;
  font-size: 12px; font-weight: 600; line-height: 18px; white-space: nowrap;
}
.pill.normalize { background: var(--accent-soft); color: var(--accent-ink); }
.pill.merge { background: #F3F4F6; color: #111827; }
.pill.missing { background: #FEF3C7; color: #92400E; }
.would { border: 1px solid var(--border); border-radius: 12px; background: var(--bg); padding: 16px; }
.would h3 { margin: 0 0 4px; font-size: 16px; line-height: 26px; }
.would p { margin: 0 0 8px; color: var(--muted); font-size: 13px; line-height: 20px; }
.would ul { list-style: none; margin: 0; padding: 0; max-height: 220px; overflow: auto; }
.would li { padding: 6px 0; border-top: 1px solid var(--border); }
.would code { color: var(--text); overflow-wrap: anywhere; }
.lock { font-size: 12px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; border-radius: 999px; padding: 2px 8px; border: 1px solid var(--border); }
.lock.on { background: var(--accent-soft); color: var(--accent-ink); border-color: #C7D2FE; }
.lock.off { background: var(--bg); color: var(--muted); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.field-error { margin: 0; color: var(--danger); font-size: 13px; line-height: 20px; font-weight: 600; }
.alert {
  margin: 0; border: 1px solid var(--danger-border); background: var(--danger-bg);
  color: var(--danger); border-radius: 8px; padding: 12px 14px; font-size: 16px; line-height: 26px;
}
.stats { display: flex; flex-wrap: wrap; gap: 16px 24px; margin: 0; min-width: 0; max-width: 100%; }
.stats div { min-width: 0; max-width: 100%; }
.stats b, .small, .banner { overflow-wrap: anywhere; }
.stats b { display: block; font-size: 28px; line-height: 36px; font-variant-numeric: tabular-nums; letter-spacing: -0.03em; }
.stats span { color: var(--muted); font-size: 13px; line-height: 20px; }
.skel { height: 14px; border-radius: 6px; margin: 0; background: #E5E7EB; }
.skel + .skel { margin-top: 10px; }
.skel.short { width: 55%; }
.frame { width: 100%; max-width: 100%; aspect-ratio: 16 / 9; background: #0A0A0A; border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
.frame video { width: 100%; height: 100%; display: block; background: #0A0A0A; }
.honesty { margin: 24px 0 0; width: 100%; max-width: none; color: var(--muted); font-size: 13px; line-height: 20px; }
.synth { border: 1px solid var(--border); border-radius: 12px; padding: 16px 24px; background: var(--bg); }
.synth summary { cursor: pointer; font-weight: 600; }
.synth .small, .synth .equation, .synth .tablewrap, .synth .would { margin-top: 16px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; list-style: none; margin: 0 0 16px; padding: 0; }
.chips li {
  border: 1px solid var(--border); background: var(--surface); border-radius: 999px;
  padding: 4px 10px; font-size: 13px; line-height: 20px;
}
.foot { margin-top: 96px; padding-top: 24px; padding-bottom: 48px; border-top: 1px solid var(--border); }
.footline { display: flex; justify-content: space-between; gap: 12px 24px; flex-wrap: wrap; }
.foot p { margin: 0; color: var(--muted); font-size: 13px; line-height: 20px; }
.foot a { color: var(--text); font-weight: 500; text-decoration: none; margin-right: 16px; }
.foot a:hover { color: var(--accent); }
@media (max-width: 800px) {
  .metrics { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 640px) {
  .shell {
    padding-left: max(16px, env(safe-area-inset-left));
    padding-right: max(16px, env(safe-area-inset-right));
  }
  .hero, .section { padding-top: 64px; }
  .foot { margin-top: 64px; }
  h1 { font-size: 34px; line-height: 40px; }
}
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="topbar">
  <div class="shell bar">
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
      <a class="btn btn-ghost" href="mailto:surajsantlaniwork@gmail.com">Request access</a>
    </nav>
  </div>
</header>
<main id="main">
@@MAIN@@
</main>
<footer>
  <div class="shell foot">
    <ul class="chips" aria-label="Built with">
      <li>Python 3.12</li><li>FastAPI</li><li>Vercel</li><li>HubSpot CRM API v3</li>
      <li>Slack</li><li>GitHub Actions</li><li>httpx</li><li>rapidfuzz</li><li>pytest</li>
    </ul>
    <div class="footline">
      <p>Built by Suraj Santlani — Growth &amp; GTM</p>
      <p>
        <a href="https://in.linkedin.com/in/freelancersuraj" target="_blank" rel="noopener noreferrer">LinkedIn</a>
        <a href="https://github.com/rudegoat" target="_blank" rel="noopener noreferrer">GitHub</a>
      </p>
    </div>
  </div>
</footer>
@@SCRIPT@@
</body>
</html>
"""


_SCRIPT = r"""
<script>
(function(){
  var KEY_STORE = 'gtm_demo_key';
  var REMEMBER = 'gtm_demo_remember';
  var DOMAIN_ERROR = 'Enter a domain like stripe.com, or a full URL. Paths are ignored.';
  var HOST = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;

  function normalizeDomain(raw){
    var text = (raw || '').trim();
    if (!text || /\s/.test(text) || text.length > 300) return null;
    var lower = text.toLowerCase();
    if (/^(javascript|data|file|mailto):/.test(lower)) return null;
    var candidate = text.indexOf('://') === -1 ? 'https://' + text : text;
    var url;
    try { url = new URL(candidate); } catch (e) { return null; }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    if (url.username || url.password) return null;
    var host = (url.hostname || '').toLowerCase().replace(/\.$/, '');
    if (host.indexOf('www.') === 0) host = host.slice(4);
    if (!HOST.test(host)) return null;
    return host;
  }

  function closeTips(){
    document.querySelectorAll('.info').forEach(function(button){
      button.setAttribute('aria-expanded', 'false');
      var tip = document.getElementById(button.getAttribute('aria-controls'));
      if (tip) tip.hidden = true;
    });
  }
  document.querySelectorAll('.info').forEach(function(button){
    button.addEventListener('click', function(){
      var tip = document.getElementById(button.getAttribute('aria-controls'));
      var open = button.getAttribute('aria-expanded') === 'true';
      closeTips();
      if (!open && tip) {
        button.setAttribute('aria-expanded', 'true');
        tip.hidden = false;
      }
    });
  });
  document.addEventListener('click', function(event){
    if (event.target.closest('.fieldblock')) return;
    closeTips();
  });
  document.addEventListener('keydown', function(event){
    if (event.key === 'Escape') closeTips();
  });

  function demoKey(){
    var input = document.getElementById('keyinput');
    return input ? (input.value || '').trim() : '';
  }
  function renderKeyState(){
    var locked = !demoKey();
    var badge = document.getElementById('lockstate');
    badge.textContent = locked ? 'Locked' : 'Unlocked';
    badge.className = 'lock ' + (locked ? 'off' : 'on');
  }
  function persistKey(){
    var box = document.getElementById('remember');
    var value = demoKey();
    try {
      if (box.checked && value) {
        localStorage.setItem(KEY_STORE, value);
        localStorage.setItem(REMEMBER, '1');
      } else {
        localStorage.removeItem(KEY_STORE);
        localStorage.removeItem(REMEMBER);
      }
    } catch (e) {}
    renderKeyState();
  }
  var openAccess = false;
  try {
    var stored = localStorage.getItem(KEY_STORE) || '';
    var box = document.getElementById('remember');
    if (stored) {
      box.checked = true;
      document.getElementById('keyinput').value = stored;
    }
    var incoming = (new URLSearchParams(location.search).get('key') || '').trim();
    if (incoming) {
      document.getElementById('keyinput').value = incoming;
      if (box.checked) localStorage.setItem(KEY_STORE, incoming);
      history.replaceState({}, '', location.pathname);
      openAccess = true;
    }
  } catch (e) {}
  document.getElementById('keyform').addEventListener('submit', function(event){
    event.preventDefault();
    document.getElementById('keyinput').classList.remove('bad');
    var msg = document.getElementById('keymsg');
    msg.hidden = true;
    msg.textContent = '';
    persistKey();
  });
  document.getElementById('remember').addEventListener('change', persistKey);
  document.getElementById('keyinput').addEventListener('input', renderKeyState);
  renderKeyState();

  var tabs = [document.getElementById('tab-live'), document.getElementById('tab-sample')];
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
  function bindArrows(list, buttons, select){
    list.addEventListener('keydown', function(event){
      if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
      event.preventDefault();
      var current = 0;
      buttons.forEach(function(button, index){
        if (button.getAttribute('aria-selected') === 'true') current = index;
      });
      var next = buttons[(current + (event.key === 'ArrowRight' ? 1 : buttons.length - 1)) % buttons.length];
      select(next.id);
      next.focus();
    });
  }
  bindArrows(document.getElementById('demo-tabs'), tabs, selectTab);

  var modes = [document.getElementById('mode-byok'), document.getElementById('mode-access')];
  function selectMode(id){
    modes.forEach(function(mode){
      var on = mode.id === id;
      mode.setAttribute('aria-selected', on ? 'true' : 'false');
      mode.tabIndex = on ? 0 : -1;
      document.getElementById(mode.getAttribute('aria-controls')).hidden = !on;
    });
  }
  modes.forEach(function(mode){
    mode.addEventListener('click', function(){ selectMode(mode.id); });
  });
  bindArrows(document.getElementById('mode-tabs'), modes, selectMode);
  if (openAccess) selectMode('mode-access');

  document.querySelectorAll('a[href="#demo"]').forEach(function(link){
    link.addEventListener('click', function(){
      selectTab('tab-live');
      var domain = document.getElementById('domain');
      if (domain) domain.focus();
    });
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
  function showKeyError(){
    selectTab('tab-live');
    selectMode('mode-access');
    var input = document.getElementById('keyinput');
    var msg = document.getElementById('keymsg');
    input.classList.add('bad');
    msg.hidden = false;
    msg.textContent = 'The access key was missing or not accepted. Enter it in the access key field above and click Save key, then try again.';
    input.focus();
  }
  function skeleton(){
    return '<div class="skel"></div><div class="skel"></div><div class="skel short"></div>';
  }
  function pill(status){
    var kind = status === 'Merge' ? 'merge' : status === 'Missing' ? 'missing' : 'normalize';
    return '<span class="pill ' + kind + '">' + esc(status || 'Normalize') + '</span>';
  }
  function table(rows, withQuote){
    if (!rows.length) return '';
    var head = '<th>Status</th><th>Record</th><th>Field</th><th>Before</th><th>After</th><th>Rule</th>' + (withQuote ? '<th>Source</th>' : '');
    var body = rows.map(function(row){
      return '<tr><td>' + pill(row.status) + '</td><td class="mono">' + esc(row.record) + '</td><td class="mono">' + esc(row.field) + '</td><td class="mono">' + esc(row.before || '—') + '</td><td class="mono">' + esc(row.after || '—') + '</td><td class="mono">' + esc(row.rule) + '</td>' + (withQuote ? '<td class="source">' + esc(row.quote || '') + '</td>' : '') + '</tr>';
    }).join('');
    return '<div class="tablewrap"><table aria-label="Hygiene findings"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
  }
  function safeHttps(url){
    return typeof url === 'string' && url.indexOf('https://') === 0 ? url : '';
  }
  function renderPublic(data){
    var findings = Number(data.findings || 0);
    var link = safeHttps(data.source_url);
    var head = '<div class="stats"><div><b>' + esc(data.domain || '') + '</b><span>Domain checked</span></div><div><b>' + esc(findings) + '</b><span>Changes proposed</span></div></div>';
    if (data.page_title) head += '<p class="small">Page title: ' + esc(data.page_title) + '</p>';
    if (link) head += '<p class="small">Read <a href="' + esc(link) + '" rel="noopener noreferrer">' + esc(link) + '</a></p>';
    var rows = data.rows || [];
    var body = rows.length
      ? table(rows, true)
      : '<p class="banner">No phone or country string on that homepage needed a change.</p>';
    var same = (data.unchanged || []).map(function(item){ return esc(item.value); }).filter(Boolean);
    var unchanged = same.length ? '<p class="small">Left unchanged: ' + same.join(', ') + '.</p>' : '';
    var note = '<p class="small">' + esc(data.note || 'Nothing was written to HubSpot or Slack.') + '</p>';
    return head + body + unchanged + note;
  }
  function renderPortal(data){
    var normalized = Number(data.normalized || 0);
    var merged = Number(data.merged || 0);
    var missing = Number(data.skipped_missing || 0);
    var findings = Number(data.findings || 0);
    var equation = normalized + ' normalizations + ' + merged + ' merges + ' + missing + ' missing fields = ' + (normalized + merged + missing) + ' findings';
    var head = '<div class="stats">'
      + '<div><b>' + esc(data.contacts) + '</b><span>Contacts</span></div>'
      + '<div><b>' + esc(data.companies) + '</b><span>Companies</span></div>'
      + '<div><b>' + esc(findings) + '</b><span>Findings</span></div>'
      + '</div><p class="equation">' + esc(equation) + '</p>';
    if (data.note) head += '<p class="banner">' + esc(data.note) + '</p>';
    var rows = data.rows || [];
    var grid = rows.length ? table(rows, false) : '<p class="banner">No findings in this run.</p>';
    var lines = data.would_write || [];
    var items = lines.map(function(line){ return '<li><code>' + esc(line) + '</code></li>'; }).join('');
    var lead = data.writes_enabled
      ? (data.writes_applied ? 'HubSpot updates were applied.' : 'No HubSpot updates were applied.')
      : 'Nothing was sent to HubSpot or Slack.';
    var writes = '<div class="would"><h3>External writes</h3><p>' + esc(lead) + '</p>' + (items ? '<ul>' + items + '</ul>' : '') + '</div>';
    return head + grid + writes;
  }
  var result = document.getElementById('result');
  function setBusy(buttons, busy, label){
    buttons.forEach(function(button){
      if (!button) return;
      button.disabled = busy;
      if (busy) {
        button.dataset.label = button.textContent;
        button.textContent = 'Running…';
      } else if (button.dataset.label) {
        button.textContent = button.dataset.label;
      }
    });
    result.hidden = false;
    result.setAttribute('aria-busy', busy ? 'true' : 'false');
    if (busy) result.innerHTML = skeleton();
    if (label) label.textContent = busy ? 'Running…' : label.dataset.label || '';
  }
  function showError(status, detail){
    if (status === 401) showKeyError();
    result.textContent = '';
    var alert = document.createElement('p');
    alert.className = 'alert';
    alert.setAttribute('role', 'alert');
    alert.textContent = friendly(status, detail);
    result.appendChild(alert);
  }
  async function postRun(body, headers, buttons){
    setBusy(buttons, true);
    try {
      var response = await fetch('/run', {
        method: 'POST',
        headers: headers,
        body: JSON.stringify(body)
      });
      var payload = {};
      try { payload = await response.json(); } catch (e) { payload = {}; }
      if (!response.ok) {
        showError(response.status, payload && payload.detail);
      } else if (payload.mode === 'public_page') {
        result.innerHTML = renderPublic(payload);
      } else {
        result.innerHTML = renderPortal(payload);
      }
    } catch (e) {
      result.textContent = '';
      var failed = document.createElement('p');
      failed.className = 'alert';
      failed.setAttribute('role', 'alert');
      failed.textContent = 'The run could not be completed. Check your connection and try again.';
      result.appendChild(failed);
    }
    setBusy(buttons, false);
  }
  var liveButtons = [document.getElementById('run-live')];
  var accessButtons = [document.getElementById('run-access'), document.getElementById('fix')];
  document.getElementById('live-form').addEventListener('submit', function(event){
    event.preventDefault();
    var input = document.getElementById('domain');
    var error = document.getElementById('domain-error');
    var host = normalizeDomain(input.value);
    if (!host) {
      input.classList.add('bad');
      input.setAttribute('aria-invalid', 'true');
      error.hidden = false;
      error.textContent = DOMAIN_ERROR;
      input.focus();
      return;
    }
    input.classList.remove('bad');
    input.setAttribute('aria-invalid', 'false');
    error.hidden = true;
    error.textContent = '';
    input.value = host;
    postRun(
      {auth: 'byok', domain: host, dry_run: true},
      {'Content-Type': 'application/json', 'Accept': 'application/json'},
      liveButtons
    );
  });
  function runAccess(dry){
    postRun(
      {auth: 'access', dry_run: dry},
      {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Webhook-Secret': demoKey()},
      accessButtons
    );
  }
  document.getElementById('run-access').addEventListener('click', function(){ runAccess(true); });
  document.getElementById('fix').addEventListener('click', function(){
    if (confirm('Preview a fix pass? HubSpot and Slack change only if this server has ENABLE_WRITES turned on.')) runAccess(false);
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


def _page(byok_hour: int, owner_hour: int, owner_day: int, max_records: int) -> str:
    public = _public_block(load_public())
    sample = _sample_panel(load_sample())
    return f"""
<section class="hero">
  <div class="shell">
    <p class="eyebrow">CRM hygiene</p>
    <h1>Clean messy CRM records on a schedule.</h1>
    <p class="sub">Finds duplicate contacts and messy titles, phones, and countries, then proposes a fix.</p>
    <div class="ctas">
      <a class="btn btn-primary" href="#demo">Try it live</a>
      <a class="btn btn-ghost" href="#walkthrough">Watch walkthrough</a>
    </div>
    {_metrics(load_sample())}
  </div>
</section>
<section class="section">
  <div class="shell">
    <h2>How it works</h2>
    <ol class="stepper">
      <li><span class="step">1</span><h3>Scan</h3><p>Read contacts and companies.</p></li>
      <li><span class="step">2</span><h3>Match</h3><p>Email, then a fuzzy name.</p></li>
      <li><span class="step">3</span><h3>Normalize</h3><p>Title, phone, and country rules.</p></li>
      <li><span class="step">4</span><h3>Backfill</h3><p>Company country only. Nothing invented.</p></li>
      <li><span class="step">5</span><h3>Report</h3><p>Writes stay off unless you turn them on.</p></li>
    </ol>
  </div>
</section>
<section class="section" id="demo">
  <div class="shell">
    <h2>Check a company</h2>
    <div class="panel">
      <div class="segment" id="demo-tabs" role="tablist" aria-label="Demo">
        <button type="button" role="tab" id="tab-live" aria-controls="panel-live" aria-selected="true">Run live <span class="badge">Try it live</span></button>
        <button type="button" role="tab" id="tab-sample" aria-controls="panel-sample" aria-selected="false" tabindex="-1">Sample results</button>
      </div>
      <div role="tabpanel" id="panel-live" aria-labelledby="tab-live">
        <div class="stack">
          <div class="segment" id="mode-tabs" role="tablist" aria-label="Who pays for this run">
            <button type="button" role="tab" id="mode-byok" aria-controls="byok-fields" aria-selected="true">Use your own keys</button>
            <button type="button" role="tab" id="mode-access" aria-controls="access-fields" aria-selected="false" tabindex="-1">Demo access key</button>
          </div>
          <div id="byok-fields">
            <form id="live-form" class="stack" autocomplete="off">
              <div class="fieldblock">
                <div class="fieldhead">
                  <label for="domain">Company domain</label>
                  <button type="button" class="info" id="info-domain" aria-expanded="false" aria-controls="tip-domain" aria-label="How a run with your own keys works">i</button>
                </div>
                <input id="domain" name="domain" type="text" inputmode="url" autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="off" value="stripe.com" aria-describedby="domain-error">
                <div id="tip-domain" class="popover" role="dialog" aria-label="How a run with your own keys works" hidden>
                  <p>This repo does not call a paid model or enrichment API, so there is no provider key to paste. HubSpot and Slack are not called.</p>
                  <ol>
                    <li>Enter a bare domain, a www host, or a full URL. Paths are ignored.</li>
                    <li>The run fetches that public homepage and applies the same phone and country rules.</li>
                    <li>The domain is sent only with this request. It is not stored on the server or written to logs.</li>
                  </ol>
                  <p>Your own-key runs are limited to {int(byok_hour)} per IP per hour, because this request does not use Suraj's accounts. The homepage read stops at 1 MB. There is no model, so there is no token cap.</p>
                </div>
              </div>
              <p id="domain-error" class="field-error" hidden></p>
              <div class="actions">
                <button type="submit" class="btn btn-primary" id="run-live">Run live</button>
              </div>
            </form>
          </div>
          <div id="access-fields" hidden>
            <form id="keyform" class="stack" autocomplete="off">
              <div class="fieldblock">
                <div class="keyline">
                  <span id="lockstate" class="lock off">Locked</span>
                  <label for="keyinput">Demo access key</label>
                  <button type="button" class="info" id="info-key" aria-expanded="false" aria-controls="tip-key" aria-label="How to get a demo access key">i</button>
                </div>
                <input id="keyinput" type="password" autocomplete="off" spellcheck="false" aria-label="Demo access key">
                <div id="tip-key" class="popover" role="dialog" aria-label="How to get a demo access key" hidden>
                  <p>Suraj issues this key. Email <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a> and ask for a CRM Hygiene demo key.</p>
                  <ol>
                    <li>Paste the key here and choose Save key.</li>
                    <li>The key is sent only with this request. It is never stored on the server or written to logs.</li>
                    <li>It stays in this browser only if you tick Remember on this device.</li>
                  </ol>
                  <p>A valid key uses this server's HubSpot token, capped at {int(owner_hour)} runs per IP per hour and {int(owner_day)} runs per day across visitors. A run reads at most {int(max_records)} records.</p>
                </div>
              </div>
              <label class="check" for="remember"><input id="remember" type="checkbox"> Remember on this device</label>
              <div class="actions">
                <button id="savekey" class="btn btn-ghost" type="submit">Save key</button>
              </div>
            </form>
            <p class="small">No key? Request access: <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a></p>
            <p id="keymsg" class="field-error" hidden></p>
            <p class="small">{_esc(_access_note())}</p>
            <div class="actions">
              <button type="button" id="run-access" class="btn btn-primary">Run live</button>
              <button type="button" id="fix" class="btn btn-ghost">Preview fix pass</button>
            </div>
          </div>
          <div id="result" aria-live="polite" hidden></div>
        </div>
      </div>
      <div role="tabpanel" id="panel-sample" aria-labelledby="tab-sample" hidden>
        <div class="stack">
          {public}
          {sample}
        </div>
      </div>
    </div>
    <p class="honesty" id="honesty">Homepage rows are a real run on 12 Dec 2026. Sample contacts are synthetic, because private CRM records are not public. HubSpot and Slack stay off unless ENABLE_WRITES is on.</p>
    <noscript><p class="small">Running a live check needs JavaScript. Sample results are in the page source.</p></noscript>
  </div>
</section>
<section class="section" id="walkthrough" hidden>
  <div class="shell">
    <h2>Walkthrough</h2>
    <div class="frame">
      <video id="walkthrough-video" controls preload="metadata" playsinline poster="/walkthrough-poster.png" src="/walkthrough.mp4"></video>
    </div>
  </div>
</section>
"""


def render_index() -> str:
    main = _page(
        ratelimit.DEMO_BYOK_RATE_PER_HOUR,
        ratelimit.DEMO_RATE_PER_HOUR,
        ratelimit.DEMO_DAILY_CAP,
        config.DEMO_MAX_RECORDS,
    )
    return (_SHELL
            .replace("@@TITLE@@", "CRM Hygiene — clean messy CRM records")
            .replace("@@MAIN@@", main)
            .replace("@@SCRIPT@@", _SCRIPT))


def render_not_found() -> str:
    main = """
<section class="section">
  <div class="shell">
    <div class="panel">
      <h1>Page not found</h1>
      <p class="sub">That address is not part of this demo.</p>
      <p><a class="btn btn-primary" href="/">Back to the demo</a></p>
    </div>
  </div>
</section>
"""
    return (_SHELL
            .replace("@@TITLE@@", "Page not found — CRM Hygiene")
            .replace("@@MAIN@@", main)
            .replace("@@SCRIPT@@", ""))
