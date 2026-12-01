"""Build the slide deck, the self-playing video, and the speaker script.

    pixi run presentation

Writes presentation/slides.html (arrow keys), presentation/video.html (plays
itself with captions; a computer voice or silent teleprompter mode), and
presentation/script.html (what each member says, and when).

Measures, counts, and code excerpts are read from results/ and vrptw/ at build
time.  A few fixed facts (the worked example's values, the mean congestion
factor, the prototype's 1,070.565 plan) are typed in and documented in README.
The video's terminal scenes replay a real run, captured here on a fresh copy.
"""

import ast
import base64
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vrptw.checker import check_decision  # noqa: E402
from vrptw.loader import load_instance  # noqa: E402
RES = ROOT / "results"
OUT = ROOT / "presentation"
TEAM = ["Sadie Crawford", "Zacc Gleason", "Annabelle Kemp"]
SADIE, ZACC, ANNABELLE = TEAM


def img(path):
    return "data:image/png;base64," + base64.b64encode((ROOT / path).read_bytes()).decode()


def excerpt(module, name, first=None, last=None):
    """Source of one function (optionally a line range of it), for code slides."""
    _source = (ROOT / "vrptw" / module).read_text(encoding="utf-8")
    for _node in ast.walk(ast.parse(_source)):
        if isinstance(_node, (ast.FunctionDef, ast.ClassDef)) and _node.name == name:
            _lines = _source.splitlines()[_node.lineno - 1:_node.end_lineno]
            _start = _node.lineno
            if first is not None:
                _lines = _lines[first:last]
                _start += first
            return _start, "\n".join(_lines)
    raise KeyError(name)


def code_block(module, name, first=None, last=None, highlight=()):
    _start, _text = excerpt(module, name, first, last)
    _rows = []
    for _i, _line in enumerate(_text.splitlines()):
        _cls = ' class="hl"' if any(h in _line for h in highlight) else ""
        _rows.append(f'<span{_cls}><i>{_start + _i}</i>{html.escape(_line) or " "}</span>')
    return f'<div class="file">vrptw/{module}</div><pre class="code">{"".join(_rows)}</pre>'


# --- results ---------------------------------------------------------------------

with open(RES / "comparison.csv", newline="", encoding="utf-8") as _f:
    ROWS = {(r["instance"], r["method"]): r for r in csv.DictReader(_f)}
STRESS = json.loads((RES / "stress" / "stress_summary.json").read_text())["summary"]
with open(RES / "stress" / "sensitivity.csv", newline="", encoding="utf-8") as _f:
    SENS = {(float(r["mean_congestion"]), r["method"]): r for r in csv.DictReader(_f)}
INSTANCES = ["hand_checkable", "development_small", "development_medium", "development_large"]
# The step-by-step recordings (pixi run walkthrough) and the order experiment (pixi run order).
WALK = {n: json.loads((RES / "walkthrough" / f"{n}.json").read_text()) for n in ("hand_checkable", "development_small")}
with open(RES / "order_experiment.csv", newline="", encoding="utf-8") as _f:
    ORDER = list(csv.DictReader(_f))
WALK_JS = (ROOT / "docs" / "walkthrough.js").read_text(encoding="utf-8")


def f(x, d=1):
    return f"{float(x):,.{d}f}"


def saving(name):
    _a = float(ROWS[(name, "rule")]["total_travel_time"])
    _b = float(ROWS[(name, "researched")]["total_travel_time"])
    return _a - _b, 100 * (_a - _b) / _a


MED_SAVE, MED_PCT = saving("development_medium")
LRG_SAVE, LRG_PCT = saving("development_large")
R_MED, X_MED = ROWS[("development_medium", "rule")], ROWS[("development_medium", "researched")]
SR, SX = STRESS["rule"], STRESS["researched"]


def comparison_table():
    _body = ""
    for _n in INSTANCES:
        _r, _x = ROWS[(_n, "rule")], ROWS[(_n, "researched")]
        _s, _p = saving(_n)
        _body += (f"<tr><td>{_n}</td><td>{_r['customers']}</td><td>{f(_r['total_travel_time'], 3)}</td>"
                  f"<td><b>{f(_x['total_travel_time'], 3)}</b></td><td>{_p:.1f}%</td>"
                  f"<td>{_r['vehicles_used']} → {_x['vehicles_used']}</td>"
                  f"<td>{_r['self_crossings']} / {_x['self_crossings']}</td>"
                  f"<td>{float(_r['computation_time_s']):.3f} / {float(_x['computation_time_s']):.1f}</td></tr>")
    _body += ("<tr><td>edge_case</td><td>10</td><td colspan='6'>both methods: “no feasible decision found” "
              "(C010 demand 65 &gt; capacity 60)</td></tr>")
    return ("<table><thead><tr><th>Instance</th><th>n</th><th>Rule travel</th><th>Researched travel</th>"
            "<th>Saving</th><th>Vehicles</th><th>Self-crossings<br>rule / ours</th><th>Time (s)<br>rule / ours</th>"
            f"</tr></thead><tbody>{_body}</tbody></table>")


def stress_table():
    _rows = [("Mean total travel (min)", f(SR["travel_mean"]), f(SX["travel_mean"])),
             ("90th percentile total travel (min)", f(SR["travel_p90"]), f(SX["travel_p90"])),
             ("Mean / 90th pct vehicles used", f"{SR['vehicles_mean']:.0f} / {SR['vehicles_p90']:.0f}",
              f"{SX['vehicles_mean']:.0f} / {SX['vehicles_p90']:.0f}"),
             ("Scenarios with ≥ 1 violation (of 30)", SR["scenarios_with_violation"], SX["scenarios_with_violation"]),
             ("Violations in total", SR["violations_total"], SX["violations_total"]),
             ("… late service starts / late returns", f"{SR['late_services_total']} / {SR['late_returns_total']}",
              f"{SX['late_services_total']} / {SX['late_returns_total']}"),
             ("Minutes late per scenario, mean", f(SR["lateness_mean_min"], 2), f(SX["lateness_mean_min"], 2))]
    _body = "".join(f"<tr><td>{a}</td><td>{b}</td><td><b>{c}</b></td></tr>" for a, b, c in _rows)
    return f"<table><thead><tr><th>30 scenarios, development_medium</th><th>Rule</th><th>Researched</th></tr></thead><tbody>{_body}</tbody></table>"


def sensitivity_table():
    _body = ""
    for _level in (1.0, 1.1, 1.2, 1.3):
        _r, _x = SENS[(_level, "rule")], SENS[(_level, "researched")]
        _body += (f"<tr><td>×{_level:.1f}</td><td>{_r['scenarios_with_violation']} / <b>{_x['scenarios_with_violation']}</b></td>"
                  f"<td>{_r['violations_total']} / <b>{_x['violations_total']}</b></td>"
                  f"<td>{_r['late_returns_total']} / <b>{_x['late_returns_total']}</b></td>"
                  f"<td>{f(_r['lateness_mean_min'])} / <b>{f(_x['lateness_mean_min'])}</b></td></tr>")
    return ("<table><thead><tr><th>Mean congestion</th><th>Days with a violation<br>rule / ours</th>"
            "<th>Violations<br>rule / ours</th><th>Late returns<br>rule / ours</th><th>Min late per day<br>rule / ours</th>"
            f"</tr></thead><tbody>{_body}</tbody></table>")


# --- slides: (speaker, title, body html, script paragraphs, seconds) -------------------

SLIDES = []


def slide(speaker, title, body, script, pause, kind=""):
    """pause: seconds for on-screen actions; speech is timed at 140 words per minute,
    not counting the [SCREEN: ...] cues."""
    _spoken = [re.sub(r"\[SCREEN:[^\]]*\]", "", p) for p in script]
    _words = sum(len(p.split()) for p in _spoken)
    SLIDES.append({"speaker": speaker, "title": title, "body": body, "script": script,
                   "seconds": round(_words / 140 * 60) + pause, "kind": kind})


def snippet(module, marker, count, highlight=()):
    """count lines of vrptw/module starting at the line that contains marker."""
    _lines = (ROOT / "vrptw" / module).read_text(encoding="utf-8").splitlines()
    _start = next(i for i, line in enumerate(_lines) if marker in line)
    _rows = []
    for _i, _line in enumerate(_lines[_start:_start + count]):
        _cls = ' class="hl"' if any(h in _line for h in highlight) else ""
        _rows.append(f'<span{_cls}><i>{_start + 1 + _i}</i>{html.escape(_line) or " "}</span>')
    return f'<div class="file">vrptw/{module}</div><pre class="code">{"".join(_rows)}</pre>'


