"""C2 Q2 (placebo), Q3 (injection), Q4 (MDE) per methods/METHODS_C2.md.

Usage: python scripts/q234_c2.py MIN_DEVS DRAWS --work WORK_DIR [--out RESULTS_DIR]
  MIN_DEVS: transitions needed to have at least this many treated developers
            (METHODS: Q1 transitions = 30, none exist; the exploratory run = 10)
  DRAWS:    placebo draws per (transition, metric, placebo type); the published run uses 60
Output: RESULTS_DIR/q234_c2_min{MIN_DEVS}.json. Per-version estimates (real or placebo) are never
written; only pooled summaries over trials, with the number of distinct developers per cell.
Takes about 10 minutes for 10 60.
"""

from __future__ import annotations

import argparse
import json
import math
import time

import c2lib as L
import numpy as np
from common import add_paths, guard_cell, meta, out_dir, work_dir, write_json

LN12 = math.log(1.2)


def wilson(k: int, n: int) -> list | None:
    """Wilson interval."""
    if not n:
        return None
    z = 1.959964
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [(c - r) / d, (c + r) / d]


def inj_fn(metric: str):
    """The planted 20% effect on one metric's scale."""
    return (lambda x: x + LN12) if metric in L.LOG_METRICS else (lambda x: x * 1.2)


def truth(metric: str, ybar: float | None) -> float | None:
    """True planted effect on the beta scale."""
    if metric in L.LOG_METRICS:
        return LN12
    return 0.2 * ybar if ybar else None


