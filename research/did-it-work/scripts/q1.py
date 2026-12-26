"""Q1: change-detection precision/recall (methods/METHODS_C.md, incl. amendments A1, A2).

Usage: python scripts/q1.py --swechat SWECHAT_ROOT --work WORK_DIR [--out RESULTS_DIR]
Output: RESULTS_DIR/q1.json (aggregates only) and a printed table.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable
from pathlib import Path

from common import add_paths, guard_cell, load_sessions, meta, out_dir, swechat_dir, work_dir
from events import streams

MIN_TRUTH = 10
Pair = tuple[bool, bool, str]  # (detector event, truth event, developer)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    """Wilson score interval."""
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def pr_counts(pairs: list[Pair]) -> dict:
    """Precision/recall cell from (detector_event, truth_event, dev) at evaluable boundaries."""
    tp = sum(1 for d, t, _ in pairs if d and t)
    det = sum(1 for d, _, _ in pairs if d)
    tru = sum(1 for _, t, _ in pairs if t)
    p_lo, p_hi = wilson(tp, det)
    r_lo, r_hi = wilson(tp, tru)
    cell = {
        "boundaries": len(pairs),
        "detector_events": det,
        "truth_events": tru,
        "tp": tp,
        "precision": tp / det if det else None,
        "precision_ci": [p_lo, p_hi],
        "recall": tp / tru if tru else None,
        "recall_ci": [r_lo, r_hi],
    }
    # >= MIN_CELL developers behind the boundaries, the detector events and the truth events
    n_dev = min(
        len({dev for _, _, dev in pairs}),
        len({dev for d, _, dev in pairs if d}),
        len({dev for _, t, dev in pairs if t}),
    )
    out = guard_cell(cell, n_dev)
    if not out.get("suppressed"):
        out["n_developers"] = len({dev for _, _, dev in pairs})
    return out


def boundary_pairs(st: dict[str, list[dict]], det: Callable, truth: Callable) -> list[Pair]:
    """Detector/truth outcomes at every consecutive-session boundary where both are defined."""
    out = []
    for dev, ss in st.items():
        for a, b in zip(ss, ss[1:], strict=False):
            d, t = det(a, b), truth(a, b)
            if d is None or t is None:
                continue
            out.append((d, t, dev))
    return out


def ne(x: object, y: object) -> bool | None:
    """x != y, or None if either is missing."""
    return None if x is None or y is None else x != y


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap, swechat=True)
    args = ap.parse_args()
    root, work, out = swechat_dir(args.swechat), work_dir(args.work), out_dir(args.out)
    rows = load_sessions(work)
    import pandas as pd

    pq = pd.read_parquet(root / "sessions.parquet", columns=["transcript_path", "model"])
    pq["stem"] = pq["transcript_path"].fillna("").map(lambda p: Path(p).stem)
    pq_model = dict(zip(pq["stem"], pq["model"], strict=False))

    st = streams(rows)
    r: dict = {"sessions": len(rows), "developer_streams": len(st)}
    r["model"] = pr_counts(
        boundary_pairs(
            st,
            lambda a, b: ne(a["first_model"], b["first_model"]),
            lambda a, b: ne(a["model"], b["model"]),
        )
    )
    r["version"] = pr_counts(
        boundary_pairs(
            st,
            lambda a, b: ne(a["first_version"], b["first_version"]),
            lambda a, b: ne(a["version"], b["version"]),
        )
    )
    r["mcp"] = pr_counts(
        boundary_pairs(
            st,
            lambda a, b: set(a["mcp_used"]) != set(b["mcp_used"]),
            lambda a, b: (
                None
                if a["mcp_cfg"] is None or b["mcp_cfg"] is None
                else set(a["mcp_cfg"]) != set(b["mcp_cfg"])
            ),
        )
    )
    # Exploratory (no bar): a server used for the first time in the developer's history.
    seen_pairs: list[Pair] = []
    for dev, ss in st.items():
        used: set[str] = set()
        for a, b in zip(ss, ss[1:], strict=False):
            used |= set(a["mcp_used"])
            if a["mcp_cfg"] is None or b["mcp_cfg"] is None:
                continue
            seen_pairs.append(
                (bool(set(b["mcp_used"]) - used), set(a["mcp_cfg"]) != set(b["mcp_cfg"]), dev)
            )
    r["mcp_first_use_exploratory"] = pr_counts(seen_pairs)
    r["skills_changes"] = sum(
        1
        for ss in st.values()
        for a, b in zip(ss, ss[1:], strict=False)
        if set(a["skills"]) != set(b["skills"])
    )
    r["skills_sessions_with_skill"] = sum(1 for x in rows if x["skills"])
    r["model_vs_parquet"] = pr_counts(
        boundary_pairs(
            st,
            lambda a, b: ne(a["first_model"], b["first_model"]),
            lambda a, b: ne(pq_model.get(a["src"]) or None, pq_model.get(b["src"]) or None),
        )
    )
    bars = {}
    for t in ("model", "version", "mcp"):
        c = r[t]
        ok = not c.get("suppressed") and c["truth_events"] >= MIN_TRUTH and c["detector_events"] > 0
        bars[f"{t}:swe"] = (
            "insufficient n" if not ok else ("PASS" if c["precision"] >= 0.95 else "FAIL")
        )
    res = {"_meta": meta("q1.py"), "swe": r, "bars": bars}
    (out / "q1.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    for t, v in r.items():
        if isinstance(v, dict) and not v.get("suppressed"):
            print(
                t,
                {
                    k: (round(x, 4) if isinstance(x, float) else x)
                    for k, x in v.items()
                    if k not in ("precision_ci", "recall_ci")
                },
                "P_ci",
                [round(x, 3) for x in v["precision_ci"] if x is not None],
                "R_ci",
                [round(x, 3) for x in v["recall_ci"] if x is not None],
            )
        else:
            print(t, v)
    print("BARS", bars)


if __name__ == "__main__":
    main()
