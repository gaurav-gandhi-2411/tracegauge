# Can a before/after comparison tell you whether a Claude Code change worked?

Two feasibility studies from December 2026, both negative. This folder has the analysis plans, the scripts and the aggregate results for the part that uses public data ([SWE-chat v2](https://huggingface.co/datasets/SALT-NLP/SWE-chat)).

| Study | Question | Result |
|---|---|---|
| 1 ([plan](methods/METHODS_C.md)) | Can one developer compare their own sessions before and after a change? | **No.** The wait is too long, and the test raises false alarms. |
| 2 ([plan](methods/METHODS_C2.md)) | Can many developers be pooled around the same Claude Code release? | **No.** Too few developers per version. |

The bars were written down in private, timestamped files before any result was computed. Amendments are dated, and no threshold was changed. The code departed from the plan in at least three places, described under "Departures from the plan". There was no public registration. [METHODS_C.md](methods/METHODS_C.md) and [METHODS_C2.md](methods/METHODS_C2.md) are redacted copies of those files: private paths, names and one description of private data were removed and a "published copy" note was added, but no bar, threshold or date was changed.

A "change" here is a detected difference between two consecutive sessions of a developer: Claude Code version, model, MCP servers *used*, or skills *used*. The last two are usage, not configuration. Nothing here is a causal effect of any version or model.

## The bars

| Study | Bar | Outcome |
|---|---|---|
| 1 | Change detectors reach precision ≥ 0.95 | Version passes; model and MCP fail |
| 1 | Edits to the project `CLAUDE.md` are found with recall ≥ 0.80 | Passes (13 of 14), on one developer's private data |
| 1 | For at least one metric, the median developer needs ≤ 14 days | Fails (best metric: about 77 days) |
| 1 | Placebo false-positive rate ≤ 5% (pass if ≤ 7.5%) on ≥ 500 trials, and interval coverage of 90–98% | Fails |
| 1 | A planted 20% change is detected in ≥ 80% of trials that reach the planned sample size | Not reported here: fewer than 5 developers reached that size |
| 2 | ≥ 5 versions with ≥ 30 qualifying developers each | Fails (0 versions) |
| 2 | Placebo, detection and smallest-detectable-effect bars | Not evaluable, because no version passed the first bar; this counts as a failure |

## What you can and cannot reproduce here

The claim ids (P-01 and so on) are the study's own fact-sheet ids.

| Claim | Reproducible from this folder? |
|---|---|
| P-01 version changes per week, P-02 changes that come with others, P-07 detector precision, P-08 versions seen, P-09 developers per version, P-10 overlapping upgrades | **Yes**, from SWE-chat v2 |
| P-03 days to a verdict | **Yes for SWE-chat alone: 77.7 days.** The published 77 days also includes one private developer (see below) |
| P-04 placebo false alarms (36.1%), P-05 interval coverage (61.3%) | **Yes.** All 5 developers with valid trials are in SWE-chat |
| P-11 pooled detection (exploratory) | **Yes, within random noise:** 15.0% here, 15.3% in the study's own run (see below) |
| P-04b the shuffled-order follow-up (exploratory) | **In direction, not to the digit.** The shuffled figure depends on the random draw (see below) |
| P-01 "about 6 times a week" and P-06 detecting edits to the project `CLAUDE.md` | **No.** They come only from one developer's private transcripts, which are not published |

**Why 77.7 here and 77 in the post.** The study pooled 152 SWE-chat developers with one private developer. The median over all 153 is 77.3 days (95% interval 55–107). Without the private developer it is 77.7 days (55–107). The conclusion is the same.

**Why the shuffled figure moves.** Shuffling the order of the same sessions lowers the false-alarm rate, which points to drift over time. How far it falls depends on the shuffle: over 30 seeds the median is 7.5%, with a range of 4.5% to 13.0%. In original order it is 20.1%, with a range of 18.4% to 21.3%. With seed 42 this folder gives 21.8% and 5.4%. The study's own run gave 21.8% and 10.0% with the same seed, because it also loaded the private developer's sessions and so drew different random numbers. Use the ranges, not a single run.

**Departures from the plan.** An independent check found three. It did not compare every line of the plans with the code.

*Sessions per side (study 1).* The plan wants at least 10 sessions on each side of a fake change. The study's code checked that 10 were *available*, but then used only as many as its sample-size formula asked for, sometimes a single session. These scripts keep that behaviour so that the published figures reproduce. Following the plan's rule changes little (medians over 30 seeds):

| | As run | At least 10 per side |
|---|---|---|
| P-04 false alarms | 37.0% | 37.7% |
| P-05 coverage | 60.9% | 59.5% |
| P-04b false alarms, original order | 20.1% | 20.4% |
| P-04b false alarms, shuffled | 7.5% | 7.7% |

*Fake upgrade dates (study 2, P-11).* The plan says the real upgrade dates are permuted among the fake upgraders. The code draws them with replacement. With permuted dates, detection is 15.4% instead of 15.0%, and the placebo false-positive rate is 14.0% instead of 12.9%.

*Subagents (study 1).* The plan counts MCP servers used by subagents. The code skips subagent records. In this dataset those records contain no MCP calls, so no number changes.

**Why P-11 is 15.0% here and 15.3% in the study.** The study's script ordered developers by a hash made with a private random salt, and that order decides which random draw each developer gets. The published script uses the order of appearance instead, so that anyone gets the same numbers. The difference is well inside the 95% interval (13.9% to 16.0%).

## Setup

You need Python 3.12 and a local copy of SWE-chat v2 (about 25 GB; the study used dataset revision `202b071f18e03c79df5a7287565ce2ebc5ee7756`). The folder must contain `sessions.parquet`, `transcripts/` and `transcripts1/`.

Run from `research/did-it-work/`:

```
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt     # Windows: .venv\Scripts\python
```

In the commands below, `python` is that environment's Python, `SWECHAT` is your dataset folder and `WORK` is an empty folder **outside** this repository.

The scripts read only the paths you pass in, plus this repository's `tracegauge/data/prices.json`. They stop if that price table is not the one the study used. `WORK` will hold per-session rows with hashed ids: keep it private.

## Run the pipeline

```
python scripts/extract.py  --swechat SWECHAT --work WORK      # reads 25 GB; took 17 minutes
python scripts/q1.py       --swechat SWECHAT --work WORK
python scripts/q2.py       --work WORK
python scripts/q3.py       --work WORK
python scripts/q4.py repo          --work WORK                # after q3.py
python scripts/q4.py repo_cfg      --work WORK
python scripts/q4.py repo_cfg_shuf --work WORK
python scripts/q4_seeds.py --work WORK                        # after q3.py; 4 processes, about 2 minutes
python scripts/gather.py   --work WORK
python scripts/q1_c2.py    --work WORK
python scripts/q5_c2.py    --swechat SWECHAT --work WORK
python scripts/q234_c2.py 10 60 --work WORK                   # takes about 10 minutes
python scripts/audit_results.py                               # checks results/ holds aggregates only
```

This rewrites the JSON files in `results/`. The committed files came from these commands, so `git diff results/` should be empty. Every random step uses **seed 42**, fixed in the scripts. `extract.py` hashes ids with a new random salt on each run, which does not affect any result.

The scripts need the dataset, so the repository's tests and CI do not run them.

## Check each claim

`claims.py` prints the numbers behind a claim from `results/`. It needs no dataset if you use the committed results.

| Claim | Command | Expected output (seed 42 where a random step is involved) |
|---|---|---|
| P-01 | `python scripts/claims.py P-01` | median 0.8735 version changes per week, CI [0.8095, 1.0081], mean 1.47; 267 developers, 2155.4 developer-weeks |
| P-02 | `python scripts/claims.py P-02` | share 0.9525, CI [0.9401, 0.9619]; 10915 changes, 890 developer streams; version and model only: 0.8863 of 4416 |
| P-03 | `python scripts/claims.py P-03` | median 77.69 days, CI [55.4, 107.4]; 99 sessions per arm; 152 developers; other metrics 110.5 to 1227.9 days |
| P-04 | `python scripts/claims.py P-04` | false-positive rate 0.3609, CI [0.3016, 0.4248]; 230 trials, 5 developers; median over seeds 0-29: 0.3696 as run, 0.3773 with at least 10 per arm |
| P-04b | `python scripts/claims.py P-04b` | same order 0.2180 (812 trials); shuffled 0.0537 (838 trials); 17 developers; medians over seeds 0-29: 0.2006 and 0.0752 as run, 0.2037 and 0.0766 with at least 10 per arm |
| P-05 | `python scripts/claims.py P-05` | coverage 0.6130, CI [0.5487, 0.6736]; 230 trials, 5 developers; median over seeds 0-29: 0.6087 as run, 0.5955 with at least 10 per arm |
| P-07 | `python scripts/claims.py P-07` | precision 0.9735, CI [0.9671, 0.9787]; 2978 detected version changes; the model detector gets 0.9214 and fails its 0.95 bar |
| P-08 | `python scripts/claims.py P-08` | 210 versions (209 among developers with a user id); 99.65% of those developers' sessions on 2.1.x; 2026-01-15 to 2026-09-04 |
| P-09 | `python scripts/claims.py P-09` | 198 versions entered by some developer; 6 by 30 or more (maximum 39); 0 with 30 or more qualifying developers, best 20 |
| P-10 | `python scripts/claims.py P-10` | median 0.923, range [0.733, 1.000]; 15 versions, 201 developer-transitions |
| P-11 | `python scripts/claims.py P-11` | detection 0.1496, CI [0.1394, 0.1603], 4500 trials, 15 versions, median 13 developers per version; by metric: cache-creation share 0.3467, tokens per message 0.2778, cost 0.0533, turns 0.0389, retries 0.0311 |

Three cautions:
- **P-04 and P-05** rest on 230 trials from 5 developers. The plan asked for at least 500 trials. The intervals treat trials as independent; allowing for the 5 developers makes them wider.
- **P-11 is exploratory.** The planned test could not run. The five metrics differ a lot, so read the per-metric lines and not only the pooled figure.
- **P-02 counts changes in MCP servers and skills *used*.** With version and model changes only, the share is 88.6%.

## What is left out

- **Per-version effect estimates.** The scripts compute them in memory and never write them. With this few developers and this much overlap they would not mean anything.
- **Smallest detectable effects for study 2.** The plan's formula overstates power when only about 13 developers per version are treated. The numbers go to `WORK` and are not published.
- **Any cell computed over fewer than 5 developers.** The scripts replace it with `"suppressed": true` or `null`. The labelled exceptions are two one-developer figures: 13 of 14 in the bars table, and "about 6 times a week" (P-01).
  - A share or rate *inside* a cell can still be driven by fewer than 5 developers. Examples are the P-10 shares, some per-metric rates in `q4_repo_cfg*.json` and `post_sessions_in_new_repo_share`.
  - The number of undefined placebo trials is `null` where 1 to 4 developers caused it, but you can work it out from the number of draws. It is a trial count and says nothing else about them.
- **Developer, session and repository ids, paths and transcript text.** `audit_results.py` fails on any key, text or file it does not expect. It cannot tell what a plain number under an expected key stands for, so it does not replace reading the results.

## Data and license

Contains information from [SALT-NLP/SWE-chat](https://huggingface.co/datasets/SALT-NLP/SWE-chat), which is made available under the [ODC Attribution License 1.0](https://opendatacommons.org/licenses/by/1-0/). Citation: Baumann et al., 2026, [arXiv:2604.20779](https://arxiv.org/abs/2604.20779).

The scripts are under this repository's [Apache-2.0 license](../../LICENSE). SWE-chat comes from volunteers and does not represent all Claude Code users.
