"""Feature extraction for the SWE-chat v2 Claude Code transcripts (one row per session).

Usage:
  python scripts/extract.py --swechat SWECHAT_ROOT --work WORK_DIR

Writes WORK_DIR/sessions_swe.jsonl, which holds per-session rows (hashed developer and repo ids,
timestamps, per-session metrics). WORK_DIR must be outside the repo and is never published.
Developer and repo ids are hashed with a random per-run salt that lives in memory only.

Session = main-chain run with no gap > 60 min. Usage is de-duplicated by message.id (Claude Code
writes one record per content block with identical usage). Definitions: methods/METHODS_C.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from common import SESSIONS_FILE, add_paths, load_prices, swechat_dir, work_dir

GAP_S = 60 * 60
_DATE = re.compile(r"-\d{8}$")
PRICES: dict = {}


def ts(s: str | None) -> float | None:
    """ISO timestamp to epoch seconds (None if unparseable)."""
    if not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def resolve(model: str) -> dict | None:
    """Price entry for a model name (exact, then prefix pattern)."""
    m = _DATE.sub("", (model or "").strip())
    if m in PRICES["models"]:
        return PRICES["models"][m]
    for p in PRICES.get("model_patterns", []):
        if m.startswith(p["prefix"]):
            return PRICES["models"].get(p["model_key"])
    return None


def price(model: str, u: dict) -> tuple[float | None, float]:
    """(total $, cache-creation $) for one message's usage; total None if unpriced."""
    e = resolve(model)
    if e is None:
        return None, 0.0
    fast = u.get("speed") == "fast" and e.get("fast_input_usd_per_mtok")
    rin = (e["fast_input_usd_per_mtok"] if fast else e["input_usd_per_mtok"]) / 1e6
    rout = (e["fast_output_usd_per_mtok"] if fast else e["output_usd_per_mtok"]) / 1e6
    cm = PRICES["cache_multipliers"]
    rd = e.get("cache_read_multiplier", cm["read"])
    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    c1h = int(cc.get("ephemeral_1h_input_tokens") or 0)
    ctot = int(u.get("cache_creation_input_tokens") or 0)
    c5 = max(ctot - c1h, 0)
    create = rin * (c5 * cm["write_5min"] + c1h * cm["write_1hr"])
    total = (
        rin * int(u.get("input_tokens") or 0)
        + rout * int(u.get("output_tokens") or 0)
        + create
        + rin * rd * int(u.get("cache_read_input_tokens") or 0)
    )
    return total, create


def records(path: Path) -> Iterator[dict]:
    """JSON objects of a JSONL file, skipping malformed lines."""
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict):
                yield r


def mcp_servers(names: list) -> set[str]:
    """MCP server names from `mcp__<server>__<tool>` tool names."""
    out = set()
    for n in names:
        m = re.match(r"mcp__([^_]+(?:_[^_]+)*?)__", str(n))
        if m:
            out.add(m[1])
    return out


class Session:
    """Accumulator for one session (a gap-free run of main-chain records)."""

    def __init__(self, dev: str, repo: str, src: str) -> None:
        self.dev, self.repo, self.src = dev, repo, src
        self.start: float | None = None
        self.end: float | None = None
        self.first_model: str | None = None
        self.first_version: str | None = None
        self.models: Counter = Counter()
        self.versions: Counter = Counter()
        self.mcp_used: set[str] = set()
        self.mcp_cfg: set[str] = set()
        self.mcp_cfg_known = False
        self.skills: set[str] = set()
        self.msg_seen: set[str] = set()
        self.tok = 0
        self.n_msgs = 0
        self.usd = 0.0
        self.usd_create = 0.0
        self.unpriced = 0
        self.turns = 0
        self.tool_seq: list[tuple[str, str]] = []
        self.err_ids: set[str] = set()

    def row(self) -> dict:
        """The per-session output row."""
        retries = 0
        for i, (tid, name) in enumerate(self.tool_seq[:-1]):
            if tid in self.err_ids and self.tool_seq[i + 1][1] == name:
                retries += 1
        main_model = next((m for m, _ in self.models.most_common() if m != "<synthetic>"), None)
        return {
            "dev": self.dev,
            "repo": self.repo,
            "src": self.src,
            "start": self.start,
            "end": self.end,
            "first_model": self.first_model,
            "model": main_model,
            "first_version": self.first_version,
            "version": self.versions.most_common(1)[0][0] if self.versions else None,
            "mcp_used": sorted(self.mcp_used),
            "mcp_cfg": sorted(self.mcp_cfg) if self.mcp_cfg_known else None,
            "skills": sorted(self.skills),
            "n_msgs": self.n_msgs,
            "tok_per_msg": (self.tok / self.n_msgs) if self.n_msgs else None,
            "usd": None if self.unpriced else self.usd,
            "usd_create": self.usd_create,
            "unpriced_msgs": self.unpriced,
            "turns": self.turns,
            "retries": retries,
        }