def summary(ts: list[dict]) -> dict:
    """False-positive rate, detection and coverage for a set of trials (guarded cell)."""
    p = [t["placebo"] for t in ts if t.get("placebo")]
    fp = sum(1 for b, lo, hi in p if lo > 0 or hi < 0)
    q = [t for t in ts if t.get("inject") and t.get("truth") is not None]
    det = sum(1 for t in q if t["inject"][1] > 0)
    cov = sum(1 for t in q if t["inject"][1] <= t["truth"] <= t["inject"][2])
    q2 = [t for t in q if t.get("truth_post_mean") is not None]
    cov2 = sum(1 for t in q2 if t["inject"][1] <= t["truth_post_mean"] <= t["inject"][2])
    cell = {
        "trials": len(ts),
        "placebo_estimable": len(p),
        "fpr": fp / len(p) if p else None,
        "fpr_ci": wilson(fp, len(p)),
        "inject_estimable": len(q),
        "detection": det / len(q) if q else None,
        "detection_ci": wilson(det, len(q)),
        "coverage": cov / len(q) if q else None,
        "coverage_ci": wilson(cov, len(q)),
        "coverage_truth_post_mean": cov2 / len(q2) if q2 else None,
    }
    devs = {d for t in ts for d in t["devs"]}
    return guard_cell(cell, len(devs))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("min_devs", type=int)
    ap.add_argument("draws", type=int)
    add_paths(ap)
    args = ap.parse_args()
    min_devs, draws = args.min_devs, args.draws
    work, out = work_dir(args.work), out_dir(args.out)
    tag = f"min{min_devs}"
    rng = np.random.default_rng(42)
    data = L.load(work)
    ev = L.transition_events(data)
    trans = {}
    for v, e in ev.items():
        t = L.treated_for(data, v, e)
        if len(t) >= min_devs:
            trans[v] = t
    mde: dict = {}  # in memory only: per-(version, metric) standard errors
    trials: list[dict] = []
    nfit = 0
    t_start = time.time()
    for v, treated in sorted(trans.items()):
        controls = L.controls_for(data, v, treated)
        # ---- Q4 MDE
        for m in L.METRICS:
            f = L.estimate(treated, controls, m, rng)
            nfit += 1
            if f is None:
                mde[(v, m)] = None
                continue
            mde[(v, m)] = {"mde_rel": L.relative(m, L.Z80 * f.se, f.ybar0)}
        # ---- placebo / injection
        t0s = [t.t0 for t in treated]
        cdevs = list(controls)  # insertion order (not hashed-id order)
        for m in L.METRICS:
            for _ in range(draws):
                for ptype in ("P-date", "P-label"):
                    pt, pc = [], controls
                    if ptype == "P-date":
                        for t in treated:
                            if len(t.pre) < 2:
                                continue
                            k = int(rng.integers(1, len(t.pre)))
                            pt.append(L.Treated(t.dev, t.pre[k].start, t.pre[:k], t.pre[k:]))
                    else:
                        order = rng.permutation(len(cdevs))
                        chosen = []
                        for j in order:
                            if len(chosen) >= len(treated):
                                break
                            ss = controls[cdevs[j]]
                            t0 = t0s[int(rng.integers(0, len(t0s)))]
                            pre = [s for s in ss if t0 - L.WIN <= s.start < t0]
                            post = [s for s in ss if t0 <= s.start < t0 + L.WIN]
                            if pre and post:
                                chosen.append(cdevs[j])
                                pt.append(L.Treated(cdevs[j], t0, pre, post))
                        pc = {d: s for d, s in controls.items() if d not in set(chosen)}
                    rec = {"metric": m, "type": ptype, "devs": [t.dev for t in pt]}
                    if len(pt) < 2:
                        rec["placebo"] = rec["inject"] = None
                        trials.append(rec)
                        continue
                    f = L.estimate(pt, pc, m, rng)
                    g = L.estimate(pt, pc, m, rng, post_fn=inj_fn(m))
                    nfit += 2
                    rec["placebo"] = None if f is None else [f.beta, f.lo, f.hi]
                    if g is None:
                        rec["inject"] = None
                    else:
                        post_vals = [s.m[m] for t in pt for s in t.post if s.m[m] is not None]
                        ybar1 = float(np.mean(post_vals)) if post_vals else None
                        rec["inject"] = [g.beta, g.lo, g.hi]
                        rec["truth"] = truth(m, g.ybar0)
                        rec["truth_post_mean"] = truth(m, ybar1)
                    trials.append(rec)
        print(f"fits {nfit} t {time.time() - t_start:.0f}s", flush=True)

    treated_devs = {t.dev for ts in trans.values() for t in ts}
    per_metric = {
        m: sum(
            1
            for v in trans
            if (x := mde.get((v, m))) and x["mde_rel"] is not None and abs(x["mde_rel"]) <= 0.20
        )
        for m in L.METRICS
    }
    any_metric = sum(
        1
        for v in trans
        if any(
            (x := mde.get((v, m))) and x["mde_rel"] is not None and abs(x["mde_rel"]) <= 0.20
            for m in L.METRICS
        )
    )
    treated_counts = [len(t) for t in trans.values()]
    # Written to WORK_DIR only: this formula overstates power with ~13 treated developers per
    # version (README, "What is left out"), so its numbers are not published.
    q4 = {
        "transitions_with_mde_le_20pct_by_metric": per_metric,
        "transitions_with_any_metric_le_20pct": any_metric,
        "median_mde_rel_by_metric": {
            m: float(
                np.median(
                    [
                        x["mde_rel"]
                        for v in trans
                        if (x := mde.get((v, m))) and x["mde_rel"] is not None
                    ]
                )
            )
            if trans
            else None
            for m in L.METRICS
        },
        "primary_pass": any(n >= 3 for n in per_metric.values()),
        "secondary_pass": any_metric >= 3,
        "note": "cluster-robust MDE; overstates power with ~13 treated developers (see README)",
    }
    write_json(work / f"q4_mde_{tag}.json", q4)
    res: dict = {
        "_meta": meta(
            "q234_c2.py", min_devs=min_devs, draws=draws, bootstrap=L.B, exploratory=(min_devs < 30)
        ),
        "n_developers": len(treated_devs),
        "transitions": len(trans),
        "treated_per_transition": {
            "min": min(treated_counts) if treated_counts else None,
            "median": float(np.median(treated_counts)) if treated_counts else None,
            "max": max(treated_counts) if treated_counts else None,
        },
        "q2_q3": {
            "all": summary(trials),
            "P-label": summary([t for t in trials if t["type"] == "P-label"]),
            "P-date": summary([t for t in trials if t["type"] == "P-date"]),
            "by_metric_P-label": {
                m: summary([t for t in trials if t["metric"] == m and t["type"] == "P-label"])
                for m in L.METRICS
            },
        },
    }
    a, pl = res["q2_q3"]["all"], res["q2_q3"]["P-label"]
    if not a.get("suppressed") and not pl.get("suppressed"):
        res["bars_if_evaluable"] = {
            "q2_trials_ge_500": a["placebo_estimable"] >= 500,
            "q2_fpr_le_7.5pct": a["fpr"] is not None and a["fpr"] <= 0.075,
            "q3_detection_ge_0.80": pl["detection"] is not None and pl["detection"] >= 0.80,
            "q3_coverage_0.90_0.98": pl["coverage"] is not None and 0.90 <= pl["coverage"] <= 0.98,
        }
    (out / f"q234_c2_{tag}.json").write_text(
        json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(res, indent=1))
    print(f"elapsed_s {time.time() - t_start:.0f}")


if __name__ == "__main__":
    main()