# Facts read from the submitted results.
_LARGE_RULE = json.loads((RES / "decisions" / "development_large" / "rule" / "decision.json").read_text())
_LARGE_DATA = load_instance(ROOT / "development_large")
_CROSS_ROUTES = sum(1 for r in check_decision(_LARGE_DATA, _LARGE_RULE)["routes"] if r["self_crossings"])
_CROSSINGS = int(ROWS[("development_large", "rule")]["self_crossings"])
_RUN = {n: json.loads((RES / "decisions" / n / "researched" / "run_info.json").read_text())
        for n in ("development_medium", "development_large")}
_CHAINS_L = [c["best_cost"] for c in _RUN["development_large"]["chain_results"]]
_CHAINS_M = [c["best_cost"] for c in _RUN["development_medium"]["chain_results"]]
_REJECTED = sum(c["rejected_infeasible"] for c in _RUN["development_large"]["chain_results"])
_ITERS = sum(c["iterations_run"] for c in _RUN["development_large"]["chain_results"])
with open(RES / "stress" / "stress_results.csv", newline="", encoding="utf-8") as _f:
    _SROWS = list(csv.DictReader(_f))
_GAPS = [float(a["total_travel_time"]) - float(b["total_travel_time"])
         for a, b in zip([r for r in _SROWS if r["method"] == "rule"], [r for r in _SROWS if r["method"] == "researched"])]
_BOTH = [s for s in range(1, 31)
         if all(int(r["violations"]) > 0 for r in _SROWS if int(r["scenario"]) == s)]
_S11 = SENS[(1.1, "rule")], SENS[(1.1, "researched")]
_S13 = SENS[(1.3, "rule")], SENS[(1.3, "researched")]
_EXTRAS = [float(SENS[(l, "rule")]["travel_mean"]) - float(SENS[(l, "researched")]["travel_mean"]) for l in (1.0, 1.1, 1.2, 1.3)]
_EXTRA_LO, _EXTRA_HI = min(_EXTRAS), max(_EXTRAS)
_BAD = "; ".join(f"{SENS[(l, 'rule')]['scenarios_with_violation']} vs {SENS[(l, 'researched')]['scenarios_with_violation']} of 30"
                 + (" at plan" if l == 1.0 else f" at +{round((l - 1) * 100)}%") for l in (1.0, 1.1, 1.2, 1.3))
# At planned traffic: 30 days x the daily saving, per extra bad day.
_PER_DAY = 30 * _EXTRAS[0] / max(1, int(SX["scenarios_with_violation"]) - int(SR["scenarios_with_violation"]))
_TESTS = int(re.search(r"(\d+) tests? collected", subprocess.run(
    [sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT, capture_output=True, text=True).stdout).group(1))
_MED_T = float(X_MED["computation_time_s"])
_LRG_T = float(ROWS[("development_large", "researched")]["computation_time_s"])

slide(SADIE, "Planning delivery routes", f"""
<div class="hero">
  <p class="eyebrow">OM 522 · Team project · Option 3 · Final submission</p>
  <h1>Planning delivery routes<br><span>with capacity, time windows, and shifts</span></h1>
  <p class="names">{' · '.join(TEAM)}</p>
  <div class="kpis">
    <div><b>{MED_PCT:.0f}%</b><span>less travel than the rule to beat<br>(45-customer day)</span></div>
    <div><b>{R_MED['vehicles_used']} → {X_MED['vehicles_used']}</b><span>vehicles used</span></div>
    <div><b>0</b><span>self-crossings in our plans<br>(rule: {_CROSSINGS} on 120 customers)</span></div>
  </div>
</div>""", [
    f"Hi, we're {SADIE}, {ZACC}, and {ANNABELLE}, and this is our final submission for option 3, planning delivery routes.",
    f"The headline: on the 45-customer day our method drives {MED_PCT:.0f} percent less than the rule to beat, with {X_MED['vehicles_used']} trucks instead of {R_MED['vehicles_used']}, and none of our routes crosses itself.",
], 3, "title")

slide(SADIE, "The decision", """
<div class="two">
 <div>
  <h3>Who decides, and what</h3>
  <p>Every morning a <b>dispatcher</b> at one depot assigns each customer to a vehicle and chooses the order of stops on each route, before any driver leaves.</p>
  <h3>What makes it hard</h3>
  <ul><li><b>Capacity:</b> a route's total demand cannot exceed the vehicle's capacity.</li>
  <li><b>Time windows:</b> service must start inside the window. Arriving early means waiting; arriving late is not allowed.</li>
  <li><b>Shifts:</b> leave at shift start and return by shift end.</li>
  <li>Every customer is served exactly once.</li></ul>
 </div>
 <div>
  <h3>How we score a plan</h3>
  <ul><li><b>Primary:</b> total travel time (excludes waiting and service).</li>
  <li><b>Secondary:</b> vehicles used.</li><li>Plus computation time.</li></ul>
  <div class="callout"><h3>Our added assumption</h3><p>A route may <b>not cross itself</b> on the map. A driver shouldn't cut back across their own path. Different routes may cross. Here travel time equals straight-line distance (within 0.0005 min), so uncrossing a route also shortens it.</p></div>
 </div>
</div>""", [
    "Each morning a dispatcher decides which truck serves each customer and the order of its stops, under truck capacities, customer time windows, and driver shifts.",
    "We score plans by total driving time, then vehicles used, and always report computation time.",
    "We added one assumption: a route can't cross itself on the map, because a driver shouldn't cut back across their own path. In this data, uncrossing a route also makes it shorter.",
], 3)

def capture_demo():
    """Run the demo commands for real on fresh copies; return the terminal text.

    The folders live in a temporary directory shown as ~ (the video replays this
    text; the live recording types the same commands in Git Bash)."""
    _home = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "development_medium", _home / "fresh_day")
    shutil.copytree(ROOT / "hand_checkable", _home / "bad_day")
    _rows = (ROOT / "hand_checkable" / "customers.csv").read_text(encoding="utf-8").splitlines()
    (_home / "bad_day" / "customers.csv").write_text(  # the window_end column deleted
        "".join(",".join(r.split(",")[:6]) + "\n" for r in _rows), encoding="utf-8")
    _steps = [("cp -r development_medium ~/fresh_day", None),
              ("pixi run solve ~/fresh_day ~/out_ours", ["solve", "fresh_day", "out_ours"]),
              ("pixi run rule ~/fresh_day ~/out_rule", ["solve", "fresh_day", "out_rule", "--method", "rule"]),
              ("pixi run check ~/fresh_day ~/out_ours/decision.json | tail -3", ["check", "fresh_day", "out_ours/decision.json"]),
              ("pixi run solve edge_case ~/out_edge", ["solve", str(ROOT / "edge_case"), "out_edge"]),
              ("cut -d, -f1-6 hand_checkable/customers.csv > ~/bad_day/customers.csv", None),
              ('pixi run solve ~/bad_day ~/out_bad; echo "exit $?"', ["solve", "bad_day", "out_bad"])]
    _text = ""
    for _shown, _args in _steps:
        _text += f"$ {_shown}\n"
        if _args is None:
            continue
        _run = subprocess.run([sys.executable, "-m", "vrptw", *_args], cwd=_home, capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(ROOT)})
        _lines = (_run.stdout + _run.stderr).strip().replace("\\", "/").replace("wrote out", "wrote ~/out").splitlines()
        if _args[0] == "check":
            _lines = _lines[-3:]
        if "bad_day" in _args:
            _lines.append(f"exit {_run.returncode}")
        _text += "\n".join(_lines) + "\n"
    _first = json.loads((_home / "out_ours" / "decision.json").read_text(encoding="utf-8"))["routes"][0]
    shutil.rmtree(_home, ignore_errors=True)
    return _text, _first


DEMO, DEMO_ROUTE = capture_demo()
# The first route of that run's decision.json, times rounded to 0.1 min for the slide.
_ROUTE_SHOWN = {k: v if k in ("vehicle_id", "visits") else [round(x, 1) for x in v] if isinstance(v, list) else round(v, 1)
                for k, v in DEMO_ROUTE.items()}

slide(SADIE, "Live demo: a fresh instance", f"""
<div class="two">
<div>
<p>Git Bash, from the repository root, on a <b>copied</b> instance (a real run, recorded when this deck was built):</p>
<pre class="term replay" data-text="{html.escape(DEMO)}">{html.escape(DEMO)}</pre>
</div>
<div>
<h3>What each run must do (guide 4.3)</h3>
<table><tbody>
<tr><td>Valid input</td><td>writes <code>decision.json</code> + <code>summary.md</code>, exit 0</td></tr>
<tr><td>Valid but infeasible (<code>edge_case</code>)</td><td>prints “no feasible decision found”, no <code>decision.json</code>, exit 0</td></tr>
<tr><td>Malformed (<code>window_end</code> deleted)</td><td>“input error: customers.csv, column 'window_end' …”, no <code>decision.json</code>, exit 2</td></tr>
</tbody></table>
<p class="small">The first route in that run's <code>decision.json</code> (times rounded here):</p>
<pre class="term route-json">{html.escape(json.dumps(_ROUTE_SHOWN))}</pre>
<p class="small"><code>summary.md</code> lists the measures, the checker's verdict, the seed, the stopping rule, and the run time. The checker and the tests come later in the video.</p>
</div></div>""", [
    "[SCREEN: terminal, run the copy, solve, and rule commands] Here's the instructor's run. I copy the medium instance to a new folder, so nothing's pre-computed, and run the documented solve command with default settings. We've cut the half-minute wait. Then the rule to beat on the same folder.",
    "[SCREEN: point at the two printed lines, then run the check command] Each run prints its driving time, trucks, and the checker's verdict, and writes decision.json and a summary.",
    "[SCREEN: run the edge case, then the malformed copy] On the edge case, one customer needs 65 units and every truck holds 60, so the tool prints 'no feasible decision found' and writes no decision. And if I delete a required column, it names the file and the column and exits with an error.",
], 22, "demo")

