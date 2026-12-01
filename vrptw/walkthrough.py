"""The researched method, step by step, on a small case (python -m vrptw walkthrough).

The instructor asked us to show how the method works, not only what it scores.
This module reruns the method's own functions on the hand-checkable and small
cases with the recorder switched on (RouteSearch.story), so every picture is
what the tool really does, not a mock-up:

  1. Build: the I1 start that the full method keeps, one customer at a time.
  2. Polish: local search on that start, one small move at a time.
  3. Rebuild: the first iterations of ruin-and-recreate chain 0, the same chain
     (same seed) that the graded command runs.

It writes results/walkthrough/<case>.json (read by the website and the video)
and three storyboard figures per case in docs/img/.
"""

import json
import math
import random

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from . import researched  # noqa: E402
from .core import Instance  # noqa: E402
from .experiments import INK, MUTED, RESULTS, ROOT  # noqa: E402
from .loader import load_instance  # noqa: E402

CASES = ["hand_checkable", "development_small"]
SHOWN_ITERATIONS = 60  # rebuild iterations stored in full; the rest of the chain is summarized
OUT = RESULTS / "walkthrough"
IMG = ROOT / "docs" / "img"
TRUCK_COLORS = ["#9e1b32", "#2f6f8f", "#c07a12", "#3d7a3d", "#6b4c9a", "#8a5a44", "#4a4a4a"]


def best_start(inst):
    """Stages 1 and 2 exactly as researched.solve runs them: the I1 setting
    whose start is cheapest after local search (the first one wins ties)."""
    search = researched.RouteSearch(inst)
    _best, _best_cost = None, math.inf
    for _setting in researched.I1_GRID:
        _routes = researched.solomon_i1(inst, *_setting)
        if _routes is None:
            continue
        search.set_routes(_routes)
        search.local_search()
        if search.total() < _best_cost - researched.EPS:
            _best, _best_cost = _setting, search.total()
    return _best


def record(name):
    """Rerun the three stages on one case with the recorder on; return the story."""
    inst = Instance(load_instance(ROOT / name))
    _setting = best_start(inst)

    _build = []  # stage 1: every seed and insertion
    _routes = researched.solomon_i1(inst, *_setting, story=_build)

    search = researched.RouteSearch(inst)  # stage 2: every accepted small move
    search.set_routes(_routes)
    search.story = _polish = [dict(event="start", routes=[r[:] for r in search.routes], cost=search.total())]
    search.local_search()
    _start_routes, _start_cost = [r[:] for r in search.routes], search.total()

    search.story = _rebuild = []  # stage 3: chain 0, the graded seed
    _trace = []
    _chain_best, _, _ = researched.anneal(search, _start_routes, _start_cost, researched.DEFAULT_ITERATIONS,
                                         random.Random(100 * researched.DEFAULT_SEED), math.inf, trace=_trace)

    return {
        "case": name,
        "ids": inst.ids,
        "xy": inst.xy,
        "demand": inst.demand,
        "early": inst.early,
        "late": inst.late,
        "capacity": inst.capacity[0],
        "setting": {"alpha1": _setting[0], "lambda": _setting[1], "seed_rule": _setting[2]},
        "build": _build,
        "polish": _polish,
        "rebuild": _iterations(_rebuild, _start_routes, _start_cost)[:SHOWN_ITERATIONS],
        "chain": [{"iteration": i, "current": c, "best": b} for i, c, b in _trace],
        "chain_best": _chain_best,  # the best plan of the whole chain (drawn on the last frame)
    }


def _iterations(events, start_routes, start_cost):
    """Group the rebuild events into one record per iteration: the plan it
    started from, after ruin, after recreate, after polishing, and the verdict."""
    _out, _now, _plan_before, _cost_before = [], {}, start_routes, start_cost
    for _e in events:
        if _e["event"] == "ruin":
            _now = {"removed": _e["removed"], "how": _e["how"], "before": _plan_before, "before_cost": _cost_before,
                    "after_ruin": _e["routes"], "polish_moves": []}
        elif _e["event"] == "recreate":
            _now.update(rule=_e["rule"], after_recreate=_e["routes"], recreate_cost=_e["cost"])
        elif _e["event"] == "move":
            _now["polish_moves"].append(_e["move"])
        elif _e["event"] == "decision":
            _now.update(iteration=_e["iteration"], verdict=_e["verdict"], after_polish=_e["routes"],
                        cost=_e["cost"], best=_e.get("best"))
            _out.append(_now)
            if "kept" in _e["verdict"]:  # the next iteration starts from this plan
                _plan_before, _cost_before = _e["routes"], _e["cost"]
    return _out


# --- storyboard figures -----------------------------------------------------------

