# Phase C feasibility: pre-registered operational definitions (written 2026-12-20, before any bar measurement)

*Published copy. Edits to the private original: `[private]` replaces private paths, file names and one description of private data; "G1" replaces the initials of the one developer; and "instructions file" replaces the file name of the Markdown instructions file that Claude Code loads from a repository. No definition, bar, threshold or date was changed.*

The spec ([private]) fixes the questions, bars and decision rule. This file fixes the operational choices the spec leaves open. It was written after a field inventory (record types and counts only) and before computing any Q1–Q4 number. Any later change is listed in the [private] feasibility report, with its reason and both results.

## Data units
- **G1 (one developer):** [private]. Transcripts, paths and exclusions are not published. This repo reproduces the SWE-chat side only.
- **SWE-chat v2:** `transcripts*/*.jsonl`. Developer = `sessions.parquet.user_id`, joined on the transcript file stem as [private] does. Files with no `user_id` are their own developer.
- **Main chain only** for metrics: `isSidechain` false, and subagent files are excluded.
- **Session** (both datasets): a maximal run of main-chain records from one transcript file with no gap over **60 min** between consecutive timestamps. This handles G1's long resumed sessions, and the same rule is applied to SWE-chat. Sessions with fewer than 1 assistant message carrying usage are dropped.
- **Task type:** the session's repository. G1: the project folder. SWE-chat: `repo_id`. Within-developer, within-task-type variance is the residual variance after removing (developer × repo) means.

## Per-session state (what a detector sees)
- **Model:** the most frequent `message.model` over main-chain assistant records, excluding `<synthetic>`.
- **Version:** the most frequent `version` over main-chain records.
- **MCP set (used):** the set of `<server>` in `mcp__<server>__*` tool_use names over all records, subagents included.
- **MCP set (configured, G1 only):** the union of `mcp__<server>__` names in `attachment` records of types `deferred_tools_record` / `mcp_instructions_delta`. Where none is present, it is unknown.
  - *Amendment A1 (2026-12-20, after a keys-only shape probe, before any measurement):* `mcp_instructions_delta` carries `addedNames`/`removedNames` and exists in **both** datasets. Configured set per session = names added minus names removed in that session's delta records, union the `mcp__<server>__` prefixes in `deferred_tools_record` entries (G1). A session with no such record has configured set **unknown** and is skipped as a ground-truth point (both neighbours must be known). MCP ground truth is therefore evaluable on SWE-chat too, where records exist.
- **Loaded instructions (G1, secondary truth):** `attachment.type == "instructions"` lists `files[{path, content}]`. Per session, the sha256 of each instructions file's content. A content-hash change between consecutive sessions in the same repo is a **secondary** instructions file ground truth (reported; the bar stays on git per the spec).
- **Skills:** the set of `input.skill` of `Skill` tool_use calls.
- **First-turn cache write:** `usage.cache_creation_input_tokens` of the first main-chain assistant record of the session.
- **Hooks marker set:** the set of `(hookEvent, command)` (or `hookName` where command is absent) from `hook_success`, `async_hook_response`, `progress` `hook_progress` (`data`), and `stop_hook_summary.hookInfos[].command`.

## Q1: detectors and ground truth
A **change event** is a state difference between consecutive sessions of the same developer, ordered by start time. It is dated at the later session's start.

| Type | Detector (product-feasible, cheap) | Ground truth | Metric |
|---|---|---|---|
| Model | per-session state from the **first** main-chain assistant record only | per-session mode over all records (above); for SWE-chat also `sessions.parquet.model` | precision, recall |
| Version | `version` of the **first** record of the session | session mode; SWE-chat also `parquet.cli_version` | precision, recall |
| MCP | change in the **used** set | change in the **configured** set (A1; both datasets, where both neighbours are known) | precision, recall |
| Instructions file | (a) git commits touching the instructions file / `.claude/` in the session's repo between the two sessions; (b) proxy: first-turn cache-write jump ≥ 5% **and** ≥ 1,000 tokens | git log of the session's repo (`git log --format=%ct -- <instructions file> .claude`) | recall of (a) and of (b) vs git; precision of (b) |
| Skills | change in the Skill-call set | none independent | evaluable: no (reported) |
| Settings/hooks | change in the hook-marker set | git history of `.claude/settings*.json` where tracked | recall/precision where git exists; else not evaluable |