def process_file(path: Path, dev: str, repo: str, src: str, seen: set[str]) -> list[dict]:
    """Split one transcript into sessions and return their rows."""
    sessions: list[Session] = []
    cur: Session | None = None
    last_t = None
    for r in records(path):
        u = r.get("uuid")
        if u:
            if u in seen:
                continue
            seen.add(u)
        if r.get("isSidechain"):
            continue
        t = ts(r.get("timestamp"))
        if t is not None:
            if cur is None or (last_t is not None and t - last_t > GAP_S):
                cur = Session(dev, repo, src)
                sessions.append(cur)
                cur.start = t
            last_t = t
            cur.end = t
        if cur is None:
            continue
        if r.get("version") and cur.first_version is None:
            cur.first_version = r["version"]
        if r.get("version"):
            cur.versions[r["version"]] += 1
        att = r.get("attachment") if isinstance(r.get("attachment"), dict) else {}
        if att.get("type") == "mcp_instructions_delta":
            cur.mcp_cfg_known = True
            cur.mcp_cfg |= set(att.get("addedNames") or [])
            cur.mcp_cfg -= set(att.get("removedNames") or [])
        elif att.get("type") == "deferred_tools_record":
            names = []
            for e in att.get("entries") or []:
                names.append(e.get("name") if isinstance(e, dict) else e)
            s = mcp_servers(names)
            if s:
                cur.mcp_cfg_known = True
                cur.mcp_cfg |= s
        msg = r.get("message") if isinstance(r.get("message"), dict) else {}
        typ = r.get("type")
        if typ == "assistant":
            model = msg.get("model") or ""
            if model and model != "<synthetic>":
                if cur.first_model is None:
                    cur.first_model = model
                cur.models[model] += 1
            content = msg.get("content") if isinstance(msg.get("content"), list) else []
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    name = str(b.get("name", ""))
                    cur.tool_seq.append((str(b.get("id")), name))
                    cur.mcp_used |= mcp_servers([name])
                    if name == "Skill" and isinstance(b.get("input"), dict):
                        cur.skills.add(str(b["input"].get("skill") or b["input"].get("name")))
            usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else None
            mid = msg.get("id") or r.get("requestId")
            if usage and mid and mid not in cur.msg_seen and model != "<synthetic>":
                cur.msg_seen.add(mid)
                cur.n_msgs += 1
                cur.tok += sum(
                    int(usage.get(k) or 0)
                    for k in (
                        "input_tokens",
                        "output_tokens",
                        "cache_creation_input_tokens",
                        "cache_read_input_tokens",
                    )
                )
                tot, cr = price(model, usage)
                if tot is None:
                    cur.unpriced += 1
                else:
                    cur.usd += tot
                    cur.usd_create += cr
        elif typ == "user":
            content = msg.get("content")
            if isinstance(content, list):
                is_prompt = False
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_result" and b.get("is_error"):
                        cur.err_ids.add(str(b.get("tool_use_id")))
                    if b.get("type") == "text":
                        is_prompt = True
                if is_prompt and not r.get("isMeta"):
                    cur.turns += 1
            elif (
                isinstance(content, str)
                and not r.get("isMeta")
                and not content.startswith(("<command-", "<local-command", "Caveat:"))
            ):
                cur.turns += 1
    return [s.row() for s in sessions if s.n_msgs > 0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    add_paths(ap, swechat=True, out=False)
    args = ap.parse_args()
    root = swechat_dir(args.swechat)
    work = work_dir(args.work)
    PRICES.update(load_prices())
    # per-run random salt, memory only: hashed ids cannot be linked across runs or back to users
    salt = secrets.token_hex(16)

    def hid(x: str) -> str:
        return hashlib.sha256((salt + x).encode()).hexdigest()[:12]

    import pandas as pd

    sess = pd.read_parquet(
        root / "sessions.parquet", columns=["user_id", "transcript_path", "repo_id"]
    )
    sess["stem"] = sess["transcript_path"].map(lambda p: Path(str(p)).stem)
    stem2dev = dict(zip(sess["stem"], sess["user_id"], strict=False))
    stem2repo = dict(zip(sess["stem"], sess["repo_id"], strict=False))
    rows: list[dict] = []
    seen: set[str] = set()
    for sub in ("transcripts", "transcripts1"):
        for f in sorted((root / sub).glob("*.jsonl")):
            dev = stem2dev.get(f.stem)
            # a transcript with no user_id is its own developer, marked "solo:"
            dev_id = hid(str(dev)) if isinstance(dev, str) and dev else "solo:" + hid(f.stem)
            repo = stem2repo.get(f.stem)
            repo_id = hid(str(repo)) if isinstance(repo, str) else "?"
            rows += process_file(f, dev_id, repo_id, f.stem, seen)
    with (work / SESSIONS_FILE).open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    print("swe sessions", len(rows), "devs", len({r["dev"] for r in rows}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
