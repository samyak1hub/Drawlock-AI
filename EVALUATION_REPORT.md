# DrawLock AI evaluation report

DrawLock AI combines pre-match forecasts, constrained scheduling, independent
verification and a cited rule assistant. Its strongest demonstrated contribution
is a working, reviewable tournament workflow with reproducible evaluations.
Experiments show modest duration gains and no established historical advantage
from winner-weighted feeder ordering.

## System and methods

A logistic regression model converts the pre-match Elo difference into a first-team
win probability. Ratings are discipline-specific and frozen before each match
day. The duration model uses discipline, round and absolute Elo difference to
predict median and P80 duration. A calibration correction adjusts P80 estimates.
Scheduling rounds the allowance up to integer minutes.

OR-Tools CP-SAT assigns courts and start times subject to player rest, court
closures, prior finishes and fixed matches. Repair prioritizes fewer changed
matches before earlier completion. A separate verifier checks returned schedules.
The guarantees apply to the supplied policy, participants and duration estimates.
Real overruns require updated information and a new check.

The LangGraph agent interprets requests using local Ollama qwen3:8b. It proposes
changes for approval. Rule retrieval uses page-level TF-IDF and shorter excerpts
for model answer selection. Returned quotes must match their full source page.
Exact quotation proves provenance but alone does not prove relevance.

## Data and forecast evaluation

The duration dataset contains 2,977 matched timed records. Training uses 1,590
records, calibration 432, validation evaluation 415 and reserved test evaluation
540. The saved calibration editions are from 2023 and validation evaluation
editions from 2024. Timed test results span four 2025 editions. The limited source
coverage constrains generalization. The winner model was tested on 10,424 matches
from the chronological test partition, which includes 2025 and 2026 records.

| Metric | Trained model | Baseline |
|---|---:|---:|
| Winner log loss | 0.5564 | 0.5598 raw Elo |
| Winner Brier score | 0.1886 | 0.1904 raw Elo |
| Median duration MAE | 11.76 min | 11.95 min |
| P80 pinball loss | 4.750 | 4.856 |
| P80 observed coverage | 82.8% | 80.9% |

The duration baseline uses training-only discipline medians and P80 values.
Discipline-level results show uneven benefits. Men's singles and men's doubles
winner log loss is lower for raw Elo than for the trained winner model. Duration
coverage ranges from 87/112 in women's singles to 94/109 in women's doubles.
See [discipline_results.json](discipline_results.json) and
[historical_results.json](historical_results.json).

## Scheduling experiments

The duration replay used 540 holdout matches in 77 independent simulated sessions,
with two courts and 60 minutes of rest. Historical records supply actual durations.
These sessions are artificial subdivisions of tournament records and do not
recreate actual venue schedules.

| Allowance policy | Late starts | Total start delay | Reserved match minutes |
|---|---:|---:|---:|
| Discipline P80 | 87 | 1,095 min | 32,798 |
| Discipline P80 plus two minutes | 78 | 883 min | 33,878 |
| Model median | 228 | 5,079 min | 23,414 |
| Model P80 | 78 | 853 min | 33,764 |

The model reduces total delay by 22.1% relative to the original baseline and by
3.4% relative to the adjusted baseline. The adjusted baseline ties its late-start
count. The two-minute adjustment was an exploratory sensitivity check after
observing the model's additional reserved time. These comparisons do not establish
statistical significance. See [delay_results.json](delay_results.json).

Winner weighting was compared with uniform probabilities on identical fixtures
from 59 historical editions. Fifteen had potential shared-player conflicts.
Weighting changed opening starts in eight. Finals publication was earlier in
zero, equal in 55 and later in four. Most replays used predicted durations as
both planned and elapsed times. The four editions with measured times had no
eligible player conflicts and tied. A real scheduling advantage from winner
weighting remains unproven. See [winner_impact.json](winner_impact.json).

The duration-aware policy divides expected conflict-edge reduction by predicted
minutes. On 50 seeded synthetic fixtures its mean publication time was 140.3
minutes, compared with 140.5 weighted, 140.8 uniform, 142.9 bracket and 146.4
degree. Its frozen draft was invalidated by overruns in 29/50 cases, compared
with 27/50 for uniform. Uniform remains the new-draw default.
See [benchmark_risk_results.json](benchmark_risk_results.json).