- An event matches ground truth if the same developer has a ground-truth event at the same session boundary.
- For the instructions file, a match means a git commit falls between the previous session's end and this session's start.
- A repo "with git history" is one where the session cwd resolves to a local checkout that still exists, with at least 1 commit to the instructions file or `.claude/`. G1 only; SWE-chat has no repos.
- **Bars (spec):** precision ≥ 0.95 for model, version and MCP; recall ≥ 0.80 for the instructions file in repos with git history.
- **Pre-registered for the instructions file:** the bar is judged on detector **(a)**, the git-history detector the spec names. The proxy (b) is reported, but no bar is applied to it.
- Wilson 95% CIs. A type with fewer than 10 ground-truth events is reported as "insufficient n", not PASS.
- *Amendment A2 (2026-12-20, before any Q1 number was computed; no threshold changed):* the instructions-file row above is circular. Detector (a) and its ground truth are the same git log, so recall would be 1.0 by construction and the bar would test nothing. The spec allows ground truth from "the transcript fields themselves", and G1 transcripts have one: the `instructions` attachment, which carries the content of every instructions file that Claude Code loaded.
  - **Instructions-file ground truth (bar):** between consecutive G1 sessions in the same repo, the content hash of a *project* instructions file changes. A project instructions file is a file with that name inside the session's working tree, not under [private]. Both sessions must carry an instructions record.
  - **Detector (a), on which the bar is judged:** a commit touching the instructions-file path in that repo, on any branch (`git log --all`), dated between the previous session's start and this session's start.
  - **Detector (b), the proxy:** reported against the same truth.
  - **Recall ≥ 0.80** is judged in repos with git history, meaning at least one commit ever touched the instructions-file path.
  - The global `~/.claude` instructions file is reported separately. It is never in "the session's repo", so git cannot see it. That is a product limit, which is reported and not hidden.
  - The circular git-vs-git figure is not reported as a result.

## Q2
- **G1:** events per week by type, from Q1's detector events over the covered weeks.
- **SWE-chat:** per-developer events per week for developers with ≥ 2 sessions spanning ≥ 7 days. Report the median and mean, with a developer-cluster bootstrap CI (2,000 resamples, seed 42).
- **Confound share:** the share of events with another event of any type from the same developer within ±3 days.

## Q3: metrics per session (main chain)
1. **Tokens per turn (log):** log of (input + output + cache_creation + cache_read tokens over assistant records / number of assistant records).
2. **Failed-retry events:** count of tool_use calls whose tool_result has `is_error: true` and whose next tool_use in the session has the same tool name.
3. **Cache-churn $ share:** cache_creation $ / total $, priced with tracegauge 0.17.2's price table for the session's model. Sessions with unpriced models are dropped from $ metrics.
4. **Turns per session:** the number of user prompts (main-chain user records whose content is not only tool_result).
5. **API-equivalent $ per session (log):** log of the total $ (same pricing).

Estimator per metric:
- Metrics 1 and 5 are already logs: difference in means.
- Metrics 2 and 4 are counts: log ratio of means.
- Metric 3 is a share: log ratio of means.
- The 20% effect is δ = ln(1.2) on that scale.
- The CI is a percentile bootstrap that resamples sessions within each arm (2,000 resamples, seed 42).

Sessions needed per arm:
- Formula: n = ⌈2·(z₀.₉₇₅+z₀.₈)²·σ²/δ²⌉.
- For difference-in-means metrics, σ² is the within-(developer × repo) residual variance of the metric.
- For ratio metrics, σ² is the within-(developer × repo) residual variance of x/mean(x), the delta-method CV².
- Computed per developer, for qualifying developers: SWE-chat developers with ≥ 20 sessions, and G1.