slide(SADIE, "Method 1: the rule to beat", f"""
<div class="two">
<div>
<h3>Nearest feasible neighbor, one vehicle at a time</h3>
<ol><li>Take vehicles in identifier order; each leaves at its shift start.</li>
<li>Drive to the <b>nearest</b> unserved customer (ties by ID) that<br>· fits the remaining capacity,<br>· can start service by its window end,<br>· still allows a return by the shift end.</li>
<li>No customer qualifies → return; the next vehicle starts.</li>
<li>Anyone left unserved → “no feasible decision found”.</li></ol>
<p class="small">Deterministic, no seed. Implemented as written, so it doesn't apply our crossing rule: {_CROSS_ROUTES} of its routes cross themselves on the large case.</p>
</div>
<div>
<h3>Required test 1: it reproduces the worked example</h3>
<table><thead><tr><th>Vehicle</th><th>Visits</th><th>Return</th></tr></thead><tbody>
<tr><td>V01</td><td>C003 → C002 → C004</td><td>361.875</td></tr>
<tr><td>V02</td><td>C001 → C005 → C006</td><td>289.403</td></tr></tbody></table>
<div class="kpis small-k"><div><b>352.417</b><span>total travel (min), matches</span></div><div><b>232.861</b><span>waiting (min), matches</span></div></div>
<p class="small">Every arrival and service start matches <code>worked-example/solution.json</code>.</p>
</div></div>""", [
    "Method one is the rule to beat, exactly as the brief states it. Trucks go out in ID order, and each keeps driving to the nearest unserved customer it can still legally serve. When nothing qualifies, the next truck starts.",
    f"Required test one checks it reproduces the worked example exactly: the same routes, the same times, and 352.417 minutes of travel. Because it's implemented as written, it ignores our crossing rule, and {_CROSS_ROUTES} of its routes cross themselves on the large case.",
], 3)

slide(SADIE, "Walk-through: the rule to beat (agent-drafted)", snippet(
    "rule.py", "_unserved = set(range(1, inst.n + 1))", 25, highlight=("_key = (", "EPS")) + """
<div class="note"><b>What was unclear:</b> the agent breaks ties by node number, which is only "ties by customer identifier" if nodes are numbered in sorted-ID order (they are: <code>core.py</code> sorts the IDs as strings, the class convention, and the supplied IDs are zero-padded). It also uses the shared 1e-9 tolerance in <code>core.py</code> at window and shift ends. <b>How we checked:</b> no supplied instance has an exact tie, so we confirmed the ordering by reading <code>core.py</code>; we traced the first stops of hand_checkable by hand; the test reproduces every time in the worked example; and reversing every file's rows gives the same routes.</div>""", [
    "[SCREEN: rule.py] My component is the rule to beat, which our coding agent drafted. It skips customers that don't fit, can't start in time, or wouldn't leave time to get home, and keeps the smallest key: travel time first, then node number.",
    "What was unclear was the tie-break. The brief says ties go by customer ID, but the code uses the node number. Those match only because IDs are sorted as strings and are zero-padded, so C009 comes before C010.",
    "How we checked it: no supplied instance has an exact tie, so we read the code to confirm the ordering, traced the first stops of the hand-checkable case by hand, and reversed every file's rows: same routes.",
], 3, "code")

_MED_RUN = _RUN["development_medium"]
_MED_BUILT = next(s["constructed"] for s in _MED_RUN["starts"]
                  if abs(s.get("after_local_search", -1) - _MED_RUN["start_cost"]) < 1e-9)
_SMALL = WALK["development_small"]
_ROUND = next((r for r in _SMALL["rebuild"] if r["verdict"].startswith("new best")), _SMALL["rebuild"][0])  # the round the video shows


def walk(case, mode):
    """An animated step-through of the recorded run (docs/walkthrough.js)."""
    return f'<div class="walkhost" data-case="{case}" data-mode="{mode}"></div>'


ORDER_NAMES = ["<b>Ours:</b> polish first, and after every rebuild", "Rebuild first, polish after every rebuild",
               "Polish first, rebuild without polishing", "Rebuild first, polish once at the end"]
_FLOWS = list(dict.fromkeys(r["flow"] for r in ORDER))  # in the order of experiments.FLOWS; ours first
_FINAL = {(r["instance"], r["flow"]): float(r["final_travel"]) for r in ORDER}
_LOWEST = {n: min(_FINAL[(n, fl)] for fl in _FLOWS) for n in INSTANCES}


def _pct(case, flow):
    """How much more driving order number `flow` ends with than ours, in percent (one decimal)."""
    _ours = _FINAL[(case, _FLOWS[0])]
    return f"{100 * (_FINAL[(case, _FLOWS[flow])] - _ours) / _ours:.1f}"


def order_table():
    _head = "".join(f"<th>{n.replace('development_', '').replace('_', '-')}</th>" for n in INSTANCES)
    _body = ""
    for _name, _flow in zip(ORDER_NAMES, _FLOWS):
        _cells = ""
        for _n in INSTANCES:
            _v = _FINAL[(_n, _flow)]
            _cells += f"<td>{'<b>' if _v - _LOWEST[_n] < 1e-6 else ''}{_v:,.1f}{'</b>' if _v - _LOWEST[_n] < 1e-6 else ''}</td>"
        _body += f"<tr><td>{_name}</td>{_cells}</tr>"
    return f"<table class='order'><thead><tr><th>Final driving (min)</th>{_head}</tr></thead><tbody>{_body}</tbody></table>"


slide(ZACC, "Method 2 in plain words", f"""
<p class="lead">Our method works the way a careful dispatcher with a map and a pencil would, thousands of times faster.</p>
<div class="flow">
 <div><span>1</span><h3>Build</h3><p>Fill one truck at a time. Start with a <b>hard-to-place customer</b> (the farthest one, or the one whose window closes first), then keep adding the customer most worth adding, at the spot that adds the <b>least extra driving and delay, without making anyone late</b>. Built 12 ways; keep the best.</p><p class="jargon">In the readings: Solomon (1987) I1 insertion, a construction heuristic.</p></div>
 <div><span>2</span><h3>Polish</h3><p>Try every <b>small edit</b>: move a stop, swap two customers, flip a stretch of a route, swap two routes' ends. Keep an edit only if it <b>cuts driving and breaks no rule</b>. Stop when no single edit helps.</p><p class="jargon">In the readings: local search (an improvement heuristic): relocate, exchange, 2-opt, 2-opt*.</p></div>
 <div><span>3</span><h3>Shake up &amp; rebuild</h3><p>Small edits get stuck. So take <b>a handful of customers off their trucks</b> (4 on a small day, up to 30 on a big one), put them back where they fit best, <b>polish again</b>, then judge: keep it if better. 2,000 rounds in each of 4 independent runs.</p><p class="jargon">In the readings: ruin and recreate, i.e., large neighborhood search (Shaw 1998; Ropke &amp; Pisinger 2006), with simulated-annealing acceptance.</p></div>
</div>
<div class="stages">
 <div><b>{f(R_MED['total_travel_time'])}</b><span>rule to beat</span></div><i>→</i>
 <div><b>{f(_MED_BUILT)}</b><span>1 · built</span></div><i>→</i>
 <div><b>{f(X_MED['start_cost'])}</b><span>2 · polished</span></div><i>→</i>
 <div><b>{f(X_MED['total_travel_time'])}</b><span>3 · rebuilt (final)</span></div>
 <p class="small">Total driving (min) on the 45-customer day after each stage. Every step is checked for capacity, every time window, the shift end, and our no-crossing rule, so the plan is legal at every moment.</p>
</div>""", [
    "Here's our method in plain words. It works the way a careful dispatcher with a map and a pencil would, thousands of times faster.",
    "First, build a plan one customer at a time. Second, polish it with small edits. Third, shake it up: take a group of customers off their trucks, put them back, polish again, and keep the result if it's better.",
    f"The gray text names each idea in the readings. On the 45-customer day, building takes us from the rule's {f(R_MED['total_travel_time'], 0)} minutes of driving to {f(_MED_BUILT, 0)}, polishing to {f(X_MED['start_cost'], 0)}, and rebuilding to {f(X_MED['total_travel_time'], 0)}. Let's watch each stage on the 15-customer day.",
], 2)

