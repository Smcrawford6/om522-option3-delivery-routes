/* The researched method, step by step.
 *
 * Draws the steps recorded by `pixi run walkthrough` (results/walkthrough/*.json)
 * as an animated map with a plain-English caption for every step.  Used by the
 * website (docs/index.html), the slide deck, and the video (presentation/build.py
 * inlines this file).  No libraries; the data object is window.WALK[case].
 *
 *   const w = new Walk(element, window.WALK.development_small, "build");
 *   w.play();  // also: w.next(), w.back(), w.reset(), w.onstep = fn
 *
 * Modes: "build" (stage 1), "polish" (stage 2), "rebuild" (stage 3), "all".
 */
(function () {
  const TRUCK = ["#9e1b32", "#2f6f8f", "#c07a12", "#3d7a3d", "#6b4c9a", "#8a5a44", "#4a4a4a"];
  const NEW = "#f2c14e";
  const PLAIN = {
    "move stops to another truck (relocate)": "Move one to three stops onto another truck",
    "swap customers between trucks (exchange)": "Swap two customers between two trucks",
    "swap route ends (2-opt*)": "Swap the ends of two trucks' routes",
    "flip a stretch of a route (2-opt)": "Flip the order of a stretch of one route",
    "move stops within a route (or-opt)": "Move one to three stops to a better spot on the same route",
  };
  const HOW = {
    random: "picked at random",
    worst: "the stops that cost the most extra driving",
    related: "stops close together in place and time",
    route: "one whole short route",
  };
  const fmt = (x) => x.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const short = (d, c) => d.ids[c];

  /* Turn the recorded story into a flat list of frames: {stage, routes, cost, text, ...}. */
  function frames(d, mode) {
    const out = [];
    const name = (c) => short(d, c);
    if (mode === "build" || mode === "all") {
      d.build.forEach((e, i) => {
        const truck = e.vehicle + 1;
        const why = d.setting.seed_rule === "farthest"
          ? "the unserved customer farthest from the depot, the hardest one to fit in later"
          : "the unserved customer whose window closes first";
        // The I1 setting decides what "the best spot" means (alpha1 weighs extra driving
        // against how much the insertion delays the stops after it).
        const spot = d.setting.alpha1 === 1 ? "the spot that adds the least driving"
          : d.setting.alpha1 === 0 ? "the spot that delays the later stops the least"
          : "the spot with the best balance of extra driving and delay to later stops";
        out.push({
          stage: "1 · Build", routes: e.routes, cost: e.cost, fresh: [e.customer],
          text: e.event === "seed"
            ? `Truck ${truck} starts with ${name(e.customer)}: ${why}.`
            : `Add ${name(e.customer)} to truck ${truck}, at ${spot}, without making any customer late. ` +
              `Customers far from the depot go first, because they are the hardest to fit in later.`,
          small: `Step ${i + 1} of ${d.build.length}. Plan so far: ${fmt(e.cost)} min of driving.`,
        });
      });
    }
    if (mode === "polish" || mode === "all") {
      const p = d.polish;
      p.forEach((e, i) => {
        if (e.event === "start") {
          out.push({ stage: "2 · Polish", routes: e.routes, cost: e.cost, text:
            "The built plan. Every truck is legal, but each choice was the best-looking one at that moment and was never revisited, so it has wasteful spots.",
            small: `${fmt(e.cost)} min of driving. Next: try small edits, keep any that shortens driving and breaks no rule.` });
          return;
        }
        out.push({
          stage: "2 · Polish", routes: e.routes, cost: e.cost, changed: changed(p[i - 1].routes, e.routes),
          text: `Small fix ${i} of ${p.length - 1}: ${PLAIN[e.move] || e.move}. Saves ${fmt(p[i - 1].cost - e.cost)} min.`,
          small: (changed(p[i - 1].routes, e.routes).length > 1 ? "Only the two highlighted trucks change. " : "Only the highlighted truck changes. ") +
                 `Each fix is checked for capacity, every time window, the shift end, and our no-crossing rule before it is kept.`,
        });
      });
      out.push({ stage: "2 · Polish", routes: p[p.length - 1].routes, cost: p[p.length - 1].cost, text:
        "No single small edit helps any more. This is where small fixes get stuck.",
        small: "A better plan can still exist, but reaching it needs several changes at once, and each one alone looks worse." });
    }
    if (mode === "rebuild" || mode === "all") {
      for (const it of pickRounds(d)) {
        const n = it.removed.length;
        out.push({ stage: "3 · Rebuild", routes: it.before, cost: it.before_cost,
          text: `Round ${it.iteration}: start from the current plan.`,
          small: `${fmt(it.before_cost)} min. A rebuild changes many stops at once, which small fixes cannot do.` });
        out.push({ stage: "3 · Rebuild", routes: it.after_ruin, cost: null, removed: it.removed,
          text: `Ruin: take ${n} customers off their trucks (${HOW[it.how]}).`,
          small: it.removed.map(name).join(", ") + " are now unassigned (dashed)." });
        out.push({ stage: "3 · Rebuild", routes: it.after_recreate, cost: it.recreate_cost, fresh: it.removed,
          text: `Recreate: put them back one at a time, ${it.rule === "regret"
            ? "hardest-to-place first (the customer that loses most if its best spot is taken)"
            : "cheapest first"}.`,
          small: `${fmt(it.recreate_cost)} min, ${it.recreate_cost > it.before_cost + 1e-6 ? fmt(it.recreate_cost - it.before_cost) + " min worse than before. A freshly rebuilt plan is rough." : "no worse than before."}` });
        out.push({ stage: "3 · Rebuild", routes: it.after_polish, cost: it.cost,
          text: `Polish the rebuilt plan with the same small fixes (${it.polish_moves.length} applied), then judge it: ${it.verdict}.`,
          small: verdictNote(it) });
      }
      const last = d.chain[d.chain.length - 1];
      out.push({ stage: "3 · Rebuild", routes: d.chain_best, cost: last.best, chart: true,
        text: `Repeat for ${d.chain.length.toLocaleString()} rounds; keep the best plan seen. Our tool makes 4 such independent runs and keeps the best one.`,
        small: `This run ends at ${fmt(last.best)} min.` });
    }
    return out;
  }

  function verdictNote(it) {
    if (it.verdict.startsWith("new best")) {
      return `${fmt(it.recreate_cost)} → ${fmt(it.cost)} min after polishing: better than the plan we started the round with. ` +
             "Judged before polishing, it was far worse and would almost certainly have been thrown away.";
    }
    if (it.verdict.startsWith("worse: thrown")) return `${fmt(it.cost)} min is worse than ${fmt(it.before_cost)}, so the old plan stays.`;
    if (it.verdict.startsWith("worse, kept")) return "Early on, a slightly worse plan is sometimes kept on purpose, so the search can escape a dead end (simulated annealing).";
    return "";
  }

  /* The rounds worth showing: the first one thrown away and the first new best. */
  function pickRounds(d) {
    const firstWorse = d.rebuild.find((r) => r.verdict.startsWith("worse") && r.cost - r.before_cost > 1);
    const firstBest = d.rebuild.find((r) => r.verdict.startsWith("new best"));
    return [firstWorse, firstBest].filter(Boolean).sort((a, b) => a.iteration - b.iteration);
  }

  function changed(a, b) {
    const out = [];
    for (let k = 0; k < Math.max(a.length, b.length); k++) {
      if (JSON.stringify(a[k] || []) !== JSON.stringify(b[k] || [])) out.push(k);
    }
    return out;
  }

  class Walk {
    constructor(el, data, mode = "all") {
      this.el = el; this.d = data; this.f = frames(data, mode); this.i = 0; this.timer = null; this.speed = 1;
      this.onstep = null;
      el.classList.add("walk");
      el.innerHTML =
        `<div class="walk-top"><span class="walk-stage"></span><span class="walk-cost"></span></div>
         <svg class="walk-map" viewBox="0 0 100 100" role="img" aria-label="Map of the routes"></svg>
         <p class="walk-text"></p><p class="walk-small"></p>
         <div class="walk-bar"><button data-a="back" aria-label="Previous step">◀</button>
         <button data-a="play" aria-label="Play or pause">▶ Play</button>
         <button data-a="next" aria-label="Next step">▶|</button>
         <input type="range" min="0" value="0" aria-label="Step"><span class="walk-count"></span></div>`;
      this.svg = el.querySelector("svg");
      this.slider = el.querySelector("input");
      this.slider.max = this.f.length - 1;
      el.querySelector('[data-a="back"]').onclick = () => { this.pause(); this.show(this.i - 1); };
      el.querySelector('[data-a="next"]').onclick = () => { this.pause(); this.show(this.i + 1); };
      el.querySelector('[data-a="play"]').onclick = () => (this.timer ? this.pause() : this.play());
      this.slider.oninput = () => { this.pause(); this.show(+this.slider.value); };
      this.box();
      this.show(0);
    }

    box() {  // fit every customer and the depot into the square map with a margin
      const xs = this.d.xy.map((p) => p[0]), ys = this.d.xy.map((p) => p[1]);
      const x0 = Math.min(...xs), y0 = Math.min(...ys);
      const span = Math.max(Math.max(...xs) - x0, Math.max(...ys) - y0) || 1;
      this.pt = (c) => [8 + 84 * (this.d.xy[c][0] - x0) / span, 92 - 84 * (this.d.xy[c][1] - y0) / span];
    }

    show(n) {
      this.i = Math.max(0, Math.min(this.f.length - 1, n));
      const fr = this.f[this.i], d = this.d;
      const routed = new Set(fr.routes.flat());
      const fresh = new Set(fr.fresh || []), removed = new Set(fr.removed || []);
      const focus = fr.changed ? new Set(fr.changed) : null;
      let s = "";
      fr.routes.forEach((r, k) => {
        if (!r.length) return;
        const pts = [0, ...r, 0].map((c) => this.pt(c).map((v) => v.toFixed(2)).join(",")).join(" ");
        const dim = focus && !focus.has(k);
        s += `<polyline points="${pts}" fill="none" stroke="${TRUCK[k % TRUCK.length]}" stroke-width="${focus && !dim ? 1.3 : 0.8}"
               stroke-linejoin="round" opacity="${dim ? 0.25 : 0.9}"/>`;
      });
      for (let c = 1; c < d.xy.length; c++) {
        const [x, y] = this.pt(c);
        if (removed.has(c)) {
          s += `<circle cx="${x}" cy="${y}" r="1.7" fill="var(--paper,#fff)" stroke="currentColor" stroke-width=".45" stroke-dasharray="1 .7"/>`;
        } else if (fresh.has(c)) {
          s += `<circle cx="${x}" cy="${y}" r="2.1" fill="${NEW}" stroke="currentColor" stroke-width=".4"/>`;
        } else {
          s += `<circle cx="${x}" cy="${y}" r="1.25" fill="${routed.has(c) ? "currentColor" : "#b5b5b5"}"/>`;
        }
        s += `<text x="${x + 1.8}" y="${y - 1.4}" style="font-size:2.6px" fill="currentColor" opacity=".65">${d.ids[c].slice(-2)}</text>`;
      }
      const [dx, dy] = this.pt(0);
      s += `<rect x="${dx - 2}" y="${dy - 2}" width="4" height="4" fill="currentColor"/>`;
      if (fr.chart) s += this.chart();
      this.svg.innerHTML = s;
      this.el.querySelector(".walk-stage").textContent = fr.stage;
      this.el.querySelector(".walk-cost").textContent = fr.cost == null ? "" : `driving ${fmt(fr.cost)} min · ${fr.routes.filter((r) => r.length).length} trucks`;
      this.el.querySelector(".walk-text").textContent = fr.text;
      this.el.querySelector(".walk-small").textContent = fr.small || "";
      this.el.querySelector(".walk-count").textContent = `${this.i + 1} / ${this.f.length}`;
      this.slider.value = this.i;
      if (this.onstep) this.onstep(this.i, fr);
    }

    chart() {  // best plan so far over the chain's rounds, in the map's lower-right corner
      const c = this.d.chain, lo = Math.min(...c.map((r) => r.best)), hi = Math.max(...c.map((r) => r.current));
      const X = (i) => 52 + 44 * i / (c.length - 1), Y = (v) => 97 - 22 * (v - lo) / ((hi - lo) || 1);
      const line = (key) => c.filter((_, i) => i % 5 === 0 || i === c.length - 1)
        .map((r, i, a) => `${X(c.indexOf(r)).toFixed(2)},${Y(r[key]).toFixed(2)}`).join(" ");
      return `<rect x="50" y="72" width="48" height="27" rx="1.5" fill="var(--paper,#fff)" stroke="currentColor" stroke-opacity=".2" stroke-width=".3"/>
        <polyline points="${line("current")}" fill="none" stroke="#999" stroke-width=".35"/>
        <polyline points="${line("best")}" fill="none" stroke="${TRUCK[0]}" stroke-width=".8"/>
        <text x="52" y="75.5" style="font-size:2.4px" fill="currentColor">best so far (red), current (gray), ${c.length} rounds</text>`;
    }

    next() { if (this.i < this.f.length - 1) { this.show(this.i + 1); return true; } return false; }
    back() { this.show(this.i - 1); }
    reset() { this.pause(); this.show(0); }
    play(ms = 1600) {
      this.pause();
      this.el.querySelector('[data-a="play"]').textContent = "❚❚ Pause";
      this.timer = setInterval(() => { if (!this.next()) this.pause(); }, ms / this.speed);
    }
    pause() {
      clearInterval(this.timer); this.timer = null;
      const b = this.el.querySelector('[data-a="play"]'); if (b) b.textContent = "▶ Play";
    }
    get length() { return this.f.length; }
  }

  Walk.CSS = `
.walk{display:flex;flex-direction:column;gap:.3em;color:var(--ink,#16181d)}
.walk-top{display:flex;justify-content:space-between;align-items:baseline;font-size:.85em}
.walk-stage{font-weight:700;color:var(--accent,#9e1b32);letter-spacing:.03em;text-transform:uppercase}
.walk-cost{font-variant-numeric:tabular-nums;color:var(--muted,#5b5f68)}
.walk-map{width:100%;flex:1;min-height:0;max-height:62vh;background:var(--paper,#fff);border:1px solid var(--line,#e3e1dc);border-radius:6px}
.walk-text{margin:.2em 0 0;font-weight:600;min-height:2.6em}.walk-small{margin:0;font-size:.82em;color:var(--muted,#5b5f68);min-height:2.4em}
.walk-bar{display:flex;gap:.4em;align-items:center;font-size:.8em}
.walk-bar button{font:inherit;border:1px solid var(--line,#e3e1dc);background:var(--paper,#fff);color:inherit;border-radius:4px;padding:.15em .6em;cursor:pointer}
.walk-bar input{flex:1;accent-color:var(--accent,#9e1b32)}.walk-count{color:var(--muted,#5b5f68);font-variant-numeric:tabular-nums}`;

  window.Walk = Walk;
})();
