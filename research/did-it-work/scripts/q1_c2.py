"""C2 Q1: coverage. Transitions with >=30 qualifying developers; bar >= 5 transitions.

Usage: python scripts/q1_c2.py --work WORK_DIR [--out RESULTS_DIR]
Output: RESULTS_DIR/q1_c2.json. Only distribution summaries across versions are published, never
a per-version row.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

import c2lib as L
from common import add_paths, meta, out_dir, work_dir


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap)
    args = ap.parse_args()
    work, out = work_dir(args.work), out_dir(args.out)
    data = L.load(work)
    ev = L.transition_events(data)
    rows = []
    for v, e in ev.items():
        q = L.treated_for(data, v, e, same_model=True)
        q_nm = L.treated_for(data, v, e, same_model=False)
        rows.append(
            {
                "version": v,
                "entries": len(e),
                "qualifying": len(q),
                "qualifying_no_model_restriction": len(q_nm),
            }
        )
    rows.sort(key=lambda r: -r["qualifying"])
    q1 = [r for r in rows if r["qualifying"] >= 30]
    # sensitivity (no bar): minor-series grouping, e.g. 2.1.x as one "transition" (first entry
    # into the series from an older series)
    minor: dict[str, list] = {}
    for dev, ss in data.items():
        seen = set()
        for i in range(1, len(ss)):
            a, b = ss[i - 1].vkey[:2], ss[i].vkey[:2]
            if a < b and b not in seen:
                seen.add(b)
                minor.setdefault(".".join(map(str, b)), []).append((dev, ss[i].start, i))
    minor_q = []
    for mv, e in minor.items():
        cnt = 0
        for dev, t0, _ in e:
            ss = data[dev]
            pre = [
                s for s in ss if t0 - L.WIN <= s.start < t0 and s.vkey[:2] < L.semver(mv + ".0")[:2]
            ]
            post = [
                s
                for s in ss
                if t0 <= s.start < t0 + L.WIN and s.vkey[:2] == L.semver(mv + ".0")[:2]
            ]
            mm = L.modal([s.model for s in pre + post])
            pre = [s for s in pre if s.model == mm]
            post = [s for s in post if s.model == mm]
            cnt += len(pre) >= 3 and len(post) >= 3
        minor_q.append(cnt)
    hist = Counter(min(r["qualifying"] // 10 * 10, 50) for r in rows)
    res = {
        "_meta": meta("q1_c2.py", seed=None),
        "known_id_developers": len(data),
        "sessions": sum(len(v) for v in data.values()),
        "transitions_observed": len(rows),
        "qualifying_histogram_bins_of_10": {str(k): v for k, v in sorted(hist.items())},
        "n_q1_transitions": len(q1),
        "bar_pass": len(q1) >= 5,
        "best_qualifying_developers": rows[0]["qualifying"],
        "n_ge30_no_model_restriction": sum(
            r["qualifying_no_model_restriction"] >= 30 for r in rows
        ),
        "n_ge10": sum(r["qualifying"] >= 10 for r in rows),
        "minor_series_sensitivity": {
            "series": len(minor_q),
            "series_with_ge30_qualifying": sum(c >= 30 for c in minor_q),
            "best_qualifying_developers": max(minor_q) if minor_q else None,
        },
    }
    (out / "q1_c2.json").write_text(
        json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