slide(ZACC, "Stage 1: build the plan one customer at a time", f"""
<div class="two walkgrid">{walk('development_small', 'build')}
<div>
<h3>How the next customer is chosen</h3>
<ul><li><b>Far from the depot</b> → worth adding now; it would cost a long extra trip later.</li>
<li><b>Cheap to slip in</b> between two stops already on the route → little extra driving.</li>
<li><b>Never makes anyone late</b>: the customer's own window and every later stop are checked before the insert.</li></ul>
<p>When nothing more fits on a truck, the next truck starts with the hardest-to-place customer still unserved.</p>
<p class="small">We build 12 versions of this plan: each truck starts with either the farthest customer or the one whose window closes first, and “best spot” weighs extra driving against pushing later stops back in three different ways. We polish all 12 and keep the best; this day's winner is shown.</p>
</div></div>""", [
    f"[SCREEN: press Play on the map] This is the real run on the 15-customer day. Truck one starts with customer {_SMALL['ids'][_SMALL['build'][0]['customer']]}, the one farthest from the depot, because far customers are the hardest to fit in later.",
    "Each step adds the customer that's far from the depot but cheap to slip in, at the spot that adds the least extra driving, without making anyone late. When nothing else fits, the next truck starts.",
    f"After fifteen steps every customer is served by {sum(1 for r in _SMALL['build'][-1]['routes'] if r)} trucks with {f(_SMALL['build'][-1]['cost'])} minutes of driving. It's legal, but each choice was the best-looking one at that moment and was never revisited, so it has wasteful spots.",
], 2, "walk")

slide(ZACC, "Stage 2: polish with small fixes", f"""
<div class="two walkgrid">{walk('development_small', 'polish')}
<div>
<h3>The small fixes we try</h3>
<ul><li>Move one to three stops to another truck, or to a better spot on the same truck.</li>
<li>Swap two customers between trucks.</li>
<li>Flip the order of a stretch of one route (this also uncrosses it).</li>
<li>Swap the ends of two trucks' routes.</li></ul>
<p><b>Each fix touches one or two trucks</b>, so it is cheap: we can try tens of thousands. A fix is kept only if it cuts driving and passes capacity, every window, the shift end, and the no-crossing rule.</p>
<p class="small">It stops when no single fix helps. As the class notes put it, where that loop stops “depends on where the loop starts,” and stopping does not prove the plan is the best one.</p>
</div></div>""", [
    "[SCREEN: press Play] Stage two polishes the built plan. We try every small edit: move a stop, swap two customers, flip a stretch of a route, or swap the ends of two routes. Watch: only the highlighted trucks change each time.",
    f"Each fix is kept only if it cuts driving and breaks no rule. Here {sum(1 for e in _SMALL['polish'] if e['event'] == 'move')} fixes take the plan from {f(_SMALL['polish'][0]['cost'])} to {f(_SMALL['polish'][-1]['cost'])} minutes.",
    "Then it stops: no single edit helps. A better plan may still exist, but reaching it needs several changes at once, and each one alone looks worse. That's what stage three is for.",
], 2, "walk")

slide(ZACC, "Stage 3: shake it up and rebuild", f"""
<div class="two walkgrid">{walk('development_small', 'rebuild')}
<div>
<h3>Why small fixes aren't enough</h3>
<p>Small fixes change one or two stops at a time and keep a change only if it helps right away. They cannot move a whole group of customers at once, even when a better plan needs exactly that.</p>
<ul><li><b>Ruin:</b> take a handful of customers off their trucks (4 on this day, up to 30 on a big one): random ones, the most expensive ones, ones close in place and time, or one whole short route.</li>
<li><b>Recreate:</b> put them back, hardest-to-place first or cheapest first.</li>
<li><b>Polish, then judge.</b> Better → keep. Worse → usually throw away, but early on sometimes keep it on purpose: “a worse move now opens a better schedule later” (Oct 6). That's simulated annealing.</li></ul>
<p class="small">2,000 rounds in each of 4 independent runs, with fixed random choices, so a rerun gives the same plan. The best plan ever seen is returned.</p>
</div></div>""", [
    "[SCREEN: press Play] Small fixes change one or two stops at a time and must help right away, so they can't move a whole group at once. Stage three does. The first round shown empties a whole short route; even after polishing it's worse, so it's thrown away.",
    f"Now round {_ROUND['iteration']}, which takes out four customers close in place and time. Right after the rebuild the plan is {f(_ROUND['recreate_cost'])} minutes, {f(_ROUND['recreate_cost'] - _ROUND['before_cost'])} worse than before. Then the same small fixes polish it, and it drops to {f(_ROUND['cost'])}, a new best.",
    "Early on, a slightly worse result is sometimes kept on purpose, to climb out of a dead end. That's simulated annealing. Two thousand rounds, four independent runs, keep the best.",
], 2, "walk")

slide(ANNABELLE, "Why polish first, and again after every rebuild?", f"""
<div class="flowline"><b>Build</b><i>→</i><b>Polish</b><i>→</i><span class="loop"><b>Ruin</b><i>→</i><b>Recreate</b><i>→</i><b>Polish</b><i>→</i><b>Keep or discard</b><i>↺ 2,000 × 4 chains</i></span><i>→</i><b>Best plan</b></div>
<div class="two">
<div>
<h3>What matters most: polish after every rebuild</h3>
<ul><li><b>A fresh rebuild is rough.</b> Customers go back one at a time, greedily, so it has the same wasteful spots the first build had. Judged rough, a good regrouping looks worse and is thrown away.</li>
<li>Round {_ROUND['iteration']}, 15-customer day: rebuilt {f(_ROUND['recreate_cost'])} min (worse than {f(_ROUND['before_cost'])}) → polished {f(_ROUND['cost'])}, a new best.</li>
<li>Without it, rebuilding never beats {f(_FINAL[('development_small', _FLOWS[2])])} on the small day, and the large day ends {_pct('development_large', 2)}–{_pct('development_large', 3)}% worse than our order.</li></ul>
<h3>Polishing first: cheap, but not what drives the result</h3>
<p>It lets us pick the best of the 12 starts by what each can become, and it costs little. But when we rebuild first, the polish after the very first rebuild cleans the plan anyway, so skipping it tied on three cases and ended {abs(float(_pct('development_large', 1))):.1f}% <i>lower</i> on the large one. With one seed we can't say that's more than luck, so we kept the tested order.</p>
</div>
<div>
<h3>We tested it: same method, same seeds, four orders</h3>
{order_table()}
<p class="small">Bold = lowest on that case. Each cell: 12 starts, 4 runs × 2,000 rebuilds, seed 522; only the order of the stages changes (<code>pixi run order</code>, results/order_experiment.md). Rebuilding first and polishing only at the end is the worst order on the two larger days.</p>
</div></div>""", [
    "Our instructor asked: do we always polish before we rebuild, and why is that better than rebuilding first and polishing at the end? We polish once at the start, then polish every rebuild before judging it.",
    f"We tested it: same method and seeds, four orders. What matters is polishing after every rebuild, because a fresh rebuild is rough and judged rough it's thrown away, like round {_ROUND['iteration']}. Without it, rebuilding never improves the small day, and the large day ends up to {_pct('development_large', 3)} percent worse. Rebuilding first and polishing only at the end is the worst order on the two larger days.",
    f"Polishing first matters much less, because if we rebuild first, the polish after that first rebuild cleans the plan anyway. Skipping it tied on three days and was {abs(float(_pct('development_large', 1))):.1f} percent better on the large one, which one run can't tell from luck, so we kept our order.",
], 3)

slide(ANNABELLE, "Walk-through: the crossing guard (agent-drafted)", snippet(
    "researched.py", "search.set_routes(_current_routes)", 18, highlight=("feasible(r, k)", "_rejected += 1")) + f"""
<div class="note"><b>What was wrong:</b> the agent's ruin step removed customers without re-checking the route. Skipping a stop draws a shortcut, and the shortcut can cross another leg of that route. The supplied instances showed 0 crossings by luck, but on our 60-customer test copies, plans came back with routes crossing themselves. <b>Fix:</b> after recreate and local search, a candidate is kept only if every route passes the full check. <b>How we checked:</b> a new test on 60-customer copies <i>fails on the old code and passes now</i>; on the large case this guard rejected {_REJECTED} of {_ITERS:,} candidates.</div>""", [
    "[SCREEN: researched.py, anneal] My component is the step that judges each rebuild, which the agent drafted.",
    "What was wrong: the agent checked crossings when customers were inserted, but not when they were removed. Skipping a stop draws a shortcut, and the shortcut can cross another leg of the route. The supplied instances showed zero crossings by luck; our 60-customer test copies did not.",
    f"The fix is the highlighted check: after polishing, a candidate survives only if every route passes capacity, windows, shift end, and the crossing test. We wrote a test on those copies, confirmed it fails on the old code and passes now. On the large case the guard threw out {_REJECTED} of {_ITERS:,} candidates.",
], 3, "code")

