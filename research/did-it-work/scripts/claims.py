"""Print the numbers behind each SWE-chat claim, from the aggregate JSON the pipeline wrote.

Usage: python scripts/claims.py CLAIM [CLAIM ...] [--results RESULTS_DIR]
  CLAIM: P-01 P-02 P-03 P-04 P-04b P-05 P-07 P-08 P-09 P-10 P-11, or `all`.
Needs only the results JSON (no dataset): run the pipeline steps in README.md first, or use the
committed results/ directory as is.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from common import DEFAULT_RESULTS


def f(x: float | None, nd: int = 4) -> str:
    """Format a number (None -> n/a)."""
    return "n/a" if x is None else f"{x:.{nd}f}"


def ci(c: list | None, nd: int = 4) -> str:
    """Format an interval."""
    return "n/a" if not c else f"[{f(c[0], nd)}, {f(c[1], nd)}]"


class Res:
    """Lazy loader for results/*.json."""

    def __init__(self, d: Path) -> None:
        self.d = d

    def __call__(self, name: str) -> dict:
        p = self.d / f"{name}.json"
        if not p.is_file():
            raise SystemExit(f"{p} not found: run the pipeline step that writes it (README.md)")
        return json.loads(p.read_text(encoding="utf-8"))


def p01(R: Res) -> None:
    pw = R("q2")["swe"]["per_week"]
    q = R("q2")["swe"]["qualifying"]
    v, a = pw["version"], pw["any"]
    print("P-01 SWE-chat version changes per developer-week")
    print(f"  median {f(v['median'])} CI {ci(v['median_ci'])}  mean {f(v['mean'], 2)}")
    print(f"  developers {q['n_developers']}  developer-weeks {q['developer_weeks']}")
    print("P-01b four detector types (model, version, MCP used, skills used) per week")
    print(f"  median {f(a['median'])} CI {ci(a['median_ci'])}")


def p02(R: Res) -> None:
    c = R("gather")["confound_swe"]
    q = R("q2")["swe"]
    print("P-02 changes with another change by the same developer within +-3 days")
    print(f"  share {f(c['share'])} cluster-bootstrap CI {ci(c['cluster_ci'])}")
    print(f"  events {c['events']}  developers with events {c['n_developers']}")
    x = q["confound_config_types_exploratory"]
    print(f"  exploratory, model+version only: share {f(x['share'])} of {x['events']} events")


def p03(R: Res) -> None:
    s = R("q3")["summary"]["cache_churn_share"]
    q = R("q3")["qualifying"]
    print("P-03 SWE-chat only: days to detect a 20% change in cache-creation share of spend")
    print(f"  median days {f(s['median_days'], 2)} CI {ci(s['median_days_ci'], 1)}")
    print(f"  median sessions per arm {f(s['median_n_req'], 0)}")
    print(f"  developers with >=20 sessions {q['n_developers']}")
    print("  note: the published 77 days (153 developers) also pools one private developer")
    print("  other metrics (median days):")
    for m, v in R("q3")["summary"].items():
        if m != "cache_churn_share" and v and not v.get("suppressed"):
            print(f"    {m} {f(v['median_days'], 1)}")


def _q4(R: Res, name: str) -> dict | None:
    o = R(name)["overall"]
    if o.get("suppressed"):
        print(f"  {name}: suppressed (fewer than 5 developers with a defined trial)")
        return None
    return o


def _seeds(R: Res, name: str, what: str) -> None:
    for mode, label in ((name, "as run"), (f"{name}_plan", "at least 10 per arm")):
        c = R("q4_seeds")[mode]
        if c.get("suppressed"):
            print(f"  {name}, {label}: suppressed (fewer than 5 developers)")
        else:
            print(
                f"  {name}, {label}, seeds 0-29: median {what} {f(c[what + '_median'])} "
                f"range {ci([c[what + '_min'], c[what + '_max']])}"
            )


def p04(R: Res) -> None:
    print("P-04 placebo false-positive rate, SWE-chat developers only (pre-registered design)")
    o = _q4(R, "q4_repo")
    if o:
        print(
            f"  fpr {f(o['fpr'])} Wilson CI {ci(o['fpr_ci'])} "
            f"on {o['placebo_defined']} trials from {o['n_developers']} developers"
        )
    _seeds(R, "repo", "fpr")


def p05(R: Res) -> None:
    print("P-05 coverage of a planted 20% effect, SWE-chat developers only")
    o = _q4(R, "q4_repo")
    if o:
        print(
            f"  coverage {f(o['coverage_all'])} Wilson CI {ci(o['coverage_ci'])} "
            f"on {o['inject_defined']} trials from {o['n_developers']} developers"
        )
    _seeds(R, "repo", "coverage")


def p04b(R: Res) -> None:
    print("P-04b exploratory: only model/version events excluded; same order vs shuffled order")
    for name in ("q4_repo_cfg", "q4_repo_cfg_shuf"):
        o = _q4(R, name)
        if o:
            print(
                f"  {name}: fpr {f(o['fpr'])} Wilson CI {ci(o['fpr_ci'])} "
                f"on {o['placebo_defined']} trials from {o['n_developers']} developers"
            )
    for name in ("repo_cfg", "repo_cfg_shuf"):
        _seeds(R, name, "fpr")


def p07(R: Res) -> None:
    v = R("q1")["swe"]["version"]
    print("P-07 version detector (first record of a session) precision")
    print(
        f"  precision {f(v['precision'])} Wilson CI {ci(v['precision_ci'])} "
        f"on {v['detector_events']} detected version changes"
    )
    m = R("q1")["swe"]["model"]
    print(
        f"  model detector precision {f(m['precision'])} (bar 0.95): {R('q1')['bars']['model:swe']}"
    )


def p08(R: Res) -> None:
    g = R("gather")
    print("P-08 versions seen in SWE-chat v2")
    print(
        f"  all streams {g['swe_all']['versions_seen']}  known-id developers "
        f"{g['swe_known']['versions_seen']}"
    )
    print(
        f"  known-id sessions on 2.1.x {f(100 * g['swe_known']['share_sessions_on_2_1_x'], 2)}%"
        f"  dates {g['swe_all']['first']} to {g['swe_all']['last']}"
    )


def p09(R: Res) -> None:
    e = R("gather")["c2_entries"]
    q = R("q1_c2")
    print("P-09 developers per version")
    print(
        f"  versions entered by some developer {e['versions_entered']}, by >=30 developers "
        f"{e['entered_by_ge30_developers']} (max {e['max_developers_entering_one_version']})"
    )
    print(
        f"  qualifying (>=3 sessions each side within 14 days, same model): versions with >=30 "
        f"{q['n_q1_transitions']}, best {q['best_qualifying_developers']}"
    )


def p10(R: Res) -> None:
    t = R("q5_c2")["transitions_ge10"]
    print("P-10 versions with >=10 qualifying developers: another version change within +-7 days")
    print(
        f"  median {f(t['summary_median_over_transitions']['share_devs_other_change_within_7d'], 3)}"
        f" range {ci(t['share_devs_other_change_within_7d_range'], 3)}"
        f" over {t['n_transitions']} versions, {t['n_developer_transitions']} developer-transitions"
    )


def p11(R: Res) -> None:
    d = R("q234_c2_min10")
    pl = d["q2_q3"]["P-label"]
    print("P-11 EXPLORATORY: planted 20% effect at real upgrade dates (P-label trials)")
    print(
        f"  detection {f(pl['detection'])} Wilson CI {ci(pl['detection_ci'])} "
        f"on {pl['inject_estimable']} trials, {d['transitions']} versions, "
        f"median {d['treated_per_transition']['median']} treated developers per version"
    )
    for m, c in d["q2_q3"]["by_metric_P-label"].items():
        print(f"    {m}: detection {f(c['detection'])} ({c['inject_estimable']} trials)")


CLAIMS: dict[str, Callable[[Res], None]] = {
    "P-01": p01,
    "P-02": p02,
    "P-03": p03,
    "P-04": p04,
    "P-04b": p04b,
    "P-05": p05,
    "P-07": p07,
    "P-08": p08,
    "P-09": p09,
    "P-10": p10,
    "P-11": p11,
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("claims", nargs="+", choices=[*CLAIMS, "all"])
    ap.add_argument("--results", default=str(DEFAULT_RESULTS))
    args = ap.parse_args()
    R = Res(Path(args.results))
    for c in CLAIMS if "all" in args.claims else args.claims:
        CLAIMS[c](R)


if __name__ == "__main__":
    main()
