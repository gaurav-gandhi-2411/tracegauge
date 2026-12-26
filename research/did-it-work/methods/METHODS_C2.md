# Phase C2 methods (pre-registered 2026-12-20, before any bar quantity was computed)

*Published copy. `[private]` replaces private paths and file names, and "G1" replaces the initials of the one developer. No definition, bar, threshold or date was changed. The published scripts keep the salt in memory instead of a file.*

Spec: [private] (v1). Its bars and decision rule are fixed, and this document cannot change them. Any later amendment is dated and changes no threshold.

**What was looked at before this was written (non-bar facts only):**
- the parquet column list: there is no task-type field;
- known-id developers (496) and their sessions (13,012);
- the count and format of version strings: 209 distinct, all semver;
- the model-name list.

No transition counts, effects or variances were computed.

## Data
- **Sessions:** Phase C's SWE-chat v2 extraction, the per-session file written by `extract.py`.
  - Main-chain sessions, split on gaps over 60 minutes, de-duplicated by message id.
  - Prices come from tracegauge 0.17.2's table (sha256 prefix fcbf5ba8800b0eca).
  - The Q1 verifier's audit of the extractor applies; none of its findings affect version, model or the metrics.
- **Developers:** parquet `user_id` only. `solo:` files are excluded: their id is unknown.
- **Hashed ids:** developer and repo ids are replaced by `sha256(salt ‖ id)[:12]`, using a random salt in [private]. That file is local and never reported.
- **Version:** the session's modal `version` (Phase C: detection precision 0.973).
- **Model:** the session's modal main-chain model.
- **Task type:** there is no field. The proxy is the **repository**, so task type enters as developer × repo fixed effects. The parquet `user_persona` is a generated, outcome-adjacent label and is not used as a control; it is reported descriptively in Q5.
- **Cells:** any reported aggregate below 5 developers is suppressed.

## Metrics (per session; as in Phase C METHODS_C Q3)
1. **`log_tpt`:** log of tokens per assistant message (input + output + cache creation + cache read).
2. **`log_usd`:** log of the API-equivalent $. Sessions with unpriced models, or $0, are dropped.
3. **`churn`:** cache-creation $ divided by total $. Sessions with $0 are dropped.
4. **`retries`:** the count of failed tool calls retried with the same tool.
5. **`turns`:** user prompts per session.

- Metrics 1–2 are on the log scale; the effect is β, and the relative effect is e^β − 1.
- Metrics 3–5 are in levels; the relative effect is β / ȳ₀, where ȳ₀ is the mean of the treated developers' pre-window sessions. ȳ₀ is treated as fixed, so its CI is the CI of β divided by ȳ₀.
- **"20%"** means a relative effect of 0.20. For log metrics that is ln 1.2 on the β scale.

## Transitions and qualifying developers
- **Transition into version v (primary unit):** a developer's first session whose version is v, immediately preceded by a session on an earlier semver version. Call its start t0ᵢ.
  - Exact version strings are used: 2.1.34 is its own transition.
  - Coarser groupings, such as minor series, are reported as sensitivity only, with no bar.
- **Qualifying developer for v:**
  - ≥3 sessions in [t0ᵢ − 14 d, t0ᵢ) on versions < v (the pre-window);
  - **and** ≥3 sessions in [t0ᵢ, t0ᵢ + 14 d) on version v (the post-window; later versions are excluded);
  - **both** counted after the **same-model restriction**: keep only the window's sessions whose model equals the developer's modal model across the whole window. Ties break alphabetically.
  - A developer with several transitions into the same v uses the first.
- **Controls for v ("not yet treated"):** sessions of other known-id developers that fall in the transition's calendar span [min t0 − 14 d, max t0 + 14 d) and are on versions < v.
  - Only developers with ≥3 such sessions count.
  - The same-model restriction applies, using each control developer's modal model within the span.
  - Developers who are treated for v contribute their pre-window sessions only.

## Estimator: stacked two-way fixed-effects difference-in-differences, per transition and metric
- **Model:** yₛ = α₍dev×repo₎ + γ₍calendar week₎ + β·Dₛ + εₛ, where Dₛ = 1 for treated developers' post-window sessions and 0 otherwise.
  - Fitting: least squares via Frisch–Waugh. Demean by dev × repo, then partial out the demeaned ISO calendar-week dummies.
- **Inference:** a developer-cluster **wild cluster bootstrap-t**.
  - Unrestricted; Rademacher weights; B = 1,999; seed 42.
  - The t statistic uses CRV1 cluster-robust standard errors.
  - The 95% CI is β̂ ± q₀.₉₇₅(|t*|)·SE₍CRV1₎, the symmetric percentile-t.