slide(ANNABELLE, "Independent checker and tests", f"""
<div class="two">
<div>
<h3>The checker trusts nothing a method reports</h3>
<ul><li>Reads <b>only</b> the input files and <code>decision.json</code>.</li>
<li>Recomputes every arrival, service start, return, load, and measure from the visit lists.</li>
<li>Has its own timing and crossing code and imports nothing from either method.</li>
<li>Names each violation: customer missing or served twice, vehicle reused or unknown, capacity, window, shift end. Uses the instructor's 1e-8 tolerance.</li></ul>
<pre class="term">$ pixi run check ~/fresh_day ~/out_ours/decision.json
$ pixi run check ~/fresh_day ~/out_rule/decision.json
$ pixi run test</pre>
</div>
<div>
<h3><code>pixi run test</code>: {_TESTS} tests</h3>
<ol><li><b>Required:</b> the rule reproduces the worked example.</li>
<li><b>Required:</b> the edge case gives “no feasible decision found” (both methods).</li>
<li><b>Required:</b> a deleted column is rejected, naming the file and the column.</li></ol>
<p class="small">Plus: other bad inputs (wrong type, 7.5 in an integer column, zero service time, empty cell, unknown ID); the checker catching four broken decisions; the two crossing tests agreeing on 400 random routes; zero crossings and a win over the rule on two 60-customer copies with renamed IDs; identical reruns; no stale decision.json after a malformed run; the walk-through recorder never changes the search; and every recorded step is a legal plan.</p>
</div></div>""", [
    "[SCREEN: run the rule's check command] The checker reads only the input files and a decision file, imports nothing from either method, and recomputes every time, load, and measure. It confirmed both decisions from the demo.",
    f"[SCREEN: run pixi run test] The test command runs {_TESTS} tests: the three the guide requires, broken decisions the checker must catch, 60-customer copies the size of the held-out case, and two new ones: the step-by-step recorder never changes the search, and every recorded plan is legal.",
], 12)

slide(ZACC, "Deterministic comparison: four instances", comparison_table() + f"""
<img class="wide" src="{img('results/routes_development_large.png')}" alt="Route maps for the large instance, rule versus researched">
<p class="small">Windows 11 laptop, Python 3.12 (Pixi). Rule: no time limit. Researched: default settings; the 300 s safety cap is never reached.</p>""", [
    f"We beat the rule on every instance, and the gap grows with size: 6.5 percent on six customers, 22 percent on 15, {MED_PCT:.0f} percent on 45, and {LRG_PCT:.0f} percent on 120. That's {LRG_SAVE:,.0f} fewer minutes of driving, with {ROWS[('development_large','researched')]['vehicles_used']} trucks instead of {ROWS[('development_large','rule')]['vehicles_used']}. On the map, the rule's routes zig-zag, and {_CROSS_ROUTES} of them cross themselves, dashed in black. Ours are compact loops.",
    f"The price is computation time: milliseconds for the rule, and for ours about {_MED_T:.0f} seconds on 45 customers and {_LRG_T:.0f} on 120. That's well inside the ten-minute limit. These are four synthetic instances, so we don't claim the method is best in general.",
], 3)

slide(ZACC, "Stress test: what if travel times are wrong?", f"""
<div class="two wide-right">
<div>
<h3>Design</h3>
<ul><li><b>Uncertain input:</b> travel time. Scenario s multiplies each leg by C<sub>s</sub> × E<sub>ij</sub>. Both are lognormal with mean 1: a day-wide congestion factor (CV 0.15) and a factor for each leg (CV 0.10).</li>
<li><b>30 scenarios</b>, seed 20261103, saved to <code>results/stress/scenarios/</code> <b>before</b> either plan runs.</li>
<li><b>Fixed plans</b> for development_medium, run by the brief's rule: follow each route in order and wait if early. Every late service start and every late return counts as a violation.</li></ul>
</div>
<div>{snippet("experiments.py", "def generate_scenarios", 21, highlight=("_lognormal(rng", "STRESS_SEED"))}</div></div>""", [
    "The comparison assumed travel times are exact. The stress test asks what happens when they're not. Each of thirty scenarios has a day-wide congestion factor and a separate factor on every leg, random, with normal traffic on average and some bad days. They come from a fixed seed and are saved to files before either plan runs, so both plans face exactly the same days.",
], 3)

slide(ZACC, "Walk-through: fixed-plan execution and its plot (agent-drafted)", snippet(
    "experiments.py", "def execute_plan", 23, highlight=("max(_time", "window_end", "shift_end")) + f"""
<div class="note"><b>What was unclear:</b> mean realized travel came out <i>below</i> plan ({f(SX['travel_mean'])} vs {f(SX['planned_travel'])} min), which looked like a bug. <b>How we checked:</b> the 30 saved congestion factors average 0.974, so it's sampling, not code. We also checked the code against the brief line by line: service starts at the later of arrival and window start even when late, and is counted, not skipped. <b>Also wrong:</b> the agent's per-scenario plot (<code>_plot_stress</code>) left out the secondary measure, so we added a vehicles panel.</div>""", [
    "[SCREEN: experiments.py, execute_plan] My component is the code that drives a fixed plan through one scenario, and its plot, which the agent drafted. It follows each route in order with the scenario's travel times. An early truck waits; a late start or a late return counts as a violation, and the plan never changes.",
    f"What was unclear: the average realized travel came out below the plan, {SX['travel_mean']:,.0f} against {SX['planned_travel']:,.0f} minutes, which looked like a bug. We checked the saved congestion factors: they average 0.974, so it's the luck of thirty draws, not the code. And one thing was wrong: the agent's plot left out vehicles used, the secondary measure, so we added that panel.",
], 3, "code")

slide(ANNABELLE, "Stress-test results", f"""
<div class="two">
<div>{stress_table()}</div>
<div><img class="wide tall" src="{img('results/stress/stress_per_scenario.png')}" alt="Per-scenario travel, vehicles, and violations for both plans"></div>
</div>""", [
    f"Here are the results. Our plan keeps its advantage: about {SR['travel_mean'] - SX['travel_mean']:,.0f} fewer minutes on an average day, and between {min(_GAPS):,.0f} and {max(_GAPS):,.0f} fewer on every one of the thirty days, with {SX['vehicles_mean']:.0f} trucks throughout.",
    f"Violations: {SR['violations_total']} for the rule and {SX['violations_total']} for ours over the thirty days, and ours has {SX['late_returns_total']} late returns against the rule's {SR['late_returns_total']}. Both plans fail on mostly the same congested days, like scenario {_BOTH[-1]}, so it's traffic, not one fragile plan.",
], 3)

slide(ANNABELLE, "When does the answer change? Heavier congestion", sensitivity_table() + f"""
<p class="small">The same 30 saved scenarios, rescaled so average congestion is 10–30% above the planning data (each scenario keeps its own draws; only the level changes).</p>
<div class="callout"><p>As traffic gets worse, our plan never has more total violations, has far fewer late returns, and from +10% on is late for about half as many minutes. But because it packs each route more tightly, <b>more days have at least one late stop</b> ({_S11[1]['scenarios_with_violation']} vs {_S11[0]['scenarios_with_violation']} days at +10%).</p></div>""", [
    "To find a condition that would change our answer, we rescaled the same thirty days to ten, twenty, and thirty percent heavier traffic.",
    f"Our plan never has more total violations than the rule, has far fewer late returns, and from plus ten percent on it's late for about half as many minutes. But because it packs routes tighter, more days have at least one late stop: {_S11[1]['scenarios_with_violation']} against {_S11[0]['scenarios_with_violation']} at plus ten percent.",
], 3)

