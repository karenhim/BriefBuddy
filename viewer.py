"""Evaluation dashboard: one self-contained HTML file built from runs/ and rules/.

    python viewer.py            # writes dashboard/index.html and opens it
    python viewer.py --no-open

Shows the accuracy curve across runs (the main evidence for the progress
presentations), the latest numbers, the learning gain (memory on vs. off), the
rule decisions of each reflection, and every run as a table.
"""
import argparse
import json
import webbrowser
from pathlib import Path

from sweep import RUNS_PATH

HERE = Path(__file__).parent
RULES_DIR = HERE / "rules"
OUT = HERE / "dashboard" / "index.html"


def load_runs():
    if not RUNS_PATH.exists():
        return []
    return [json.loads(l) for l in RUNS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_rule_logs():
    if not RULES_DIR.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RULES_DIR.glob("*.json"))]


def learning_gain(runs):
    """Latest version that has both a memory-on and a memory-off run."""
    latest = {}
    for r in runs:
        latest[(r["version"], r["use_memory"])] = r
    for r in reversed(runs):
        on, off = latest.get((r["version"], True)), latest.get((r["version"], False))
        if on and off:
            return {"version": r["version"], "on": on["overall"], "off": off["overall"],
                    "gain": round(on["overall"] - off["overall"], 3)}
    return None


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Behördenbrief Lite - evaluation</title>
<style>
.viz-root { color-scheme: light;
  --surface-0:#f6f6f4; --surface-1:#ffffff; --text-primary:#191919; --text-secondary:#666666;
  --grid:#e6e6e6; --axis:#bdbdbd;
  --series-1:#257de0; --series-2:#f47230; --series-3:#00b894; --series-4:#f2a600;
  --good:#008a17; --critical:#d92d2d; }
@media (prefers-color-scheme: dark) { :root:where(:not([data-theme="light"])) .viz-root {
  color-scheme: dark; --surface-0:#111111; --surface-1:#191919; --text-primary:#efefef;
  --text-secondary:#9c9c9c; --grid:#2c2c2c; --axis:#4a4a4a;
  --series-1:#338ced; --series-2:#e76624; --series-3:#00a888; --series-4:#d28e05;
  --good:#0aac23; --critical:#eb6263; } }
* { box-sizing: border-box; }
body { margin:0; font:14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
.viz-root { background:var(--surface-0); color:var(--text-primary); min-height:100vh; padding:24px; }
main { max-width:1040px; margin:0 auto; }
h1 { font-size:22px; margin:0 0 4px; } h2 { font-size:16px; margin:0 0 12px; }
.sub { color:var(--text-secondary); margin:0 0 20px; }
.card { background:var(--surface-1); border-radius:10px; padding:18px 20px; margin-bottom:16px; }
.tiles { display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:12px; margin-bottom:16px; }
.tile { background:var(--surface-1); border-radius:10px; padding:14px 16px; }
.tile .label { color:var(--text-secondary); font-size:12px; }
.tile .value { font-size:28px; font-weight:600; font-variant-numeric:tabular-nums; }
.tile .note { color:var(--text-secondary); font-size:12px; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--grid); }
th { color:var(--text-secondary); font-weight:500; font-size:12px; }
td.num, th.num { text-align:right; }
.legend { display:flex; gap:16px; flex-wrap:wrap; margin-bottom:8px; color:var(--text-secondary); font-size:12px; }
.legend span::before { content:""; display:inline-block; width:14px; height:2px; margin-right:6px;
  vertical-align:middle; background:var(--c); }
.chart { position:relative; }
.tip { position:absolute; pointer-events:none; background:var(--surface-1); color:var(--text-primary);
  border:1px solid var(--grid); border-radius:6px; padding:8px 10px; font-size:12px;
  box-shadow:0 2px 8px rgba(0,0,0,.15); display:none; white-space:nowrap; }
.kept { color:var(--good); } .rejected { color:var(--critical); }
.empty { color:var(--text-secondary); }
</style></head>
<body><div class="viz-root"><main>
<h1>Behördenbrief Lite: evaluation</h1>
<p class="sub">Field accuracy on the gold set, run by run. Built from runs/runs.jsonl and rules/*.json.</p>
<div class="tiles" id="tiles"></div>
<div class="card"><h2>Accuracy across runs (memory on)</h2>
  <div class="legend" id="legend"></div><div class="chart" id="chart"></div></div>
<div class="card"><h2>Rule decisions by reflection</h2><div id="rules"></div></div>
<div class="card"><h2>All runs</h2><div id="runs"></div></div>
</main></div>
<script>
const RUNS = __RUNS__;
const RULES = __RULES__;
const GAIN = __GAIN__;
const SERIES = [["overall","Overall","--series-1"],["sender","Sender","--series-2"],
                ["deadline","Deadline","--series-3"],["action","Action","--series-4"]];
const pct = v => v == null ? "–" : (v * 100).toFixed(1) + "%";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const val = (r, key) => key === "overall" ? r.overall : r.accuracy[key];

function tiles() {
  const on = RUNS.filter(r => r.use_memory);
  const last = on[on.length - 1], first = on[0];
  const t = (label, value, note) => `<div class="tile"><div class="label">${label}</div>
    <div class="value">${value}</div><div class="note">${note}</div></div>`;
  if (!last) { document.getElementById("tiles").innerHTML =
    `<div class="tile empty">No runs yet: python sweep.py</div>`; return; }
  const delta = last.overall - first.overall;
  document.getElementById("tiles").innerHTML =
    t("Field accuracy (latest)", pct(last.overall),
      `${esc(last.tag)}, ${last.n} letters; ${delta >= 0 ? "+" : ""}${(delta * 100).toFixed(1)} pts since first run`) +
    t("Deadline miss rate", pct(last.deadline_miss_rate), "letters with a deadline, wrong or none found") +
    t("Learning gain", GAIN ? `${GAIN.gain >= 0 ? "+" : ""}${(GAIN.gain * 100).toFixed(1)} pts` : "–",
      GAIN ? `${esc(GAIN.version)}: memory on ${pct(GAIN.on)} vs off ${pct(GAIN.off)}` : "run sweep.py --no-memory") +
    t("Cost per letter", "€" + (last.eur_per_letter ?? 0).toFixed(4), `${last.tokens_per_letter} tokens (extraction)`);
}

function chart() {
  const runs = RUNS.filter(r => r.use_memory);
  const host = document.getElementById("chart");
  document.getElementById("legend").innerHTML =
    SERIES.map(([, name, c]) => `<span style="--c:var(${c})">${name}</span>`).join("");
  if (runs.length === 0) { host.innerHTML = `<p class="empty">No runs yet.</p>`; return; }
  const W = 980, H = 300, m = {l: 44, r: 80, t: 12, b: 34};
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const x = i => m.l + (runs.length === 1 ? iw / 2 : i * iw / (runs.length - 1));
  const y = v => m.t + (1 - v) * ih;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Accuracy per run">`;
  for (const g of [0, .25, .5, .75, 1]) s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(g)}" y2="${y(g)}"
    stroke="var(--grid)"/><text x="${m.l - 8}" y="${y(g) + 4}" text-anchor="end" font-size="11"
    fill="var(--text-secondary)">${g * 100}%</text>`;
  const step = Math.ceil(runs.length / 12);
  runs.forEach((r, i) => { if (i % step === 0 || i === runs.length - 1) s += `<text x="${x(i)}" y="${H - 12}"
    text-anchor="middle" font-size="11" fill="var(--text-secondary)">${esc(r.version)}</text>`; });
  const ends = [];
  for (const [key, name, c] of SERIES) {
    const pts = runs.map((r, i) => [x(i), y(val(r, key))]);
    if (pts.length > 1) s += `<polyline fill="none" stroke="var(${c})" stroke-width="2"
      stroke-linejoin="round" points="${pts.map(p => p.join(",")).join(" ")}"/>`;
    for (const [px, py] of pts) s += `<circle cx="${px}" cy="${py}" r="4" fill="var(${c})"
      stroke="var(--surface-1)" stroke-width="2"/>`;
    ends.push({name, y: pts[pts.length - 1][1], x: pts[pts.length - 1][0]});
  }
  ends.sort((a, b) => a.y - b.y);                      // spread end labels so they don't collide
  for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 13);
  for (const e of ends) s += `<text x="${e.x + 10}" y="${e.y + 4}" font-size="11"
    fill="var(--text-primary)">${e.name}</text>`;
  s += `<line id="xh" y1="${m.t}" y2="${m.t + ih}" stroke="var(--axis)" visibility="hidden"/>`;
  s += `<rect x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent" id="hit"/></svg>
        <div class="tip" id="tip"></div>`;
  host.innerHTML = s;
  const svg = host.querySelector("svg"), tip = document.getElementById("tip"), xh = document.getElementById("xh");
  document.getElementById("hit").addEventListener("mousemove", ev => {
    const p = svg.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY;
    const loc = p.matrixTransform(svg.getScreenCTM().inverse());
    const i = runs.length === 1 ? 0 : Math.max(0, Math.min(runs.length - 1, Math.round((loc.x - m.l) / (iw / (runs.length - 1)))));
    const r = runs[i];
    xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
    tip.innerHTML = `<b>${esc(r.tag)}</b> · ${esc(r.ts)}<br>${r.n} letters, ${r.n_rules} rules${r.note ? " · " + esc(r.note) : ""}<br>` +
      SERIES.map(([k, n]) => `${n}: ${pct(val(r, k))}`).join("<br>");
    const box = host.getBoundingClientRect(), sx = ev.clientX - box.left;
    tip.style.display = "block";
    tip.style.left = Math.min(sx + 14, box.width - tip.offsetWidth - 4) + "px";
    tip.style.top = "20px";
  });
  document.getElementById("hit").addEventListener("mouseleave", () => {
    tip.style.display = "none"; xh.setAttribute("visibility", "hidden"); });
}

function rules() {
  const host = document.getElementById("rules");
  if (!RULES.length) { host.innerHTML = `<p class="empty">No reflection yet: python reflection.py --from v0 --to v1</p>`; return; }
  host.innerHTML = RULES.map(l => `<p><b>${esc(l.from)} → ${esc(l.to)}</b>: accuracy ${pct(l.baseline_acc)} → ${pct(l.final_acc)}
    (${l.n_mistakes} mistakes, ${l.n_corrections} user corrections)</p>
    <table><tr><th>Candidate rule</th><th>Field</th><th class="num">Accuracy</th><th class="num">vs.</th><th>Decision</th></tr>
    ${l.trials.map(t => `<tr><td>${esc(t.rule)}</td><td>${esc(t.field)}</td><td class="num">${pct(t.accuracy)}</td>
      <td class="num">${pct(t.compared_to)}</td><td class="${t.kept ? "kept" : "rejected"}">${t.kept ? "✓ kept" : "✗ rejected"}</td></tr>`).join("")
      || `<tr><td colspan="5" class="empty">no candidates proposed</td></tr>`}</table>`).join("");
}

function table() {
  const host = document.getElementById("runs");
  if (!RUNS.length) { host.innerHTML = `<p class="empty">No runs yet.</p>`; return; }
  host.innerHTML = `<table><tr><th>When</th><th>Run</th><th>Memory</th><th class="num">Letters</th>
    <th class="num">Overall</th><th class="num">Sender</th><th class="num">Deadline</th><th class="num">Action</th>
    <th class="num">Deadline miss</th><th class="num">€/letter</th><th>Note</th></tr>` +
    RUNS.slice().reverse().map(r => `<tr><td>${esc(r.ts)}</td><td>${esc(r.tag)}</td><td>${r.use_memory ? "on" : "off"}</td>
      <td class="num">${r.n}</td><td class="num">${pct(r.overall)}</td><td class="num">${pct(r.accuracy.sender)}</td>
      <td class="num">${pct(r.accuracy.deadline)}</td><td class="num">${pct(r.accuracy.action)}</td>
      <td class="num">${pct(r.deadline_miss_rate)}</td><td class="num">${(r.eur_per_letter ?? 0).toFixed(5)}</td>
      <td>${esc(r.note)}</td></tr>`).join("") + `</table>`;
}

tiles(); chart(); rules(); table();
</script></body></html>
"""


def build(out=OUT):
    runs = load_runs()
    html = (PAGE.replace("__RUNS__", json.dumps(runs).replace("</", "<\\/"))
                .replace("__RULES__", json.dumps(load_rule_logs()).replace("</", "<\\/"))
                .replace("__GAIN__", json.dumps(learning_gain(runs))))
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    path = build()
    print(f"written to {path}")
    if not args.no_open:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    main()