def draw(ax, story, routes, title, new=(), removed=(), note=""):
    """One map: depot square, customers dots, each truck's loop in its own color."""
    _xy = story["xy"]
    for _k, _r in enumerate(routes):
        if not _r:
            continue
        _pts = [_xy[0]] + [_xy[c] for c in _r] + [_xy[0]]
        ax.plot([p[0] for p in _pts], [p[1] for p in _pts], "-", color=TRUCK_COLORS[_k % len(TRUCK_COLORS)],
                linewidth=1.8, alpha=0.9, zorder=1)
    _routed = {c for _r in routes for c in _r}
    for _c in range(1, len(_xy)):
        _x, _y = _xy[_c]
        if _c in removed:
            ax.scatter(_x, _y, s=70, facecolor="white", edgecolor=INK, linewidth=1.4, linestyles="--", zorder=3)
        elif _c in new:
            ax.scatter(_x, _y, s=110, color="#f2c14e", edgecolor=INK, linewidth=1.4, zorder=3)
        else:
            ax.scatter(_x, _y, s=40, color=INK if _c in _routed else "#bdbdbd", zorder=2)
        ax.annotate(story["ids"][_c][-2:], (_x, _y), xytext=(3, 3), textcoords="offset points", fontsize=7,
                    color=MUTED)
    ax.scatter(*_xy[0], s=120, marker="s", color=INK, zorder=4)
    ax.set_title(title, fontsize=9.5, color=INK, loc="left")
    if note:
        ax.text(0.01, -0.02, note, transform=ax.transAxes, fontsize=8, color=MUTED, va="top")
    ax.set_xticks([])
    ax.set_yticks([])
    for _s in ax.spines.values():
        _s.set_color("#d9d7d2")
    ax.set_aspect("equal", adjustable="datalim")


def _figure(story, panels, path):
    _fig, _axes = plt.subplots(1, len(panels), figsize=(3.3 * len(panels), 3.7), squeeze=False)
    for _ax, _p in zip(_axes[0], panels):
        draw(_ax, story, **_p)
    _fig.tight_layout()
    _fig.savefig(path, dpi=150, facecolor="white")
    plt.close(_fig)


def rebuild_round(story):
    """The rebuild round the storyboard shows: the first one that found a new best plan."""
    return next((r for r in story["rebuild"] if r["verdict"] == "new best plan: kept"), story["rebuild"][0])


def steps(story, stage):
    """Every step of one stage as a map panel (title, routes, highlights, note).
    Used by the storyboards below and by the marimo demo's step slider."""
    _ids = story["ids"]
    if stage == "build":
        return [dict(routes=e["routes"], new=(e["customer"],), note=f"driving so far {e['cost']:.1f} min",
                     title=f"Step {i + 1}: " + (f"truck {e['vehicle'] + 1} starts with {_ids[e['customer']]}"
                                                 if e["event"] == "seed" else f"add {_ids[e['customer']]}"))
                for i, e in enumerate(story["build"])]
    if stage == "polish":
        return [dict(routes=e["routes"], note=f"driving {e['cost']:.1f} min",
                     title="Built plan" if e["event"] == "start" else f"Small fix {i}: {e['move']}")
                for i, e in enumerate(story["polish"])]
    _r = rebuild_round(story)
    return [dict(routes=_r["before"], title=f"Round {_r['iteration']}: the current plan",
                 note=f"driving {_r['before_cost']:.1f} min"),
            dict(routes=_r["after_ruin"], removed=set(_r["removed"]),
                 title=f"Ruin: remove {len(_r['removed'])} ({_r['how']})", note="dashed = taken out"),
            dict(routes=_r["after_recreate"], new=set(_r["removed"]),
                 title=f"Recreate ({_r['rule']})", note=f"driving {_r['recreate_cost']:.1f} min"),
            dict(routes=_r["after_polish"], title="Polish, then judge",
                 note=f"driving {_r['cost']:.1f} min: {_r['verdict']}")]


def figures(story):
    """Three storyboards: build, polish, rebuild (docs/img/walk_<stage>_<case>.png)."""
    _name = story["case"]
    _build = steps(story, "build")
    _picks = sorted({0, len(_build) // 3, 2 * len(_build) // 3, len(_build) - 1})
    _figure(story, [_build[i] for i in _picks], IMG / f"walk_build_{_name}.png")

    _polish = steps(story, "polish")
    _first = {}  # the first fix of each kind, so two different kinds of fix are shown
    for _i, _e in enumerate(story["polish"][1:-1], 1):
        _first.setdefault(_e["move"], _i)
    _picks = [0] + sorted(_first.values())[:2] + [len(_polish) - 1]
    _panels = [_polish[i] for i in dict.fromkeys(_picks)]
    _panels[-1] = dict(_panels[-1], title="Polished plan")
    _figure(story, _panels, IMG / f"walk_polish_{_name}.png")

    _figure(story, steps(story, "rebuild"), IMG / f"walk_rebuild_{_name}.png")


def walkthrough():
    OUT.mkdir(parents=True, exist_ok=True)
    for _name in CASES:
        print(f"walk-through: {_name} ...", flush=True)
        story = record(_name)
        with open(OUT / f"{_name}.json", "w", encoding="utf-8", newline="\n") as _f:
            json.dump(story, _f, separators=(",", ":"))
        figures(story)
    print("wrote results/walkthrough/*.json and docs/img/walk_*.png")