slide(ANNABELLE, "Recommendation", f"""
<div class="rec">
<div><h3>Recommend</h3><p class="big">Adopt the researched method</p><p>Solomon I1 + local search + ruin and recreate, with the no-self-crossing rule. Evidence: one 45-customer development day (the held-out case has 60).</p></div>
<div><h3>Expected benefit</h3><p class="big">{MED_SAVE:,.0f} fewer driving minutes a day</p><p>{MED_PCT:.0f}% less planned driving ({f(R_MED['total_travel_time'])} → {f(X_MED['total_travel_time'])} min) with {int(R_MED['vehicles_used']) - int(X_MED['vehicles_used'])} fewer vehicles ({R_MED['vehicles_used']} → {X_MED['vehicles_used']}); about {SR['travel_mean'] - SX['travel_mean']:,.0f} fewer minutes on an average uncertain day.</p></div>
<div><h3>Tradeoff accepted</h3><p>About {_MED_T:.0f} s of computing instead of milliseconds. Tighter routes, so slightly more days with at least one late stop ({SX['scenarios_with_violation']} vs {SR['scenarios_with_violation']} of 30; {_S11[1]['scenarios_with_violation']} vs {_S11[0]['scenarios_with_violation']} at +10% congestion).</p></div>
<div><h3>Would change if…</h3><p>the operation judges a day <b>only</b> by whether any window is missed. Then the rule has fewer bad days at every traffic level we tested ({_BAD}), for about {_EXTRA_LO:,.0f}–{_EXTRA_HI:,.0f} more driving minutes a day. At plan, ours trades 1 extra bad day in 30 for about {round(_PER_DAY, -2):,.0f} fewer driving minutes. If zero missed windows is required, neither plan qualifies: plan with buffered travel times.</p></div>
</div>""", [
    f"We recommend adopting the researched method. The expected benefit on the 45-customer day: about {MED_SAVE:,.0f} fewer minutes of driving, {MED_PCT:.0f} percent, with {int(R_MED['vehicles_used']) - int(X_MED['vehicles_used'])} fewer trucks, and about {SR['travel_mean'] - SX['travel_mean']:,.0f} fewer on an average uncertain day, with no more violations.",
    f"The tradeoff: about {_MED_T:.0f} seconds of computing instead of milliseconds, and because routes are tighter, a few more days have at least one late stop.",
    f"It would change if the operation judges a day only by whether any window is missed. Then the rule has fewer bad days at every traffic level we tried, at {_EXTRA_LO:,.0f} to {_EXTRA_HI:,.0f} more driving minutes a day. So the rule wins only if one bad day is worth more than about {round(_PER_DAY, -2):,.0f} driving minutes. If zero missed windows is a must, neither plan works: plan with buffered travel times.",
], 3, "rec")

slide(ZACC, "Limitations, and thank you", f"""
<div class="two">
<div><h3>Limitations</h3><ul>
<li>A heuristic with no proof of optimality. The four chains on the large case end between {min(_CHAINS_L):,.1f} and {max(_CHAINS_L):,.1f} min; on medium our default seed stops at {f(X_MED['total_travel_time'], 3)}; our prototype found a crossing-free plan at 1,070.565.</li>
<li>It plans for exact travel times with no slack, so its tighter routes have more days with at least one late stop as traffic gets heavier: the condition under which our recommendation would change.</li>
<li>It minimizes travel only; fewer vehicles is a side effect, not a target.</li>
<li>The evidence is four synthetic instances from one generator, plus one infeasible edge case.</li>
<li>No-crossing is our rule. If no crossing-free plan fits the fleet, the tool relaxes it and says so in <code>summary.md</code>.</li></ul></div>
<div><h3>Reproduce everything</h3><pre class="term">pixi install
pixi run test
pixi run reproduce
pixi run solve &lt;input_dir&gt; &lt;output_dir&gt;</pre>
<p class="small">The README has method details, seeds, stopping rules, and sources. Built with Claude Code (agentic coding) and checked by OpenAI Codex and independent review agents; every component was reviewed by the team.</p>
<p class="names">Sadie Crawford · Zacc Gleason · Annabelle Kemp</p></div></div>""", [
    f"Finally, our limitations. It finds very good plans quickly but can't prove no better plan exists: on the medium case our prototype found one about half a minute better. And it plans with no slack, so as traffic gets heavier it has more days with a late stop, which is exactly the condition that would change our recommendation.",
    "Everything regenerates with pixi run reproduce, and the README documents each method, its seed, its stopping rule, and its sources. Thank you.",
], 3)


# --- render ----------------------------------------------------------------------------

CSS = """
:root{--ink:#16181d;--muted:#5b5f68;--line:#e3e1dc;--bg:#f6f5f2;--paper:#ffffff;--accent:#9e1b32;--blue:#9e1b32;--orange:#828a8f;--soft:#f3e7e9}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--ink:#eceae5;--muted:#a9a69e;--line:#34363c;--bg:#101114;--paper:#1a1b1f;--accent:#e0566f;--soft:#2a1d21;--blue:#e0566f}}
:root[data-theme="dark"]{--ink:#eceae5;--muted:#a9a69e;--line:#34363c;--bg:#101114;--paper:#1a1b1f;--accent:#e0566f;--soft:#2a1d21;--blue:#e0566f}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);font-family:"Inter","Segoe UI",system-ui,sans-serif}
"""

DECK_CSS = CSS + """
body{overflow:hidden}
.deck{position:fixed;inset:0;display:flex;align-items:center;justify-content:center}
.slide{display:none;position:relative;width:min(100vw,177.78vh);height:min(56.25vw,100vh);background:var(--paper);padding:3.2% 4.2% 4.5%;overflow:hidden;font-size:min(1.55vw,2.76vh);line-height:1.38}
.slide.on{display:flex;flex-direction:column}
.slide>header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid var(--accent);padding-bottom:.35em;margin-bottom:.8em}
.slide>header h2{margin:0;font-size:1.75em;letter-spacing:-.01em}
.slide>header .who{color:var(--muted);font-size:.85em;white-space:nowrap}
.slide footer{position:absolute;left:4.2%;right:4.2%;bottom:1.4%;display:flex;justify-content:space-between;color:var(--muted);font-size:.7em}
h3{margin:.2em 0 .35em;font-size:1.02em;color:var(--accent)}p{margin:.3em 0 .55em}ul,ol{margin:.2em 0 .6em;padding-left:1.25em}li{margin:.18em 0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:4%;flex:1;min-height:0}.two.wide-right{grid-template-columns:.75fr 1.25fr;gap:3%}.two.wide-right pre.code{font-size:.5em}.two.tight{flex:0;margin-top:.6em;font-size:.88em}
.small{font-size:.8em;color:var(--muted)}code{font-family:"Cascadia Code",Consolas,monospace;font-size:.9em;background:var(--soft);padding:0 .25em;border-radius:3px}
table{border-collapse:collapse;width:100%;font-size:.8em;margin:.2em 0 .5em}th,td{padding:.32em .5em;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600;font-size:.92em}
td b{color:var(--blue)}
.callout{background:var(--soft);border-left:4px solid var(--accent);padding:.6em .9em;border-radius:4px;margin-top:.6em}
.note{background:var(--soft);border-left:4px solid var(--accent);padding:.5em .8em;border-radius:4px;font-size:.78em;margin-top:.5em}
.term{background:#0b0c0e;border:1px solid var(--line);color:#e8e6e1;padding:.8em 1em;border-radius:6px;font-family:"Cascadia Code",Consolas,monospace;font-size:.78em;white-space:pre-wrap}
.file{font-family:Consolas,monospace;font-size:.68em;color:var(--muted);margin-bottom:.2em}
pre.code{margin:0 0 .3em;background:#0b0c0e;border:1px solid var(--line);color:#d9d7d2;border-radius:6px;padding:.5em .2em;font-family:"Cascadia Code",Consolas,monospace;font-size:.6em;line-height:1.35;overflow:hidden;flex-shrink:1;min-height:0}
pre.code span{display:block;padding:0 .6em;white-space:pre}pre.code span.hl{background:rgba(224,86,111,.22)}pre.code i{display:inline-block;width:3em;color:#7d7b75;font-style:normal;user-select:none}
img.wide{display:block;max-width:100%;max-height:44%;margin:.2em auto;object-fit:contain;border-radius:4px;background:#fff}img.wide.tall{max-height:88%}
.hero{margin:auto 0}.hero h1{font-size:3em;line-height:1.05;margin:.1em 0 .3em;letter-spacing:-.02em}.hero h1 span{display:block;font-size:.5em;color:var(--muted);font-weight:500;margin-top:.3em}
.eyebrow{color:var(--accent);font-weight:600;letter-spacing:.06em;text-transform:uppercase;font-size:.8em}.names{font-size:1.1em}
.kpis{display:flex;gap:2.5em;margin-top:1.4em}.kpis div{border-top:3px solid var(--accent);padding-top:.4em;max-width:14em}.kpis b{display:block;font-size:2.1em;line-height:1.1}.kpis span{font-size:.8em;color:var(--muted)}
.small-k b{font-size:1.5em}
.flow{display:grid;grid-template-columns:repeat(3,1fr);gap:2.5%}.flow div{border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:6px;padding:.6em .8em;font-size:.86em}
.flow span{display:inline-block;width:1.6em;height:1.6em;border-radius:50%;background:var(--accent);color:#fff;text-align:center;line-height:1.6em;font-weight:700;margin-right:.3em}.flow h3{display:inline}
.rec{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:auto auto;gap:.8em;font-size:.9em}.rec div{border:1px solid var(--line);border-radius:8px;padding:.6em 1em}.rec div:first-child{background:var(--soft);border-color:var(--accent)}
.stages{display:flex;align-items:center;gap:1.2em;flex-wrap:wrap;margin:.9em 0 .2em}.stages div{border-top:3px solid var(--blue);padding-top:.25em}.stages b{display:block;font-size:1.5em}.stages span{font-size:.78em;color:var(--muted)}.stages i{font-style:normal;color:var(--muted);font-size:1.4em}.stages p{flex-basis:100%;margin:0}
.big{font-size:1.6em;font-weight:700;margin:.1em 0 .2em}
.progress{position:fixed;left:0;bottom:0;height:3px;background:var(--accent);transition:width .2s}
.hint{position:fixed;right:12px;top:8px;color:var(--muted);font-size:12px;transition:opacity .4s}.hint.gone{opacity:0}
@media print{body{overflow:visible}.deck{position:static;display:block}.slide{display:flex!important;flex-direction:column;width:100vw;height:56.25vw;page-break-after:always;font-size:1.55vw}.progress,.hint{display:none}}
@page{size:13.333in 7.5in;margin:0}
.lead{font-size:1.05em;margin:0 0 .7em}.jargon{font-size:.78em;color:var(--muted);border-top:1px dashed var(--line);padding-top:.35em;margin-top:.5em}
.two.walkgrid{grid-template-columns:1.1fr .9fr;gap:3%}.two.walkgrid>div:last-child{font-size:.9em}
.walkhost{display:flex;flex-direction:column;min-height:0;font-size:.85em}.slide .walk-map{max-height:none}
table.order td,table.order th{font-size:.92em}table.order th{font-weight:600}
.flowline{display:flex;align-items:center;gap:.5em;flex-wrap:wrap;margin:.3em 0 .8em;font-size:.92em}.flowline b{border:1px solid var(--accent);border-radius:5px;padding:.2em .55em;background:var(--soft)}.flowline i{font-style:normal;color:var(--muted)}.flowline .loop{border:2px dashed var(--accent);border-radius:8px;padding:.3em .5em;display:flex;gap:.5em;align-items:center}
pre.replay{font-size:.6em;line-height:1.3;margin:0}pre.route-json{font-size:.62em;white-space:pre-wrap;word-break:break-word}
"""

