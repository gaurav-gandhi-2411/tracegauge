"""Assert that results/*.json contain aggregates only.

The check is an allowlist: a key, a string or a list that is not expected here fails, whatever it
looks like. Per file:
  1. an `_meta` block with the script name and exactly the SWE-chat attribution;
  2. every key is in ALLOWED_KEYS, and every string is an allowed value for its key;
  3. lists are number pairs (intervals and ranges), except the two named in LIST_KEYS;
  4. every dict that holds a non-integer number states `n_developers` >= 5, itself or in the
     nearest enclosing cell that states one;
  5. every developer count is >= 5, and so is the group (and its complement) behind a share of
     developers;
  6. a suppressed cell carries no numbers and has no published sibling metric, because the hidden
     cell could be recovered by subtraction;
  7. the P-10 overlap shares appear only as one median and one range over versions. q5_c2.json
     must have exactly the expected keys, so a per-version row fails there under any name; in
     the other files it fails under the P-10 key.

Duplicate keys and anything in the folder that is not a .json file fail too.

What it cannot see: what a plain number under an allowed key stands for, such as a count or a rate
driven by fewer than 5 developers. It does not replace reading the results.

Usage: python scripts/audit_results.py [--results RESULTS_DIR]
Exit code 0 only if every file passes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from common import ATTRIBUTION, DEFAULT_RESULTS, MIN_CELL, small

ALLOWED_KEYS = set(
    """