- **Estimability:** a (transition, metric) is not estimable if D has zero variance after the fixed effects, or if there are fewer than 10 clusters.

## Q1: coverage (bar)
- For each transition v, count the qualifying developers.
- **Bar:** at least 5 transitions with ≥30 qualifying developers.
- Also reported, with no bar: the count without the same-model restriction, and minor-series groupings.

## Q2: validity, placebo (bar)
Placebo trials run on the transitions that pass Q1 (≥30 qualifying developers), known as the "Q1 transitions".

There are two placebo types; neither contains a real version change:
- **Fake date (P-date):**
  - Use only the treated developers' pre-window sessions (all on a version below v), plus the controls.
  - Draw a fake t0 uniformly from each treated developer's pre-window session starts, so that ≥1 session falls on each side.
  - D = 1 for the treated developer's pre-window sessions on or after the fake t0.
- **Fake label (P-label):**
  - Pick at random as many control developers as there are treated developers.
  - Give each a real t0ᵢ (permuted) that falls inside that control's own session span, so that ≥1 control session falls on each side.
  - Treat them as "treated", using their own sessions on versions < v. The real treated developers are removed from that trial.

Trial counts and the bar:
- Each trial is one (transition, metric, type) draw.
- There are 60 draws per (Q1 transition, metric, type), seed 42, which gives at least 600 trials when one transition qualifies.
- A trial is a false positive if its 95% CI excludes 0. A non-estimable trial is excluded and counted.
- **Bar:** at least 500 estimable trials, and FPR ≤ 5% (pass if FPR ≤ 7.5%, the spec's ±2.5 pp). It is reported overall and by type.
- **If no transition passes Q1,** Q2–Q4 are "not evaluable" (FAIL). An exploratory run on transitions with ≥10 developers is then reported, with no bar.

## Q3: validity, injection (bar)
- **At a real transition:** each P-label trial uses the real transitions' t0 timing and calendar structure, but on developers with no real change. Its true effect is therefore 0.
- **Planting:** the effect is planted on that trial's D = 1 sessions. Log metrics get +ln 1.2; level metrics are multiplied by 1.2. The truth is a relative effect of 0.20, which is ln 1.2 on the β scale for log metrics.
- The same planting is also applied to the P-date trials, and reported.

Bars, on the pooled set of injection trials over Q1 transitions:
- **Detection ≥ 0.80:** the CI lies entirely above 0.
- **Coverage between 0.90 and 0.98:** the CI contains the truth. For level metrics the truth is 0.20·ȳ₀ on the β scale, using that trial's ȳ₀.
- Both are judged on P-label injection, as primary. P-date injection is reported.

## Q4: usefulness, MDE (bar)
- For each Q1 transition and metric on the real data: MDE = (z₀.₉₇₅ + z₀.₈₀)·SE, where SE is the CRV1 standard error of β̂ and the z sum is 2.8016.
- The MDE is converted to a relative effect: e^MDE − 1 for log metrics, and MDE / ȳ₀ for level metrics.
- **Bar (primary reading):** at least one metric has a relative MDE ≤ 0.20 on ≥3 Q1 transitions.
- **Secondary reading, also reported:** ≥3 transitions each have some metric at ≤ 0.20. If the two readings disagree, both are shown, and the verdict uses the primary.

## Q5: confounds (report only)
For each Q1 transition, among treated developers, before the same-model restriction:
- **model-mix shift:** the total-variation distance between the pre- and post-window model distributions;
- **task-mix shift:**
  - the total-variation distance between the pre- and post-window repo distributions;
  - the share of post-window sessions in repos the developer did not use in the pre-window;
  - the persona-label distribution, descriptive only;
- **neighbouring transitions:**
  - the share of treated developers with another version change within ±7 days of t0;
  - the number of other Q1 transitions whose median t0 falls within 7 days.

## Secondary: model switches within one version (report only, no bar)
- **Event:** a developer's first session on model m, immediately preceded by a session on a different model, with both sessions on the **same version**.
- **Qualifying:** ≥3 sessions on each side within ±14 days, all on that version, pre-window on the previous model and post-window on m.
- Model switches are pooled by **target model** m.
- The same estimator is used. Controls are developers on the same version who use a different model in the span.
- Reported: counts, and estimates for targets with ≥30 qualifying developers.

## GO/NO-GO
By the spec's fixed rule: GO only if bars 1–4 all pass. If GO, the 5 largest |measured version effects| with CIs are reported privately.

## Run rules
- Sequential, Q1 to Q5.
- An independent verifier re-derives each bar.
- Thermal pauses every 100 bootstrap fits.
- No LLM calls, nothing leaves the machine, [private].
- G1 (one-developer) transcripts are not used in C2; SWE-chat only.