VIDEO_CSS = """
body.bare .bar,body.bare .progress{display:none}
body.capon .deck{transform:scale(.8);transform-origin:50% 0}
.caption{position:fixed;left:50%;bottom:2%;max-height:17vh;overflow:hidden;transform:translateX(-50%);width:min(88vw,1100px);background:rgba(11,12,14,.86);color:#f4f2ee;
  border-radius:10px;padding:.7em 1.1em;font-size:min(1.6vw,2.8vh);line-height:1.4;box-shadow:0 6px 24px rgba(0,0,0,.25)}
.caption .who{display:inline-block;background:#9e1b32;color:#fff;border-radius:8px;padding:0 .5em;margin-right:.6em;font-size:.75em;font-weight:700}
.caption.hidden{display:none}
.bar{position:fixed;right:12px;top:8px;display:flex;gap:6px;z-index:5}.bar button{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:5px;padding:2px 9px;cursor:pointer}
.start{position:fixed;inset:0;background:rgba(246,245,242,.97);display:flex;align-items:center;justify-content:center;z-index:9}.start.gone{display:none}
.start>div{max-width:640px;padding:28px;font-size:16px;line-height:1.5}.start h1{margin:0 0 4px;color:#9e1b32}.start fieldset{border:1px solid var(--line);border-radius:8px;margin:14px 0}
.start fieldset label{display:block;margin:4px 0}.start button{font:inherit;font-size:18px;background:#9e1b32;color:#fff;border:0;border-radius:8px;padding:10px 22px;cursor:pointer}
@media (prefers-color-scheme: dark){.start{background:rgba(16,17,20,.97)}}
"""

WALK_INIT = """
// Every .walkhost becomes an animated step-through of the recorded run.
const walks=[...document.querySelectorAll('.walkhost')].map(h=>new Walk(h,WALK[h.dataset.case],h.dataset.mode));
const walkOn=(slide)=>walks.find(w=>slide.contains(w.el));
"""

DECK_JS = """
const s=[...document.querySelectorAll('.slide')];let i=0;
function show(n){i=Math.max(0,Math.min(s.length-1,n));s.forEach((x,k)=>x.classList.toggle('on',k===i));
walks.forEach(w=>w.pause());
document.querySelector('.progress').style.width=(100*(i+1)/s.length)+'%';try{history.replaceState(null,'','#'+(i+1))}catch(e){}}
addEventListener('keydown',e=>{document.querySelector('.hint').classList.add('gone');if(['ArrowRight','PageDown',' ','Enter'].includes(e.key)){e.preventDefault();show(i+1)}
if(['ArrowLeft','PageUp','Backspace'].includes(e.key)){e.preventDefault();show(i-1)}if(e.key==='Home')show(0);if(e.key==='End')show(s.length-1)});
addEventListener('click',e=>{document.querySelector('.hint').classList.add('gone');if(e.target.closest('a,.walk'))return;show(e.clientX>innerWidth/3?i+1:i-1)});
show((parseInt(location.hash.slice(1))||1)-1);
"""

# The video: each slide is shown while its script is spoken (computer voice) or
# displayed as a caption at speaking pace (silent teleprompter mode, for the team
# to narrate while screen-recording).  A walk-through on the slide plays across
# the slide's narration.  [SCREEN: ...] cues are not spoken.
VIDEO_JS = """
const s=[...document.querySelectorAll('.slide')];
const cap=document.querySelector('.caption'),who=document.querySelector('.caption .who'),said=document.querySelector('.caption .said');
let i=0,p=0,playing=false,timer=null,token=0;
const mode=()=>document.querySelector('input[name=mode]:checked').value;
const words=t=>t.split(/\\s+/).filter(Boolean).length;
function showSlide(n){i=Math.max(0,Math.min(s.length-1,n));s.forEach((x,k)=>x.classList.toggle('on',k===i));
  walks.forEach(w=>w.reset());document.querySelector('.progress').style.width=(100*(i+1)/s.length)+'%';
  const term=s[i].querySelector('.replay');if(term)replay(term);}
function replay(el){el.textContent='';const text=el.dataset.text;let k=0;const my=++token;
  (function type(){if(my!==token)return;el.textContent=text.slice(0,k);k+=6;if(k<=text.length+6)setTimeout(type,18)})();}
function startWalk(){const w=walkOn(s[i]);if(!w)return;const total=SCRIPT[i].reduce((a,t)=>a+words(t),0)/(2.33*+document.querySelector("#rate").value)*1000;  // narration at 140 words a minute
  w.play(Math.max(300,total/w.length));}
// turn: every say() and stop() starts a new turn; a callback from an older turn
// (a late speech event, an old timer) is ignored, so pausing never skips or doubles a line.
let turn=0;
function say(){clearTimeout(timer);speechSynthesis.cancel();const my=++turn;if(!playing)return;
  if(p>=SCRIPT[i].length){if(i===s.length-1){stop();return}showSlide(i+1);p=0;
    timer=setTimeout(()=>{if(my===turn&&playing){startWalk();say()}},700);return}
  const text=SCRIPT[i][p];who.textContent=SPEAKER[i];said.textContent=text;const on=document.querySelector('#captions').checked;cap.classList.toggle('hidden',!on);document.body.classList.toggle('capon',on);
  const next=()=>{if(my!==turn||!playing)return;turn++;p++;timer=setTimeout(say,350)};
  const pace=words(text)/(140*+document.querySelector('#rate').value)*60000;
  if(mode()==='voice'&&'speechSynthesis' in window){const u=new SpeechSynthesisUtterance(text);const v=pickVoice();if(v)u.voice=v;
    u.rate=+document.querySelector('#rate').value;u.onend=next;u.onerror=next;speechSynthesis.speak(u);
    timer=setTimeout(next,pace*1.6);}  // some voices never report the end of a long line
  else{timer=setTimeout(next,pace)}}
function pickVoice(){const name=document.querySelector('#voice').value;return speechSynthesis.getVoices().find(v=>v.name===name)}
function fillVoices(){const sel=document.querySelector('#voice');const vs=speechSynthesis.getVoices().filter(v=>v.lang.startsWith('en'));
  if(!vs.length)return;sel.innerHTML=vs.map(v=>`<option>${v.name}</option>`).join('');
  const nice=vs.find(v=>/natural|aria|jenny|guy|samantha/i.test(v.name));if(nice)sel.value=nice.name;}
if('speechSynthesis' in window){fillVoices();speechSynthesis.onvoiceschanged=fillVoices;}
function play(){playing=true;document.querySelector('.start').classList.add('gone');document.querySelector('#pp').textContent='❚❚ Pause';startWalk();say();}
function stop(){playing=false;turn++;clearTimeout(timer);speechSynthesis.cancel();walks.forEach(w=>w.pause());document.querySelector('#pp').textContent='▶ Play';}
function jump(n){stop();showSlide(n);p=0;cap.classList.add('hidden');}
document.querySelector('#go').onclick=()=>{showSlide(i);p=0;play()};
document.querySelector('#pp').onclick=()=>playing?stop():play();
document.querySelector('#prev').onclick=()=>jump(i-1);document.querySelector('#next').onclick=()=>jump(i+1);
addEventListener('keydown',e=>{if(e.key===' '){e.preventDefault();playing?stop():play()}if(e.key==='ArrowRight')jump(i+1);if(e.key==='ArrowLeft')jump(i-1);
  if(e.key==='h')document.body.classList.toggle('bare')});
showSlide((parseInt(location.hash.slice(1))||1)-1);
"""


