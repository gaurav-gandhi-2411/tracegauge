"""Q2: change frequency and the +-3-day confound share (METHODS_C Q2 + A3). Reported, no bar.

Usage: python scripts/q2.py --work WORK_DIR [--out RESULTS_DIR]
Output: RESULTS_DIR/q2.json (aggregates only). Bootstrap: developer-level, 2,000, seed 42.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict

import numpy as np
from common import MIN_CELL, add_paths, guard_cell, load_sessions, meta, out_dir, work_dir
from events import detector_events, streams

DAY = 86400.0
TYPES = ["model", "version", "mcp", "skills"]


def confound(ev: dict) -> dict:
    """Share of events with another event of the same developer within +-3 days."""
    tot = conf = 0
    by_tot, by_conf = Counter(), Counter()
    devs: set[str] = set()
    by_devs: dict[str, set[str]] = defaultdict(set)
    for dev, evs in ev.items():
        for k, (t, typ, _) in enumerate(evs):
            other = any(abs(t2 - t) <= 3 * DAY for j, (t2, _, _) in enumerate(evs) if j != k)
            tot += 1
            conf += other
            by_tot[typ] += 1
            by_conf[typ] += other
            devs.add(dev)
            by_devs[typ].add(dev)
    return {
        "tot": tot,
        "conf": conf,
        "by_tot": by_tot,
        "by_conf": by_conf,
        "devs": devs,
        "by_devs": by_devs,
    }


def boot(vals: np.ndarray, stat, rng: np.random.Generator, b: int = 2000) -> list[float]:
    """Percentile bootstrap CI of `stat` over developers."""
    idx = rng.integers(0, len(vals), size=(b, len(vals)))
    s = stat(vals[idx], axis=1)
    return [float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap)
    args = ap.parse_args()
    work, out = work_dir(args.work), out_dir(args.out)
    rows = load_sessions(work)
    rng = np.random.default_rng(42)
    st = streams(rows)
    ev = detector_events(rows)
    per_dev_rates: dict[str, list[float]] = {t: [] for t in [*TYPES, "any"]}
    devs_q = 0
    weeks_total = 0.0
    counts: Counter = Counter()
    for dev, ss in st.items():
        span = (ss[-1]["start"] - ss[0]["start"]) / DAY
        if len(ss) < 2 or span < 7:
            continue
        devs_q += 1
        w = span / 7
        weeks_total += w
        c = Counter(typ for _, typ, _ in ev.get(dev, []))
        counts.update(c)
        for t in TYPES:
            per_dev_rates[t].append(c[t] / w)
        per_dev_rates["any"].append(sum(c[t] for t in TYPES) / w)
    solo_q = sum(
        1
        for d, ss in st.items()
        if d.startswith("solo:") and len(ss) >= 2 and (ss[-1]["start"] - ss[0]["start"]) >= 7 * DAY
    )
    R: dict = {
        "qualifying": {
            "n_developers": devs_q,
            "solo_qualifying": solo_q,
            "developer_weeks": round(weeks_total, 1),
        },
        "events": {t: counts[t] for t in TYPES},
        "per_week": {},
    }
    for t, v in per_dev_rates.items():
        a = np.array(v)
        if not len(a):
            continue
        cell = {
            "pooled_rate": (sum(counts[x] for x in TYPES) if t == "any" else counts[t])
            / weeks_total,
            "median": float(np.median(a)),
            "mean": float(a.mean()),
            "median_ci": boot(a, np.median, rng) if len(a) > 1 else None,
            "mean_ci": boot(a, np.mean, rng) if len(a) > 1 else None,
        }
        R["per_week"][t] = guard_cell(cell, len(a))
    c = confound(ev)
    R["confound"] = guard_cell(
        {
            "events": c["tot"],
            "with_other_within_3d": c["conf"],
            "share": c["conf"] / c["tot"] if c["tot"] else None,
        },
        len(c["devs"]),
    )
    R["confound"]["by_type"] = {
        t: guard_cell(
            {
                "events": c["by_tot"][t],
                "share": c["by_conf"][t] / c["by_tot"][t] if c["by_tot"][t] else None,
            },
            len(c["by_devs"][t]),
        )
        for t in TYPES
    }
    # Exploratory (not pre-registered): only config-type detectors (usage-driven MCP-used and
    # skills sets excluded), since those change with activity, not config.
    cfg = {"model", "version"}
    c2 = confound({d: [e for e in v if e[1] in cfg] for d, v in ev.items()})
    R["confound_config_types_exploratory"] = guard_cell(
        {
            "events": c2["tot"],
            "with_other_within_3d": c2["conf"],
            "share": c2["conf"] / c2["tot"] if c2["tot"] else None,
        },
        len(c2["devs"]),
    )
    R["confound_scope"] = "all developer streams in the dataset (rates use qualifying devs only)"
    res = {"_meta": meta("q2.py", min_cell=MIN_CELL), "swe": R}
    (out / "q2.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
