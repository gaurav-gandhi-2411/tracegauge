"""SWE-chat-side numbers behind the published claims: versions seen, the +-3-day confound share
with a developer-cluster bootstrap CI (2,000 resamples, seed 42), and how many developers entered
each version.

Usage: python scripts/gather.py --work WORK_DIR [--out RESULTS_DIR]
Output: RESULTS_DIR/gather.json (aggregates only; no per-version rows).
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

import c2lib as L
import numpy as np
from common import add_paths, load_sessions, meta, out_dir, work_dir
from events import detector_events

DAY = 86400.0


def iso(t: float) -> str:
    """Epoch seconds to a UTC date."""
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap)
    args = ap.parse_args()
    work, out = work_dir(args.work), out_dir(args.out)
    swe = load_sessions(work)
    known = [r for r in swe if not r["dev"].startswith("solo:")]
    starts = [r["start"] for r in swe if r.get("start")]
    ks = [r["start"] for r in known]
    out_obj: dict = {"_meta": meta("gather.py")}
    out_obj["swe_all"] = {
        "sessions": len(swe),
        "developer_streams_incl_solo": len({r["dev"] for r in swe}),
        "first": iso(min(starts)),
        "last": iso(max(starts)),
        "versions_seen": len({r["version"] for r in swe if r.get("version")}),
    }
    kv = [r["version"] for r in known if r.get("version")]
    out_obj["swe_known"] = {
        "sessions": len(known),
        "n_developers": len({r["dev"] for r in known}),
        "first": iso(min(ks)),
        "last": iso(max(ks)),
        "versions_seen": len(set(kv)),
        "share_sessions_on_2_1_x": sum(v.startswith("2.1.") for v in kv) / len(kv),
    }
    # ---- confound share with developer-cluster bootstrap CI (all streams, as pre-registered)
    ev = detector_events(swe)
    per_dev = []
    for evs in ev.values():
        if not evs:
            continue
        tot = conf = 0
        for k, (t, _, _) in enumerate(evs):
            tot += 1
            conf += any(abs(t2 - t) <= 3 * DAY for j, (t2, _, _) in enumerate(evs) if j != k)
        per_dev.append((tot, conf))
    a = np.array(per_dev, float)
    rng = np.random.default_rng(42)
    idx = rng.integers(0, len(a), size=(2000, len(a)))
    bs = a[idx, 1].sum(axis=1) / a[idx, 0].sum(axis=1)
    out_obj["confound_swe"] = {
        "n_developers": len(a),
        "events": int(a[:, 0].sum()),
        "confounded": int(a[:, 1].sum()),
        "share": float(a[:, 1].sum() / a[:, 0].sum()),
        "cluster_ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
    }
    # ---- C2: versions entered by >=30 distinct developers at all (any window)
    data = L.load(work)
    tev = L.transition_events(data)
    ent = sorted((len({d for d, _, _ in e}) for e in tev.values()), reverse=True)
    out_obj["c2_entries"] = {
        "n_developers": len(data),
        "versions_entered": len(tev),
        "entered_by_ge30_developers": sum(x >= 30 for x in ent),
        "max_developers_entering_one_version": ent[0],
    }
    (out / "gather.json").write_text(
        json.dumps(out_obj, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(out_obj, indent=1))


if __name__ == "__main__":
    main()
