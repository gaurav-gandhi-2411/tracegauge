"""Q4: placebo and injection trials (METHODS_C Q4 + A3), SWE-chat developers only.

Usage: python scripts/q4.py MODE --work WORK_DIR [--out RESULTS_DIR]
  MODE: repo (primary, per A3) | dev (whole-developer sensitivity)
        | repo_cfg | repo_cfg_shuf   (EXPLORATORY, no bar: only model/version events excluded;
                                      _shuf also breaks the temporal order of the values)
Needs q3.py to have run first (reads WORK_DIR/q3_raw.json).
Output: RESULTS_DIR/q4_MODE.json (aggregates only; cells below 5 developers are suppressed).
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter

import numpy as np
from common import (
    MIN_CELL,
    add_paths,
    guard_cell,
    load_sessions,
    meta,
    out_dir,
    small,
    suppressed,
    work_dir,
)
from events import detector_events, streams
from q3 import METRICS, group_key

DELTA = math.log(1.2)
B = 2000
DRAWS = 10
MIN_ARM = 10


def ci(before: np.ndarray, after: np.ndarray, kind: str, rng: np.random.Generator) -> tuple | None:
    """(estimate, lo, hi) of after-vs-before, or None if undefined."""
    if kind == "ratio" and (before.mean() <= 0 or after.mean() <= 0):
        return None
    ib = rng.integers(0, len(before), size=(B, len(before)))
    ia = rng.integers(0, len(after), size=(B, len(after)))
    mb, ma = before[ib].mean(axis=1), after[ia].mean(axis=1)
    if kind == "diff":
        est, s = after.mean() - before.mean(), ma - mb
    else:
        bad = (mb <= 0) | (ma <= 0)
        if bad.mean() > 0.05:
            return None
        s = np.log(ma[~bad] / mb[~bad])
        est = math.log(after.mean() / before.mean())
    return est, float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))


def w(k: int, n: int) -> list[float] | None:
    """Wilson interval."""
    if not n:
        return None
    z = 1.959964
    ph = k / n
    d = 1 + z * z / n
    c = ph + z * z / (2 * n)
    r = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))
    return [(c - r) / d, (c + r) / d]


def summarise(ts: list[dict]) -> dict:
    """Placebo false-positive rate, injection detection and coverage for a set of trials.

    The cell's developer count is the number of developers with a defined trial. The subset of
    trials whose arms reach the Q3 sample size is a cell of its own (`meets_n`); it is also
    suppressed when the trials left over would come from 1 to 4 developers.
    """
    p = [t["placebo"] for t in ts if t["placebo"]]
    fp = sum(1 for e, lo, hi in p if lo > 0 or hi < 0)
    q = [t["inject"] for t in ts if t["inject"]]
    qm = [t["inject"] for t in ts if t["inject"] and t["meets"]]
    det_m = sum(1 for e, lo, hi in qm if lo > 0)
    cov = sum(1 for e, lo, hi in q if lo <= DELTA <= hi)
    cov_m = sum(1 for e, lo, hi in qm if lo <= DELTA <= hi)
    dev_p = {t["dev"] for t in ts if t["placebo"]}
    dev_q = {t["dev"] for t in ts if t["inject"]}
    dev_m = {t["dev"] for t in ts if t["inject"] and t["meets"]}
    dev_rest = {t["dev"] for t in ts if t["inject"] and not t["meets"]}
    dev_undef = {t["dev"] for t in ts if not t["placebo"]}
    cell = {
        "placebo_defined": len(p),
        "placebo_undefined": None if small(len(dev_undef)) else len(ts) - len(p),
        "fpr": fp / len(p) if p else None,
        "fpr_ci": w(fp, len(p)),
        "inject_defined": len(q),
        "detection_all": sum(1 for e, lo, hi in q if lo > 0) / len(q) if q else None,
        "coverage_all": cov / len(q) if q else None,
        "coverage_ci": w(cov, len(q)),
        "median_n_used": float(np.median([t["n_used"] for t in ts])) if ts else None,
        "meets_n": guard_cell(
            {
                "inject_defined": len(qm),
                "detection": det_m / len(qm) if qm else None,
                "detection_ci": w(det_m, len(qm)),
                "coverage": cov_m / len(qm) if qm else None,
            },
            0 if small(len(dev_rest)) else len(dev_m),
        ),
    }
    return guard_cell(cell, min(len(dev_p), len(dev_q)))


def run_trials(rows: list[dict], q3: dict, mode: str, seed: int = 42) -> tuple[list[dict], Counter]:
    """All placebo/injection trials for a mode, and the developers without a valid cut.

    The plan (Amendment A3) wants at least MIN_ARM sessions per arm. The study's code required
    MIN_ARM sessions to be available on each side but then used only the Q3 sample size, which
    can be smaller. That is kept, so the published figures reproduce. Modes with `_plan` apply
    the plan's rule (used by q4_seeds.py).
    """
    evs = detector_events(rows)
    if "_cfg" in mode:  # EXPLORATORY ONLY (no bar): exclude only config-type events
        evs = {d: [e for e in v if e[1] in ("model", "version")] for d, v in evs.items()}
    rng = np.random.default_rng(seed)
    trials = []
    no_cut: Counter = Counter()
    for dev, ss in streams(rows).items():
        key = f"swe:{dev}"
        if key not in q3["per_dev"]:
            continue
        ev_idx = sorted(i for _, _, i in evs.get(dev, []))
        ev_arr = np.array(ev_idx, dtype=int)
        pos = {id(r): k for k, r in enumerate(ss)}
        for m, (kind, f) in METRICS.items():
            info = q3["per_dev"][key]["metrics"].get(m)
            if not info:
                continue
            n_req = info["n_req"]
            cuts = []  # (values_before_list, values_after_list, n_avail)
            subs = streams(ss, key=group_key).values() if mode.startswith("repo") else [ss]
            for rs in subs:
                vals = [(f(r), pos[id(r)]) for r in rs]
                vals = [(float(v), p) for v, p in vals if v is not None]
                if "_shuf" in mode:  # EXPLORATORY: break temporal order of values
                    perm = rng.permutation(len(vals))
                    vals = [(vals[j][0], vals[i][1]) for i, j in enumerate(perm)]
                for k in range(MIN_ARM, len(vals) - MIN_ARM + 1):
                    avail = min(k, len(vals) - k)
                    n_used = min(n_req, avail)
                    if "_plan" in mode and n_used < MIN_ARM:
                        continue
                    lo, hi = vals[k - n_used][1], vals[k + n_used - 1][1]
                    if len(ev_arr) and ((ev_arr > lo) & (ev_arr <= hi)).any():
                        continue
                    cuts.append((vals, k, n_used, avail))
            if not cuts:
                no_cut[m] += 1
                continue
            for c in rng.integers(0, len(cuts), size=DRAWS):
                vals, k, n_used, avail = cuts[c]
                b = np.array([v for v, _ in vals[k - n_used : k]])
                a = np.array([v for v, _ in vals[k : k + n_used]])
                p = ci(b, a, kind, rng)
                inj = a + DELTA if kind == "diff" else a * 1.2
                q = ci(b, inj, kind, rng)
                trials.append(
                    {
                        "dev": key,
                        "metric": m,
                        "n_used": n_used,
                        "n_req": n_req,
                        "meets": avail >= n_req,
                        "placebo": p,
                        "inject": q,
                    }
                )
    return trials, no_cut


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "mode", nargs="?", default="repo", choices=["repo", "dev", "repo_cfg", "repo_cfg_shuf"]
    )
    add_paths(ap)
    args = ap.parse_args()
    mode = args.mode
    work, out = work_dir(args.work), out_dir(args.out)
    q3 = json.loads((work / "q3_raw.json").read_text(encoding="utf-8"))
    trials, no_cut = run_trials(load_sessions(work), q3, mode)
    res: dict = {
        "_meta": meta(
            "q4.py",
            draws_per_dev_metric=DRAWS,
            bootstrap=B,
            mode=mode,
            exploratory=("_cfg" in mode),
            scope="SWE-chat developers only",
            min_cell=MIN_CELL,
        ),
        "mode": mode,
        "trials": len(trials),
        "dev_metric_without_valid_cut": dict(no_cut),
        "overall": summarise(trials),
        "by_metric": {m: summarise([t for t in trials if t["metric"] == m]) for m in METRICS},
    }
    # one hidden metric could be recovered as the overall cell minus the others: hide them all
    if any(c.get("suppressed") for c in res["by_metric"].values()):
        res["by_metric"] = suppressed()
    if res["overall"].get("placebo_undefined", 0) is None:
        del res["trials"]
    o = res["overall"]
    if o.get("suppressed"):
        for k in ("trials", "dev_metric_without_valid_cut", "by_metric"):
            res.pop(k, None)
    else:
        mn = o["meets_n"]
        detection = None if mn.get("suppressed") else mn["detection"]
        res["bars"] = {
            "placebo_trials_ge_500": o["placebo_defined"] >= 500,
            "fpr_le_7.5pct": o["fpr"] is not None and o["fpr"] <= 0.075,
            # None: not evaluable (fewer than MIN_CELL developers reach the Q3 sample size)
            "detection_ge_0.80": None if detection is None else detection >= 0.80,
            "coverage_0.90_0.98": o["coverage_all"] is not None
            and 0.90 <= o["coverage_all"] <= 0.98,
        }
        res["pass"] = all(v is True for v in res["bars"].values())
    (out / f"q4_{mode}.json").write_text(
        json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