Days to verdict:
- days = n / (that developer's sessions per day over their active span). The before arm is assumed available from history.
- **Bar (spec):** for at least one metric, the median qualifying developer has days ≤ 14.

## Q4
**Streams:** each qualifying developer's session sequence for one metric. Placebo windows are drawn only where the developer has no Q1 detector event of any type within the n sessions before or after the date.

**Placebo:**
- Pick a uniform random cut between sessions; before arm = the n sessions before it, after arm = the n after it.
- Use n = the developer's Q3 n for that metric, capped by availability (min 10 per arm).
- A trial is a false positive if the 95% CI excludes 0.
- ≥ 500 trials pooled over developers, metrics and repeats; seed 42.
- **Bar:** FPR ≤ 5% (±2.5 pp tolerance: pass if FPR ≤ 7.5%).

**Injection:**
- Same draws, with the after arm multiplied by 1.2 (log metrics: + ln 1.2).
- Detection = the CI excludes 0 in the injected direction.
- **Bars:**
  - detection ≥ 0.80 over trials whose n meets the Q3 requirement (n_avail ≥ n_req);
  - coverage of the true effect ln 1.2, i.e. CI contains ln 1.2 + the placebo-free drift, which is taken as 0 (the truth is the injected effect), between 0.90 and 0.98.

**Confounds:** flagged in output, never adjusted.

## Amendment A3 (2026-12-20)
Recorded before any Q2, Q3 or Q4 number was computed. It resolves ambiguities only; no bar or threshold changes.
- **Developers with a null `user_id`:** SWE-chat files whose parquet `user_id` is null (5,591 parquet rows) are each treated as their own developer, `solo:<file>`.
  - Q2 counts them only if they meet the ≥2-sessions/≥7-day rule. Q3 counts them only if they have ≥20 sessions.
  - The report states how many qualify.
- **Q2 "another event":** any other detector event, of any type, by the same developer whose boundary time falls within ±3 days. A boundary's time is the next session's start. Events of different types at the same boundary count as "another event".
- **Q2 G1 types:** model, version, MCP (used set), skills, project instructions file (git detector (a), sessions with a resolved repo), and hooks (marker set). SWE-chat types: model, version, MCP and skills.
- **Q3 pooling:** the bar is judged on the pooled set of qualifying developers, meaning SWE-chat developers with ≥20 sessions plus G1. The SWE-chat-only median and G1's own value are also reported.
  - A developer's n for a metric needs ≥2 dev×repo groups with ≥2 sessions, or one group with ≥3. Otherwise the metric is not evaluable for that developer.
- **Q4 streams:** the spec's "within a developer and task type" governs, so the before and after arms come from one dev×repo stream, ordered by start.
  - Placebo exclusion still looks at the developer's detector events across all repos.
  - A whole-developer-stream variant (ignoring repo) is reported as a sensitivity analysis only. No bar is applied to it.
- **Q4 trials:**
  - For each (qualifying developer, metric), draw 10 placebo cuts uniformly, with replacement, from that developer's valid cuts over all its repo streams; seed 42.
  - A valid cut has n_used = min(n_req, sessions before, sessions after) ≥ 10, and no detector event within n_used sessions either side.
  - Each injection trial reuses its placebo draw.
- **Q4 undefined estimates:** a ratio estimator with a zero arm mean, in the data or in more than 5% of the bootstrap resamples, is "undefined". Undefined trials are excluded and counted.
- **Q4 coverage:** computed over all defined injection trials. It is also reported over the n_avail ≥ n_req subset.
- **Q3/Q4 metric 3 (cache-churn share):** sessions whose total $ is 0 are dropped.

## Verdict
By the spec's fixed decision rule, with no bar relaxed.