def _sections():
    _out = []
    for _n, _s in enumerate(SLIDES, 1):
        _header = "" if _s["kind"] == "title" else (
            f'<header><h2>{html.escape(_s["title"])}</h2><span class="who">{_s["speaker"]}</span></header>')
        _out.append(f'<section class="slide">{_header}{_s["body"]}'
                    f'<footer><span>OM 522 · Option 3 · Planning delivery routes</span><span>{_n} / {len(SLIDES)}</span></footer></section>')
    return "".join(_out)


def _walk_scripts():
    """The walk-through component and its data, inlined so each page is one file."""
    _data = json.dumps(WALK, separators=(",", ":"))
    return f"<script>{WALK_JS}</script><script>const WALK={_data};document.head.insertAdjacentHTML('beforeend','<style>'+Walk.CSS+'</style>');{WALK_INIT}</script>"


def build_deck():
    _page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>Planning Delivery Routes</title><style>{DECK_CSS}</style></head><body><main class="deck">{_sections()}</main>'
             f'<div class="progress"></div><div class="hint">← → to move · print to PDF for handouts</div>{_walk_scripts()}<script>{DECK_JS}</script></body></html>')
    (OUT / "slides.html").write_text(_page, encoding="utf-8", newline="\n")


def build_video():
    _spoken = [[re.sub(r"\[SCREEN:[^\]]*\]\s*", "", p) for p in s["script"]] for s in SLIDES]
    _total = sum(s["seconds"] for s in SLIDES)
    _controls = (
        '<div class="start"><div><h1>Planning delivery routes</h1><p>OM 522 · Option 3 · final video · about '
        f'{_total // 60} min</p><fieldset><legend>How should it play?</legend>'
        '<label><input type="radio" name="mode" value="voice" checked> Computer voice reads the script</label>'
        '<label><input type="radio" name="mode" value="silent"> Silent teleprompter: captions at speaking pace, '
        'you narrate while screen-recording</label></fieldset>'
        '<label>Voice <select id="voice"><option>default</option></select></label> '
        '<label>Speed <input id="rate" type="range" min="0.8" max="1.3" step="0.05" value="1"></label> '
        '<label><input id="captions" type="checkbox" checked> Show captions</label>'
        '<p><button id="go">▶ Start the video</button></p>'
        '<p class="small">Space pauses · ← → change slide · H hides the controls for a clean recording. '
        'Record the screen with Win+Alt+R (Xbox Game Bar) or OBS, then upload to YouTube as unlisted.</p></div></div>')
    _page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>Planning Delivery Routes: final video</title><style>{DECK_CSS}{VIDEO_CSS}</style></head><body>'
             f'<main class="deck">{_sections()}</main><div class="caption hidden"><span class="who"></span><span class="said"></span></div>'
             f'<div class="bar"><button id="prev">◀</button><button id="pp">▶ Play</button><button id="next">▶|</button></div>'
             f'<div class="progress"></div>{_controls}{_walk_scripts()}'
             f'<script>const SCRIPT={json.dumps(_spoken)};const SPEAKER={json.dumps([s["speaker"] for s in SLIDES])};{VIDEO_JS}</script></body></html>')
    (OUT / "video.html").write_text(_page, encoding="utf-8", newline="\n")


SCRIPT_CSS = CSS + """
body{overflow:auto}main{max-width:820px;margin:0 auto;padding:40px 16px 80px;line-height:1.6}
h1{font-size:30px;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 24px}
.plan{width:100%;border-collapse:collapse;font-size:14px;margin-bottom:28px}.plan td,.plan th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left}
.block{background:var(--paper);border:1px solid var(--line);border-left:5px solid var(--accent);border-radius:8px;padding:14px 18px;margin:16px 0}
.block h2{font-size:18px;margin:0 0 2px}.meta{font-size:13px;color:var(--muted);margin-bottom:8px}.block p{margin:8px 0}
.cue{color:var(--accent);font-weight:600}.who{display:inline-block;font-size:12px;font-weight:700;color:#fff;background:var(--accent);border-radius:10px;padding:1px 9px;margin-left:6px}
.tips{background:var(--soft);border-radius:8px;padding:12px 16px;font-size:14px}
@media print{.block{break-inside:avoid}}
"""


def _slide_no(title_start):
    return next(n for n, s in enumerate(SLIDES, 1) if s["title"].startswith(title_start))


def build_script():
    _total = sum(s["seconds"] for s in SLIDES)
    _by = {p: sum(s["seconds"] for s in SLIDES if s["speaker"] == p) for p in TEAM}
    _rows = "".join(f"<tr><td>{p}</td><td>{_by[p] // 60}:{_by[p] % 60:02d}</td><td>"
                    f"{', '.join(str(n) for n, s in enumerate(SLIDES, 1) if s['speaker'] == p)}</td></tr>" for p in TEAM)
    _blocks, _clock = [], 0
    for _n, _s in enumerate(SLIDES, 1):
        _paras = "".join(
            "<p>" + html.escape(_p).replace("[SCREEN:", '<span class="cue">[SCREEN:').replace("]", "]</span>", 1) + "</p>"
            if _p.startswith("[SCREEN:") else f"<p>{html.escape(_p)}</p>" for _p in _s["script"])
        _blocks.append(f'<div class="block"><h2>Slide {_n}: {html.escape(_s["title"])}<span class="who">{_s["speaker"]}</span></h2>'
                       f'<div class="meta">{_clock // 60}:{_clock % 60:02d} – {(_clock + _s["seconds"]) // 60}:{(_clock + _s["seconds"]) % 60:02d}'
                       f' · about {_s["seconds"]} s</div>{_paras}</div>')
        _clock += _s["seconds"]
    _page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>Presentation Script</title><style>{SCRIPT_CSS}</style></head><body><main>'
             f'<h1>Final video script</h1><p class="sub">OM 522 Option 3 · {" · ".join(TEAM)} · planned length {_total // 60}:{_total % 60:02d} (limit 15:00)</p>'
             f'<table class="plan"><thead><tr><th>Speaker</th><th>Time</th><th>Slides</th></tr></thead><tbody>{_rows}</tbody></table>'
             f'<div class="tips"><b>Two ways to make the video.</b> '
             f'(1) <b>Recommended for grading:</b> each member narrates their own slides, because the guide asks for every member\'s walk-through. Open <code>presentation/video.html</code>, choose <i>Silent teleprompter</i>, press H to hide the controls, and screen-record (Win+Alt+R or OBS) while reading the captions; or open <code>presentation/slides.html</code> and advance by hand. '
             f'(2) <b>Fully automatic:</b> <code>video.html</code> in <i>Computer voice</i> mode plays every slide, the real terminal run, and the step-by-step animations by itself; record the screen with system audio. Use it to rehearse, or as a backup. '
             f'<br><b>Live terminal (option 1):</b> run <code>pixi install</code> and <code>pixi run test</code> first; record the terminal parts in Git Bash (PowerShell 5.1 does not expand <code>~</code>). The demo (slide {_slide_no("Live demo")}) runs the researched method on development_medium, which takes about 30–40 s; start it, keep talking, and trim the wait. '
             f'On the walk-through slides ({_slide_no("Stage 1")}–{_slide_no("Stage 3")}), press Play on the map, or ▶| to step. '
             f'Lines marked <span class="cue">[SCREEN: …]</span> are on-screen actions, not spoken. Each member walks through a different agent-drafted component than in the prototype (prototype: loader, researched method, checker; final: Sadie the rule to beat on slide {_slide_no("Walk-through: the rule")}, Annabelle the crossing guard on slide {_slide_no("Walk-through: the crossing")}, Zacc the fixed-plan execution on slide {_slide_no("Walk-through: fixed-plan")}). Rehearse once with a timer.</div>'
             f'{"".join(_blocks)}</main></body></html>')
    (OUT / "script.html").write_text(_page, encoding="utf-8", newline="\n")
    return _total


if __name__ == "__main__":
    build_deck()
    build_video()
    _total = build_script()
    print(f"wrote presentation/slides.html ({len(SLIDES)} slides), video.html, and script.html ({_total // 60}:{_total % 60:02d})")
