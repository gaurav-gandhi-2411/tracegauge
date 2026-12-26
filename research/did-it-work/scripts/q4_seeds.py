"""How much P-04, P-04b and P-05 depend on the random seed and on the minimum arm size.

q4.py is one random draw. This repeats three designs over seeds 0-29: the planned one (`repo`),
the exploratory one in original order (`repo_cfg`) and in shuffled order (`repo_cfg_shuf`). Each
is run as the study ran it and, with `_plan`, with the plan's rule of at least 10 sessions per arm.

Usage: python scripts/q4_seeds.py --work WORK_DIR [--out RESULTS_DIR]   (after q3.py)
Output: RESULTS_DIR/q4_seeds.json (summary over seeds).
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from common import (
    MIN_CELL,
    add_paths,
    guard_cell,
    load_sessions,
    meta,
    out_dir,
    suppressed,
    work_dir,
    write_json,
)
from q4 import run_trials, summarise

SEEDS = range(30)
WORKERS = 4  # runs are independent, so this changes the time taken and not the numbers


def cell(job: tuple[str, str, int]) -> dict:
    """One full run of a mode with one seed."""
    work, mode, seed = job
    q3 = json.loads((Path(work) / "q3_raw.json").read_text(encoding="utf-8"))
    return summarise(run_trials(load_sessions(Path(work)), q3, mode, seed)[0])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap)
    args = ap.parse_args()
    work, out = work_dir(args.work), out_dir(args.out)
    res: dict = {"_meta": meta("q4_seeds.py", seed=None, seeds="0-29", exploratory=True)}
    modes = [d + rule for d in ("repo", "repo_cfg", "repo_cfg_shuf") for rule in ("", "_plan")]
    with ProcessPoolExecutor(WORKERS) as pool:
        done = list(pool.map(cell, [(str(work), m, seed) for m in modes for seed in SEEDS]))
    for k, mode in enumerate(modes):
        cells = done[k * len(SEEDS) : (k + 1) * len(SEEDS)]
        n_dev = min(c.get("n_developers", 0) for c in cells)
        if n_dev < MIN_CELL:
            res[mode] = suppressed()
            continue
        row: dict = {"seeds": len(cells)}
        for name, key in (("fpr", "fpr"), ("coverage", "coverage_all")):
            v = [c[key] for c in cells]
            row |= {
                f"{name}_median": float(np.median(v)),
                f"{name}_min": min(v),
                f"{name}_max": max(v),
            }
        res[mode] = guard_cell(row, n_dev)
    write_json(out / "q4_seeds.json", res)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
