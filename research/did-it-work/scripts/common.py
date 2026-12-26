"""Shared helpers: path guards, session loading, price table, aggregate-output rules.

Nothing here reads a path that was not passed on the command line, except the repo's own
`tracegauge/data/prices.json` (located relative to this file).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
STUDY_DIR = SCRIPTS_DIR.parent  # research/did-it-work
REPO_ROOT = STUDY_DIR.parent.parent
DEFAULT_RESULTS = STUDY_DIR / "results"
PRICES_PATH = REPO_ROOT / "tracegauge" / "data" / "prices.json"
# The study's cost metrics were computed with this table (METHODS_C2: sha256 prefix fcbf5ba8800b0eca)
PRICES_SHA256_PREFIX = "fcbf5ba8800b0eca"
SESSIONS_FILE = "sessions_swe.jsonl"
MIN_CELL = 5  # every published cell must cover at least this many developers
ATTRIBUTION = (
    "Contains information from SALT-NLP/SWE-chat, which is made available under the "
    "ODC Attribution License 1.0 (https://opendatacommons.org/licenses/by/1-0/). "
    "Baumann et al., 2026, arXiv:2604.20779."
)


def add_paths(p: argparse.ArgumentParser, *, swechat: bool = False, out: bool = True) -> None:
    """Register the shared path arguments."""
    if swechat:
        p.add_argument("--swechat", required=True, help="SWE-chat v2 root (has sessions.parquet)")
    p.add_argument("--work", required=True, help="private working dir; must be outside the repo")
    if out:
        p.add_argument(
            "--out", default=str(DEFAULT_RESULTS), help="where aggregate JSON is written"
        )


def work_dir(arg: str, *, create: bool = True) -> Path:
    """Resolve --work and refuse any location inside the repository."""
    w = Path(arg).expanduser().resolve()
    if w == REPO_ROOT or REPO_ROOT in w.parents:
        raise SystemExit(f"refusing --work inside the repo ({w}); per-session data must stay out")
    if create:
        w.mkdir(parents=True, exist_ok=True)
    return w


def swechat_dir(arg: str) -> Path:
    """Resolve --swechat and check it looks like the SWE-chat v2 layout."""
    r = Path(arg).expanduser().resolve()
    if not (r / "sessions.parquet").is_file():
        raise SystemExit(f"--swechat {r}: sessions.parquet not found")
    return r


def out_dir(arg: str) -> Path:
    """Resolve --out (aggregate results) and create it."""
    o = Path(arg).expanduser().resolve()
    o.mkdir(parents=True, exist_ok=True)
    return o


def load_sessions(work: Path) -> list[dict]:
    """Per-session rows written by extract.py into the private work dir."""
    p = work / SESSIONS_FILE
    if not p.is_file():
        raise SystemExit(f"{p} not found: run scripts/extract.py first")
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def load_prices() -> dict:
    """The repo's price table; refuses a table other than the one the study used."""
    raw = PRICES_PATH.read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw).hexdigest()
    if not digest.startswith(PRICES_SHA256_PREFIX):
        raise SystemExit(
            f"{PRICES_PATH} has sha256 {digest[:16]}, the study used {PRICES_SHA256_PREFIX}; "
            "cost metrics would differ from the published numbers"
        )
    return json.loads(raw.decode("utf-8"))


def write_json(path: Path, obj: object, *, indent: int | None = 1) -> None:
    """Write JSON (UTF-8, LF)."""
    path.write_text(json.dumps(obj, indent=indent) + "\n", encoding="utf-8", newline="\n")


def meta(script: str, seed: int | None = 42, **extra: object) -> dict:
    """The `_meta` block every results file carries."""
    return {"script": script, "seed": seed, "attribution": ATTRIBUTION, **extra}


def suppressed() -> dict:
    """Placeholder for a cell that covers fewer than MIN_CELL developers."""
    return {"suppressed": True, "reason": f"fewer than {MIN_CELL} developers"}


def small(n_developers: int) -> bool:
    """True for 1 to MIN_CELL-1 developers: a non-empty group too small to publish."""
    return 0 < n_developers < MIN_CELL


def guard_cell(cell: dict, n_developers: int) -> dict:
    """Attach the developer count, or replace the cell if it is below the minimum."""
    if n_developers < MIN_CELL:
        return suppressed()
    return {**cell, "n_developers": n_developers}
