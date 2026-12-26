"""Shared: per-developer detector events (the Q1 detectors), used by Q2, Q4 and gather."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable


def streams(rows: list[dict], key: Callable[[dict], str] = lambda r: r["dev"]) -> dict:
    """Group rows by `key` and sort each group by session start."""
    out: dict = defaultdict(list)
    for r in rows:
        if r.get("start") is not None:
            out[key(r)].append(r)
    for v in out.values():
        v.sort(key=lambda r: r["start"])
    return out


def detector_events(rows: list[dict]) -> dict[str, list[tuple[float, str, int]]]:
    """dev -> [(boundary_time, type, index_of_next_session_in_dev_stream)].

    Types: model, version, mcp (servers used), skills (skills used); a session boundary is dated
    at the later session's start.
    """
    out: dict[str, list] = {}
    for dev, ss in streams(rows).items():
        ev = []
        for i in range(1, len(ss)):
            a, b = ss[i - 1], ss[i]
            t = b["start"]
            if a["first_model"] and b["first_model"] and a["first_model"] != b["first_model"]:
                ev.append((t, "model", i))
            if (
                a["first_version"]
                and b["first_version"]
                and a["first_version"] != b["first_version"]
            ):
                ev.append((t, "version", i))
            if set(a["mcp_used"]) != set(b["mcp_used"]):
                ev.append((t, "mcp", i))
            if set(a["skills"]) != set(b["skills"]):
                ev.append((t, "skills", i))
        out[dev] = sorted(ev)
    return out
