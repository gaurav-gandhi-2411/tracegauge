"""Q3: within-(developer x repo) variance, sessions needed per arm and days to verdict
(METHODS_C Q3 + A3). Bar: for >= 1 metric, median qualifying developer days <= 14.

SWE-chat only: qualifying developers are those with >= 20 sessions. (The private study pooled
these with one further developer; see README.)

Usage: python scripts/q3.py --work WORK_DIR [--out RESULTS_DIR]
Output: WORK_DIR/q3_raw.json (per-developer values, private) and RESULTS_DIR/q3.json (aggregates).
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from collections.abc import Callable

import numpy as np
from common import add_paths, guard_cell, load_sessions, meta, out_dir, small, work_dir
from events import streams

DAY = 86400.0
DELTA = math.log(1.2)
Z = 1.959964 + 0.841621
MIN_SESSIONS = 20
METRICS: dict[str, tuple[str, Callable[[dict], float | None]]] = {
    "log_tok_per_turn": (
        "diff",
        lambda r: (
            math.log(r["tok_per_msg"]) if r.get("tok_per_msg") and r["tok_per_msg"] > 0 else None
        ),
    ),
    "retries": ("ratio", lambda r: r.get("retries")),
    "cache_churn_share": (
        "ratio",
        lambda r: (
            r["usd_create"] / r["usd"] if r.get("usd") and r.get("usd_create") is not None else None
        ),
    ),
    "turns": ("ratio", lambda r: r.get("turns")),
    "log_usd": ("diff", lambda r: math.log(r["usd"]) if r.get("usd") and r["usd"] > 0 else None),
}


def group_key(r: dict) -> str:
    """Task-type proxy: the session's repository."""
    return str(r.get("repo"))


def sigma2(rows: list[dict], kind: str, f: Callable) -> tuple[float | None, int, int]:
    """Within-(developer x repo) residual variance of a metric: (sigma2, n_obs, n_groups)."""
    groups = defaultdict(list)
    for r in rows:
        v = f(r)
        if v is not None:
            groups[group_key(r)].append(float(v))
    groups = {k: np.array(v) for k, v in groups.items() if len(v) >= 2}
    ok = sum(1 for v in groups.values()) >= 2 or any(len(v) >= 3 for v in groups.values())
    if not ok:
        return None, 0, 0
    ss = 0.0
    n = g = 0
    for v in groups.values():
        m = v.mean()
        if kind == "ratio":
            if m <= 0:
                continue
            v = v / m
            m = 1.0
        ss += float(((v - m) ** 2).sum())
        n += len(v)
        g += 1
    if n - g <= 0:
        return None, n, g
    return ss / (n - g), n, g


def n_needed(s2: float) -> int:
    """Sessions per arm for 80% power at alpha 0.05 to see a 20% change."""
    return max(1, math.ceil(2 * Z * Z * s2 / (DELTA * DELTA)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap)
    args = ap.parse_args()
    work, out = work_dir(args.work), out_dir(args.out)
    rows = load_sessions(work)
    raw: dict = {"per_dev": {}}
    devs = [(dev, ss) for dev, ss in streams(rows).items() if len(ss) >= MIN_SESSIONS]
    for dev, ss in devs:
        span = max((ss[-1]["start"] - ss[0]["start"]) / DAY, 1.0)
        rate = len(ss) / span
        d = {
            "dataset": "swe",
            "sessions": len(ss),
            "span_days": span,
            "sessions_per_day": rate,
            "metrics": {},
        }
        for m, (kind, f) in METRICS.items():
            s2, n, g = sigma2(ss, kind, f)
            if s2 is None:
                d["metrics"][m] = None
                continue
            nr = n_needed(s2)
            d["metrics"][m] = {
                "sigma2": s2,
                "n_obs": n,
                "groups": g,
                "n_req": nr,
                "days": nr / rate,
            }
        raw["per_dev"][f"swe:{dev}"] = d
    summary: dict = {}
    for m in METRICS:
        vals = [d["metrics"][m]["days"] for d in raw["per_dev"].values() if d["metrics"].get(m)]
        nreq = [d["metrics"][m]["n_req"] for d in raw["per_dev"].values() if d["metrics"].get(m)]
        if not vals:
            summary[m] = None
            continue
        a = np.array(vals)
        rng = np.random.default_rng(42)
        ci = None
        if len(a) > 1:
            bs = np.median(a[rng.integers(0, len(a), size=(2000, len(a)))], axis=1)
            ci = [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
        fast = int((a <= 14).sum())
        summary[m] = guard_cell(
            {
                "median_days": float(np.median(a)),
                "median_days_ci": ci,
                # null when the share would describe a group of 1 to 4 developers
                "share_dev_le_14d": None if small(fast) or small(len(a) - fast) else fast / len(a),
                "median_n_req": float(np.median(nreq)),
                "pass": bool(np.median(a) <= 14),
            },
            len(a),
        )
    passing = [m for m, v in summary.items() if v and not v.get("suppressed") and v["pass"]]
    res = {
        "_meta": meta("q3.py", min_sessions=MIN_SESSIONS, scope="SWE-chat developers only"),
        "qualifying": {
            "n_developers": len(devs),
            "solo_developers": sum(1 for dev, _ in devs if dev.startswith("solo:")),
        },
        "summary": summary,
        "bar": {"pass_any_metric": bool(passing), "passing_metrics": passing},
    }
    (work / "q3_raw.json").write_text(json.dumps(raw), encoding="utf-8", newline="\n")
    (out / "q3.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("qualifying", res["qualifying"])
    for k, v in summary.items():
        if v and not v.get("suppressed"):
            print(
                k,
                {
                    x: (
                        round(y, 2)
                        if isinstance(y, float)
                        else ([round(z, 1) for z in y] if isinstance(y, list) else y)
                    )
                    for x, y in v.items()
                },
            )
        else:
            print(k, v)
    print("BAR", res["bar"])


if __name__ == "__main__":
    main()
