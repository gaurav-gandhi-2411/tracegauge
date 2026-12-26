"""C2 Q5 confounds (report only) + secondary: model switches within one version (report only).

Q1 transitions are empty (0 with >=30 developers), so Q5 is reported on transitions with >=10
developers. Only medians/ranges across those transitions are published, never a per-version row.
Cells with < 5 developers are suppressed.

Usage: python scripts/q5_c2.py --swechat SWECHAT_ROOT --work WORK_DIR [--out RESULTS_DIR]
Output: RESULTS_DIR/q5_c2.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import c2lib as L
import numpy as np
from common import MIN_CELL, add_paths, meta, out_dir, swechat_dir, work_dir

KEYS = (
    "model_mix_tvd",
    "repo_mix_tvd",
    "post_sessions_in_new_repo_share",
    "persona_tvd",
    "share_devs_other_change_within_7d",
    "other_transitions_median_t0_within_7d",
)


def tvd(a: Counter, b: Counter) -> float | None:
    """Total-variation distance between two count distributions."""
    na, nb = sum(a.values()), sum(b.values())
    if not na or not nb:
        return None
    return 0.5 * sum(abs(a[k] / na - b[k] / nb) for k in set(a) | set(b))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap, swechat=True)
    args = ap.parse_args()
    root, work, out = swechat_dir(args.swechat), work_dir(args.work), out_dir(args.out)
    import pandas as pd

    pq = pd.read_parquet(root / "sessions.parquet", columns=["transcript_path", "user_persona"])
    pq["stem"] = pq["transcript_path"].fillna("").map(lambda p: Path(p).stem)
    persona = dict(zip(pq["stem"], pq["user_persona"], strict=False))
    data = L.load(work)
    ev = L.transition_events(data)
    trans = {v: L.treated_for(data, v, e) for v, e in ev.items()}
    trans = {v: t for v, t in trans.items() if len(t) >= 10}
    med_t0 = {v: float(np.median([t.t0 for t in ts])) for v, ts in trans.items()}
    rows = []
    for v, ts in sorted(trans.items()):
        vk = L.semver(v)
        mm_pre, mm_post, rp_pre, rp_post, pp_pre, pp_post = (Counter() for _ in range(6))
        new_repo = tot_post = near = 0
        for t in ts:
            ss = data[t.dev]
            pre = [s for s in ss if t.t0 - L.WIN <= s.start < t.t0 and s.vkey < vk]
            post = [s for s in ss if t.t0 <= s.start < t.t0 + L.WIN and s.version == v]
            mm_pre.update(s.model for s in pre)
            mm_post.update(s.model for s in post)
            rp_pre.update(t.dev + s.repo for s in pre)
            rp_post.update(t.dev + s.repo for s in post)
            pp_pre.update(str(persona.get(s.src)) for s in pre)
            pp_post.update(str(persona.get(s.src)) for s in post)
            pre_repos = {s.repo for s in pre}
            new_repo += sum(1 for s in post if s.repo not in pre_repos)
            tot_post += len(post)
            # another version change within +-7 days of t0
            near += any(
                abs(ss[i].start - t.t0) <= 7 * L.DAY
                and ss[i].start != t.t0
                and ss[i].version != ss[i - 1].version
                for i in range(1, len(ss))
            )
        rows.append(
            {
                "treated_devs": len(ts),
                "model_mix_tvd": tvd(mm_pre, mm_post),
                "repo_mix_tvd": tvd(rp_pre, rp_post),
                "post_sessions_in_new_repo_share": new_repo / tot_post if tot_post else None,
                "persona_tvd": tvd(pp_pre, pp_post),
                "share_devs_other_change_within_7d": near / len(ts),
                "other_transitions_median_t0_within_7d": sum(
                    1 for w, m in med_t0.items() if w != v and abs(m - med_t0[v]) <= 7 * L.DAY
                ),
            }
        )
    # ---- secondary: model switches within one version
    sw: dict[str, list] = {}
    for dev, ss in data.items():
        seen = set()
        for i in range(1, len(ss)):
            a, b = ss[i - 1], ss[i]
            if (
                a.model
                and b.model
                and a.model != b.model
                and a.version == b.version
                and b.model not in seen
            ):
                seen.add(b.model)
                pre = [
                    s
                    for s in ss
                    if b.start - L.WIN <= s.start < b.start
                    and s.version == b.version
                    and s.model == a.model
                ]
                post = [
                    s
                    for s in ss
                    if b.start <= s.start < b.start + L.WIN
                    and s.version == b.version
                    and s.model == b.model
                ]
                if len(pre) >= 3 and len(post) >= 3:
                    sw.setdefault(b.model, []).append(dev)
    sec = sorted(
        ({"target_model": m, "qualifying_devs": len(set(d))} for m, d in sw.items()),
        key=lambda r: -r["qualifying_devs"],
    )
    n_suppressed = sum(1 for r in sec if r["qualifying_devs"] < MIN_CELL)
    sec = [r for r in sec if r["qualifying_devs"] >= MIN_CELL]
    n_dev_transitions = sum(r["treated_devs"] for r in rows)
    shares = [r["share_devs_other_change_within_7d"] for r in rows]
    res = {
        "_meta": meta("q5_c2.py", seed=None, min_cell=MIN_CELL),
        "transitions_ge10": {
            "n_transitions": len(rows),
            "n_developer_transitions": n_dev_transitions,
            "treated_per_transition_min": min(r["treated_devs"] for r in rows),
            "treated_per_transition_max": max(r["treated_devs"] for r in rows),
            "n_developers": len({t.dev for ts in trans.values() for t in ts}),
            "summary_median_over_transitions": {
                k: float(np.median([r[k] for r in rows if r[k] is not None])) for k in KEYS
            },
            "share_devs_other_change_within_7d_range": [min(shares), max(shares)],
        },
        "secondary_model_switch_same_version": sec,
        "secondary_targets_suppressed": n_suppressed,
        "secondary_targets_ge30": sum(1 for r in sec if r["qualifying_devs"] >= 30),
    }
    (out / "q5_c2.json").write_text(
        json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