## Retrieval and agent evaluation

The 40-question development set retrieves the annotated page first in 33/40
queries and within three pages in 37/40. A later set of 20 questions scores
15/20 first and 19/20 within three. Focused excerpts contain the annotated
answer phrase in 16/20. Both sets were authored in this project against the same
rulebook. They measure page retrieval and evidence presence, not live answer
accuracy. See [rag_holdout_results.json](rag_holdout_results.json).

Forty fixed model decisions pass routing, repair and guard checks. They do not
measure natural-language interpretation. Eight live development prompts have
passing latest responses across separate runs and retests. Two additional live
cases initially failed with an unrelated quote and an invented court closure.
Those failures and subsequent results remain recorded. The small set guided
changes and cannot support an independent accuracy claim. Local CPU responses
can take several minutes.

## Operational readiness and limitations

The latest recorded full suite passed 115 tests. App tests cover forecast review,
approval, storage restoration, repair and stale-state protection. The system
supports known-participant forecasts and completed-round advancement with byes.
Partial-round forecasts and repairs remain exploratory previews using explicitly
projected finish times. They cannot be exported or approved as final schedules.

SQLite snapshots and JSON export and restore support one organizer. Shared user
accounts, managed backup and production deployment are unfinished. Data, source
PDF, trained artifact and Ollama files remain local and excluded from Git.
A fresh clone requires these resources and the pinned dependencies.

The next evaluation priority is independent natural-language testing with
semantic answer review, followed by more measured brackets containing player
conflicts. A live tournament trial would test workflow usefulness and forecast
reliability under actual delays.

## Stronger duration baselines

`duration_comparison.json` evaluates the same 540 held-out records against
training-only discipline-plus-round estimates. The baseline median MAE is
11.572 minutes, lower than the model's 11.763. Model P80 pinball loss is
4.750 versus 4.888, coverage is 447/540 versus 424/540, and mean allowance
is 62.054 versus 59.433 minutes. A two-minute addition to the stronger baseline
raises coverage to 441/540 with 61.433 minutes mean allowance. Neither method
dominates all metrics. The model uses its previously frozen calibration
partition; empirical baselines here use training rows alone. This adds a
comparison on reused evidence, not a new independent holdout. Per-edition
results are descriptive and span only four editions. No scheduling or
statistical-significance claim follows from these duration metrics.

## Stronger baseline scheduling replay

The unchanged 540-match chronological holdout was replayed in 77 simulated
two-court sessions with six allowance policies. Every initial and replayed
schedule was independently verified. Training-only discipline-plus-round P80
produced 85 late starts, 1157 delay minutes and 32,129 reserved match-minutes.
Adding two minutes produced 78 late starts, 949 delay minutes and 33,209
reserved match-minutes. Model P80 produced 78 late starts, 853 delay minutes
and 33,764 reserved match-minutes. Thus the model's 96 fewer delay minutes
versus the stronger padded baseline cost 555 additional reserved match-minutes.

`delay_results.json` includes per-edition totals and paired session counts.
Methods may produce different court assignments and orderings, so this assesses
the complete forecast-plus-scheduler policy, not only forecast errors. Finish
time totals sum separate sessions and are not one tournament's completion time.
Sessions share only four editions and are not independent trials. These are
reused historical durations in simulated sessions, not real venue observations
or a statistical-significance or causal scheduling claim. The evaluation tab
provides both the duration comparison and this scheduling replay for download.

## Resumed live-model workflow

The original four smoke prompts were rerun against the existing local qwen3:8b
installation after restarting its service. All four passed: scheduling, repair
with fixed started-match start/court and required rest, a source-quoted scoring
answer, and abstention on an unsupported question. The exact responses, checks,
completion time and Ollama version are in live_resume_results.json. The rule
answer also passed the UI display-field validator. This is a repeat of the same
development cases, not an expansion of independent live evaluation. Initial
extra-case failures and their later targeted retests remain separately visible.