0 10 20 P-date P-label _meta all any attribution bar bar_pass bars bars_if_evaluable
best_qualifying_developers bootstrap boundaries by_metric by_metric_P-label by_type c2_entries
cache_churn_share churn cluster_ci confound confound_config_types_exploratory confound_scope
confound_swe confounded coverage coverage_0.90_0.98 coverage_all coverage_ci coverage_max
coverage_median coverage_min coverage_truth_post_mean detection detection_all detection_ci
detection_ge_0.80 detector_events dev_metric_without_valid_cut developer_streams
developer_streams_incl_solo developer_weeks draws draws_per_dev_metric
entered_by_ge30_developers events exploratory first fpr fpr_ci fpr_le_7.5pct fpr_max fpr_median
fpr_min inject_defined inject_estimable known_id_developers last log_tok_per_turn log_tpt
log_usd max max_developers_entering_one_version mcp mcp:swe mcp_first_use_exploratory mean
mean_ci median median_ci median_days median_days_ci median_n_req median_n_used meets_n min
min_cell min_devs min_sessions minor_series_sensitivity mode model model:swe model_mix_tvd
model_vs_parquet n_developer_transitions n_developers n_ge10 n_ge30_no_model_restriction
n_q1_transitions n_transitions other_transitions_median_t0_within_7d overall pass
pass_any_metric passing_metrics per_week persona_tvd placebo_defined placebo_estimable
placebo_trials_ge_500 placebo_undefined pooled_rate post_sessions_in_new_repo_share precision
precision_ci q2_fpr_le_7.5pct q2_q3 q2_trials_ge_500 q3_coverage_0.90_0.98 q3_detection_ge_0.80
qualifying qualifying_devs qualifying_histogram_bins_of_10 reason recall recall_ci repo repo_cfg
repo_cfg_plan repo_cfg_shuf repo_cfg_shuf_plan repo_mix_tvd repo_plan retries scope script
secondary_model_switch_same_version secondary_targets_ge30 secondary_targets_suppressed seed
seeds series series_with_ge30_qualifying sessions share share_dev_le_14d
share_devs_other_change_within_7d share_devs_other_change_within_7d_range
share_sessions_on_2_1_x skills skills_changes skills_sessions_with_skill solo_developers
solo_qualifying summary summary_median_over_transitions suppressed swe swe_all swe_known
target_model tp transitions transitions_ge10 transitions_observed treated_per_transition
treated_per_transition_max treated_per_transition_min trials truth_events turns version
version:swe versions_entered versions_seen with_other_within_3d
""".split()  # noqa: SIM905 - a word list is easier to review than 150 quoted strings
)
ALLOWED_STRINGS = {
    "script": r"(gather|q1|q1_c2|q2|q234_c2|q3|q4|q4_seeds|q5_c2)\.py",
    "attribution": re.escape(ATTRIBUTION),
    "seeds": r"0-29",
    "mode": r"repo|dev|repo_cfg|repo_cfg_shuf",
    "reason": rf"fewer than {MIN_CELL} developers",
    "scope": r"SWE-chat developers only",
    "confound_scope": r"all developer streams in the dataset \(rates use qualifying devs only\)",
    "first": r"\d{4}-\d{2}-\d{2}",
    "last": r"\d{4}-\d{2}-\d{2}",
    "model:swe": r"PASS|FAIL",
    "version:swe": r"PASS|FAIL",
    "mcp:swe": r"PASS|FAIL",
    "target_model": r"claude-[a-z]+-\d(-\d)?",
    "passing_metrics": r"log_tok_per_turn|retries|cache_churn_share|turns|log_usd",
}
LIST_KEYS = {"passing_metrics", "secondary_model_switch_same_version"}
PAIR_KEY = re.compile(r"(_ci|_range)$")
DEV_COUNT_KEY = re.compile(r"^(n_developers|known_id_developers|qualifying_devs)$")
DEV_SHARE_KEY = re.compile(r"^share_dev_")
SIBLING_KEY = re.compile(r"^(by_metric.*|by_type|q2_q3)$")
P10_FILE = "q5_c2.json"
P10_SHARE = "share_devs_other_change_within_7d"
# The only place the P-10 shares may appear, key for key. Every value is one plain number over all
# versions, except the summary (medians, one number each) and the range (a [min, max] pair).
P10_CELL = {
    "n_transitions",
    "n_developer_transitions",
    "treated_per_transition_min",
    "treated_per_transition_max",
    "n_developers",
    "summary_median_over_transitions",
    f"{P10_SHARE}_range",
}
P10_TOP = {
    "_meta",
    "transitions_ge10",
    "secondary_model_switch_same_version",
    "secondary_targets_suppressed",
    "secondary_targets_ge30",
}
P10_META = {"script", "seed", "attribution", "min_cell"}
P10_SWITCH = {"target_model", "qualifying_devs"}
P10_SUMMARY = {
    "model_mix_tvd",
    "repo_mix_tvd",
    "post_sessions_in_new_repo_share",
    "persona_tvd",
    P10_SHARE,
    "other_transitions_median_t0_within_7d",
}


def number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def walk(node: object, where: str, inherited: int | None, errors: list[str], key: str = "") -> None:
    """Recursively check one JSON node."""
    if isinstance(node, dict):
        if node.get("suppressed") is True:
            if extra := set(node) - {"suppressed", "reason"}:
                errors.append(f"{where}: suppressed cell carries {len(extra)} other keys")
            return
        n_dev = node.get("n_developers", inherited)
        ok = isinstance(n_dev, int) and n_dev >= MIN_CELL
        if not ok and any(
            isinstance(x, float) for v in node.values() for x in (v if isinstance(v, list) else [v])
        ):
            errors.append(f"{where}: numbers without a >={MIN_CELL}-developer cell ({n_dev})")
        if SIBLING_KEY.match(key) and any(
            isinstance(v, dict) and v.get("suppressed") for v in node.values()
        ):
            errors.append(f"{where}: a hidden metric can be recovered from its siblings")
        for k, v in node.items():
            if k not in ALLOWED_KEYS:
                errors.append(f"{where}: key not in the allowlist: {k[:20]!r}")
            if DEV_COUNT_KEY.match(k) and (not isinstance(v, int) or v < MIN_CELL):
                errors.append(f"{where}.{k}: developer count {v} below {MIN_CELL}")
            if DEV_SHARE_KEY.match(k) and number(v) and ok:
                group = round(v * n_dev)
                if small(group) or small(n_dev - group):
                    errors.append(f"{where}.{k}: share describes fewer than {MIN_CELL} developers")
            walk(v, f"{where}.{k}", n_dev if isinstance(n_dev, int) else None, errors, k)
    elif isinstance(node, list):
        pair = PAIR_KEY.search(key) and len(node) == 2 and all(number(x) for x in node)
        if key not in LIST_KEYS and not pair:
            errors.append(f"{where}: unexpected list")
        for i, v in enumerate(node):
            walk(v, f"{where}[{i}]", inherited, errors, key)
    elif isinstance(node, str) and not (
        key in ALLOWED_STRINGS and re.fullmatch(ALLOWED_STRINGS[key], node)
    ):
        errors.append(f"{where}: string not in the allowlist: {node[:20]!r}")


def count_key(node: object, prefix: str) -> int:
    """How many times a key starting with `prefix` occurs anywhere in a JSON node."""
    if isinstance(node, dict):
        return sum(k.startswith(prefix) + count_key(v, prefix) for k, v in node.items())
    return sum(count_key(v, prefix) for v in node) if isinstance(node, list) else 0


def audit_p10(data: dict, name: str) -> list[str]:
    """Errors if the P-10 shares are anything but one median and one range over versions."""
    found = count_key(data, P10_SHARE)
    if name != P10_FILE:
        return [f"{name}: P-10 shares belong in {P10_FILE} only"] if found else []
    cell = data.get("transitions_ge10")
    summary = cell.get("summary_median_over_transitions") if isinstance(cell, dict) else None
    if not isinstance(summary, dict) or set(cell) != P10_CELL or set(summary) != P10_SUMMARY:
        return [f"{name}: the P-10 cell does not have exactly the expected keys"]
    switches = data.get("secondary_model_switch_same_version")
    if (
        set(data) != P10_TOP
        or not isinstance(switches, list)
        or any(not isinstance(r, dict) or set(r) != P10_SWITCH for r in switches)
        or not isinstance(data["_meta"], dict)
        or set(data["_meta"]) != P10_META
        or any(
            isinstance(v, (dict, list))
            for d in (data["_meta"], *switches, {k: data[k] for k in P10_TOP if "targets" in k})
            for v in d.values()
        )
    ):
        return [f"{name}: something other than the expected keys surrounds the P-10 cell"]
    lo_hi = cell[f"{P10_SHARE}_range"]
    singles = [v for v in cell.values() if v is not summary and v is not lo_hi]
    errors = []
    if not isinstance(lo_hi, list) or len(lo_hi) != 2:
        errors.append(f"{name}: the P-10 range is not a [min, max] pair")
    elif not all(map(number, [*singles, *summary.values(), *lo_hi])):
        errors.append(f"{name}: a P-10 value is not one plain number over all versions")
    if found != 2:
        errors.append(f"{name}: P-10 shares outside their one median and one range")
    return errors


def no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    """json.loads keeps only the last of two equal keys, so a duplicate would hide its content."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate key")
    return out


def audit(path: Path) -> list[str]:
    """Errors found in one results file."""
    errors: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    except ValueError as e:
        return [f"{path.name}: not readable as plain JSON ({type(e).__name__})"]
    meta = data.get("_meta") if isinstance(data, dict) else None
    if not isinstance(meta, dict) or not {"script", "attribution"} <= set(meta):
        errors.append("missing _meta (script, attribution)")
    walk(data, path.name, None, errors)
    if isinstance(data, dict):
        errors += audit_p10(data, path.name)
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", default=str(DEFAULT_RESULTS))
    args = ap.parse_args()
    files = sorted(Path(args.results).glob("*.json"))
    if not files:
        print("FAIL: no results/*.json found")
        return 1
    bad = 0
    for p in sorted(set(Path(args.results).iterdir()) - set(files)):
        print(f"FAIL {p.name}: not a results JSON file")
        bad += 1
    for p in files:
        errs = audit(p)
        print(("FAIL " if errs else "ok   ") + p.name)
        for e in errs:
            print("   ", e)
        bad += bool(errs)
    print(f"{len(files)} files, {bad} failing")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
