See [TRIAL_READINESS.md](TRIAL_READINESS.md) for the supported demonstration and prerequisites for a supervised tournament trial.

See [EVALUATION_REPORT.md](EVALUATION_REPORT.md) for the consolidated findings and [DEMO_CHECKLIST.md](DEMO_CHECKLIST.md) for the demonstration workflow.

# DrawLock scheduling and duration prototype

Set up Python 3.12 with `python -m venv .venv` and install dependencies using `.venv/bin/pip install -r requirements.txt`. Run `.venv/bin/python scheduler.py example_schedule.json` for a verified schedule and `.venv/bin/python -m pytest -q` for checks.

The scheduler accepts a JSON problem with unique court IDs, a minute horizon, a rest period, optional notice and closures, prior player finishes, and known-participant matches. See `example_schedule.json` for its format and `scheduler.py` for optional fields. Times are integer minutes on one timeline and intervals are half-open. A feasible result passes `verifier.py` before it is returned. The solver reports its status and best bound. Unknown or infeasible problems have no schedule.

The scheduler handles known participants and estimated durations. Feeder selection and uncertain outcomes are handled by the workflow modules described below. Repair supports minimizing edits to a published schedule.

Run `.venv/bin/python train_duration.py` with `timed_matches.csv` present to rebuild the duration artifact and validation metrics. `predict_duration.predict_duration` accepts a pandas DataFrame with discipline, round and pre-match elo_gap. It returns P50 and calibrated P80 in minutes. Scores, winners and actual durations are not input features. The artifact is loaded with joblib and must come from a trusted source. Use ceiling when converting its predictions to scheduler minutes.

Training uses pre-2023 data, 2023 for calibration and 2024 for validation. The 2025 test partition remains reserved. Calibration is empirical and coverage can change under tournament dependence or distribution shift. Elo features assume results up to the previous day are available. The 21 selected elite tournament editions and data-matching process limit generalization. Confirm source rights and duration semantics before distribution or deployment.

## Feeder ranking and repair

`feeder.rank_feeders(feeders, finals)` ranks unresolved matches by expected immediate reduction in possible final conflicts. Provide each feeder's `side_a`, `side_b`, `probability_a`, and optional `winner` and `planned_duration`; finals map IDs to their two feeder IDs. The heuristic assumes the supplied fixed-bracket outcome combinations are admissible. It is a greedy ranking, not an optimal policy. Zero-probability outcomes remain in the robust conflict set.

`feeder.select_wave` applies the ranking to available courts and player availability. The caller provides each player's earliest eligible time and occupied players, assigns courts and validates the full timetable. Recompute rankings after actual results. See `tests/test_feeder.py` for examples.

For repair call `schedule(problem, published_schedule=entries, started_ids=ids)`. Published entries have `id`, `court`, `start`, and `end`. Started matches remain on their original court and start time. The solver prioritizes minimizing matches with changed start, court or end over makespan. Update an active started match’s duration to reflect its latest expected or actual end while retaining its published start and court. `OPTIMAL` certifies the combined objective, while `FEASIBLE` indicates a valid solution without an optimality certificate. Completed matches should be represented as prior finishes and removed from the active match list. Verify and approve any proposed change before publishing.

## Synthetic tournament replay

Run `.venv/bin/python benchmark.py --count 50 --seed 42 --output benchmark_results.json` to compare bracket order, overlap degree, uniform-probability edge reduction and probability-weighted edge reduction on the same generated outcomes and durations. The JSON includes per-fixture results, publication rates, validity after feeder overruns, a fixed synthetic cutoff and paired comparisons.

`workflow.simulate_event(fixture, scenario, policy)` simulates feeder starts and completions. Only finished match outcomes are exposed to the policy. Once all feeders have started, it can propose a finals schedule robust to remaining winner combinations using planned feeder durations. It checks the frozen proposal against actual feeder results and end times after all feeders finish. Overruns can invalidate the proposal. Finals are planned but are not played in this simulation. The returned final makespan is a planned quantity. A solver timeout remains unknown and does not certify infeasibility.

These fixtures are synthetic and use a limited conflict pattern. Outcome probabilities are inputs to the generator rather than predictions from a trained model. The comparison does not establish real tournament performance, forecast reliability, or general optimality. It omits early publication before every feeder starts, detailed court closures in the standard benchmark and final-match duration uncertainty. Real-world replay and an independently held-out evaluation remain necessary.

## Historical model evaluation and replay

Run `.venv/bin/python historical_replay.py` with the existing local match datasets and trained duration artifact. The command refits the previously validated logistic Elo model on the training partition, scores both models on their reserved test partitions, and writes `historical_results.json`. Both model configurations were fixed before scoring. Elo is updated with earlier match days, so this evaluation assumes those results are available when scheduling semifinals.

The replay includes disciplines with two timed semifinals and a timed final whose participants match the recorded winners. Each policy uses the same actual semifinal winners and durations, two simulated courts, 60 minutes of rest, and a 480-minute horizon. The trained duration model supplies rounded-up P80 feeder allowances. Finals use fixed training-set discipline P80 allowances across all policies. Observed semifinal outcomes and durations are available to the solver at simulated completion. The published plan is checked retrospectively against observed finishes. Actual finals and original venue operations are outside the replay.

## Rule lookup and LangGraph workflow

Download the BWF Laws of Badminton dated 26 April 2025 V5.0 from the official statutes page and save it as `rulebook.pdf` in this directory. The file is deliberately local. `rules_agent.agent.invoke` accepts an explicit action of `rule`, `schedule` or `repair`. Rule lookup uses page-level TF-IDF and returns source pages for inspection. Scheduling actions accept the same problem and published schedule as the scheduler. The structured LangGraph workflow routes and verifies explicit requests. The natural-language entry point uses local Ollama to interpret scheduling requests and choose cited rule passages. The Laws document alone does not establish tournament-specific rest requirements. Provide an organizer-approved numeric rest policy in the scheduling problem.

## Natural-language requests

Start a local Ollama server with a tool-capable model available as `qwen3:8b`. The default model client connects to `http://127.0.0.1:11434` and does not require an API key. Invoke `rules_agent.natural_agent.invoke({"message": "What is the scoring system?"})`. For schedule and repair requests, include a trusted `context` containing the scheduler `problem`, and for repairs its `published_schedule` and `started_ids`. Minutes refer to the event timeline. Natural-language changes currently cover court closures and match durations. Other changes require a structured update outside the agent.

Outputs with `requires_approval` are proposals. Review the changes and verified result before applying them. Rule answers quote exact retrieved text with page citations. Quote validation checks source provenance, while relevance and interpretation still require evaluation. If the Ollama server or model is unavailable, the response contains an error.

## Organizer interface

Run `.venv/bin/streamlit run app.py` from the project directory. The example tournament is loaded initially. Save edited setup, generate and independently verify a draft, then approve it. Mark started matches before requesting repairs. The rule assistant uses the local Ollama server and the separately downloaded rulebook. The model tab offers a duration estimate and a feeder ranking for supplied winner probabilities.

Use Save snapshot after approving a schedule, then Open snapshot to restore it in a new Streamlit session. The app stores named, immutable snapshots in a local SQLite file and can download the current event as JSON. Use Restore event JSON to upload a backup, then select Restore uploaded event. The app validates the event and its approved schedule before replacing the current session. Pending drafts are not saved. This is a local single-organizer store without user accounts, cloud backup or automatic saving. The manual feeder ranking tool still accepts supplied probabilities. The new semifinal forecast panel accepts draw JSON, predicts winner probabilities, median and P80 durations, and displays pre-match Elo differences, then creates an independently verified draft. It needs the local match CSV and duration model artifact. Review the forecast, cold-start warnings, policy, citations and schedule before using them at an event. A forecast replaces the current tournament only after draft approval and cannot replace a tournament with started matches.

### Scheduling delays on held-out durations

Run `python delay_replay.py` with the local timed_matches.csv and trusted duration_models.joblib.
[Session results](delay_results.json) cover 540 test matches in 77 simulated sessions.
Within each edition and round we sort by BWF match ID and take groups of up to eight.
Each group starts fresh with two courts, 60 minutes of player rest and a loose
2,400-minute horizon. CP-SAT minimizes finish time before actual durations are
revealed. Preserve court assignments and order, never start early, and wait for
court availability and player rest. The verifier checks both plans and executions.
Finish fields in totals sum independent session lengths. Reserved minutes sum
match slots across courts.

| Allowance | Late starts | Total delay (min) | Reserved (min) |
|---|---:|---:|---:|
| Training discipline P80 | 87 | 1,095 | 32,798 |
| Same plus two minutes | 78 | 883 | 33,878 |
| Model median | 228 | 5,079 | 23,414 |
| Model P80 | 78 | 853 | 33,764 |

The extra two minutes are an exploratory sensitivity check chosen after seeing
the model's average extra reservation. At similar budgets the late counts tie.
These simulated sessions omit cross-session constraints and actual venue schedules.
The observed differences do not establish a general advantage or measure winner weighting.

### Forecast a new tournament (backend)

With local matches.csv and trusted duration_models.joblib available, run

```sh
python tournament_ml.py example_draw.json
python tournament_ml.py example_draw.json --weighted
python winner_impact.py
```

Copy the fictional example draw for an event from 2025 onward. Supply two
semifinals per included discipline (MS, WS, MD, WD, XD), with consistent player
names across disciplines. The first listed team is side A. Use the five top-level
fields shown. This assumes a fresh session without prior play or court closures.
The CLI fits logistic regression on the training split, reconstructs discipline
Elo from records strictly before the draw date, and flags unseen names using
1500 Elo. Check cold starts and history freshness before trusting probabilities.
Names may collide and aliases are not resolved. Match allowances round predicted
P80 minutes up. Unknown finals use the longer semifinal allowance as a proxy.

The verified CP-SAT semifinal draft pins the first compatible wave at zero,
retrying without pins if necessary. Uniform probabilities govern ranking by
default. Both modes return model forecasts. Pass the returned fixture to
simulate_event with a separate scenario and explicit policy for dynamic replay.
The Streamlit match editor remains manual. The model tab can also turn this draw into a reviewed draft for approval.

### Does weighting help?

The optional `risk_per_minute` dispatch policy ranks each feeder by expected
possible conflict edges removed divided by predicted match minutes. It uses
the same probability and duration inputs as `weighted`. In 50 paired seeded
synthetic fixtures, mean publication was 140.3 minutes for this policy,
140.5 for weighted, 140.8 for uniform, 142.9 for bracket order and 146.4
for degree order. Against weighted it finished earlier once, later once and
tied 48 times. Its frozen draft was invalidated in 29 of 50 simulations,
versus 27 for uniform. See [benchmark_risk_results.json](benchmark_risk_results.json).
This small synthetic result does not justify making it the default.

[Paired results](winner_impact.json) use real test semifinal winners, two
simulated courts, 60 minutes of rest, a 960-minute horizon and identical
duration inputs across policies. Only disciplines with two recorded semifinals
enter, with at least two disciplines per edition. The benchmark compares dynamic
dispatch in workflow.py, not the subsequent CP-SAT ordering of the CLI draft.
The measured subset requires timed_matches.csv.

Of 59 editions with model P80 used for both planned and elapsed semifinal
minutes, 15 had potential shared-player conflicts. Weighting changed the
opening wave in eight. Finals publication was earlier in zero, unchanged
in 55 and later in four (four minutes later in aggregate). Planned final
completion improved once and worsened twice. No publication validity changes.
All four measured-duration editions tied and had no potential conflicts in
the eligible draws. These are overlapping samples. More measured conflict
cases are needed to establish real-world benefit.

### Deterministic agent evaluation

Run `python eval_agent_matrix.py` to replay 40 fixed model decisions through
LangGraph, the scheduler and verifier. The matrix covers schedule creation,
started match duration repair, court closures and invalid changes. Results are
saved in [agent_matrix_results.json](agent_matrix_results.json). This checks
routing and safety after model interpretation. It does not measure the live
LLM's natural language accuracy or rule retrieval quality.

### Rulebook retrieval evaluation

Run `python eval_rag.py` with the local `rulebook.pdf`. The 40 curated questions
cover 20 page-annotated facts in the BWF laws PDF, with two phrasings per fact.
The [results](rag_eval_results.json) show 33/40 page hits at rank one and
37/40 within three returned pages. Every returned page excerpt matched the
local source. Three misses remain. The previous cutoff scored 31/40 and 34/40 respectively.
Unrelated hotel and payment questions still return no citation. These are
same-document tests, so they measure retrieval recall and citation integrity,
not answer correctness or performance on unseen rulebooks.

### Latest live Ollama check

`python live_eval.py` was rerun with local `qwen3:8b` after reducing the
rule-answer prompt to short excerpts from the retrieved pages. All four smoke
cases passed. Schedule creation and started-match repair returned verified
proposals. The scoring question returned the exact source passage with a page 5
citation, and the unsupported question abstained. The quote is still checked
against the full PDF page before it is returned. See
[live_eval_results.json](live_eval_results.json). The CPU model can take several
minutes per rule request. Four cases are too few for an accuracy claim.

### Expanded live Ollama check

`python eval_live_extra.py` adds two cited rule questions, an explicit court
closure repair and an underspecified closure request. The initial run passed
2/4. The service-height response cited unrelated text, and the model invented
a court and time window for the underspecified request. Deterministic guards
now require closure details to appear in the user's request. Questions asking
for a quantity reject quotes without a number. Removing the generic word
"standard" from retrieval queries surfaced the service-height law on page 6.
The two failed cases passed on separate live retests. See
[live_extra_initial.json](live_extra_initial.json) for initial failures and
[live_extra_results.json](live_extra_results.json) for the latest response to
each of the four cases. This is a small, development-guided set, not an
independent estimate of model accuracy.

### Known-participant forecasts

Use the Known participants option in the model tab or run `python tournament_ml.py example_known_draw.json`. Enter named teams, a discipline and one of R32, R16, QF, SF or Final for each match. The model calculates pre-match Elo and duration forecasts, and the scheduler produces a draft for review. All entered matches share one event timeline. Unknown future opponents and automatic bracket progression are not modeled. Feeder ordering remains available in the separate semifinal feeder mode.

### Advancing a completed round

The model tab can preview the next round from an approved completed schedule, fixture,
confirmed winners and actual finish times. Every feeder must have finished and
its recorded court occupancy and player rest must verify. The resulting next-round
problem accounts for those actual matches, existing closures, player rest and
the supplied current time. Review the preview and select Use next-round preview as draft, then approve
in the Schedule tab. The current round stays active until approval. Approval
first archives the completed schedule and confirmed results in a local snapshot,
then activates exactly the verified preview and clears old started flags. If
archiving fails, the current round and pending draft are retained. JSON download
and restore remain available as an alternative. The fixture and results are
entered manually as JSON for one completed stage at a time. Use `next_matches`
for the mappings, or `finals` for compatibility with earlier semifinal examples.
Every feeder must belong to exactly one next match. For a bye, set one feeder and `bye_team` to a list of one player (singles) or two players (doubles), for example `{"feeders": ["q1"], "bye_team": ["player"], "duration": 30}`. A match between two teams that both received byes uses `{"feeders": [], "bye_teams": [["player-a"], ["player-b"]], "duration": 30}`. Both teams must have the same size. This is supported alongside matches advancing from the current stage; an entirely feeder-free stage should use Known participants instead. Incomplete rounds can be explored with the preview checkbox when at least one next match has all its feeder results. For an in-progress feeder, supply its projected end as an integer event minute in the running feeder JSON, such as `{"SF1": 75}`. Every marked started feeder without a result needs a projected end later than now. Running feeders keep their approved start and court. Unstarted feeders keep their approved start, court and planned duration. By default the preview refuses conflicts between projected and reserved matches. Enable the optional repair checkbox to propose changes to future feeders while preserving running starts and courts. The solver prefers fewer changed matches, then earlier completion. A merely feasible result is not proof of a minimum. Review the displayed changes. Conflicts involving completed or running matches still require correction. Both potential teams remain reserved. The preview is not exportable or approved, and overruns can invalidate it. Record results and rerun once all feeders finish. Prior completed matches and rest carry forward across stages.

For the backend example, run `python advance_finals.py example_finals_input.json`.

### Additional rule retrieval evaluation

`python eval_rag_holdout.py` evaluates 20 new, page-annotated questions in
[rag_holdout.json](rag_holdout.json) and writes
[rag_holdout_results.json](rag_holdout_results.json). The current settings
retrieved the annotated page first for 15/20 questions and within the top three
for 19/20. The focused model excerpts included the annotated answer phrase in
16/20. Every returned citation matched the local PDF page. A shuttle breaking
during play missed its page, while three equipment questions retrieved the
page but omitted the annotated phrase from focused excerpts.

These questions were written after tuning, using the same rulebook, by the
project developer. They are a separate check, not an independently curated or
previously hidden test. Exact phrase presence is a narrow proxy for evidence,
not a measure of live LLM answer correctness. No settings were adjusted after
running this set.

### Results by badminton discipline

Run `python eval_by_discipline.py` with the local match datasets and trusted
duration artifact. The [results](discipline_results.json) report sample counts,
median-duration error, P80 pinball loss and coverage for each discipline. The
baseline uses training-only discipline median and 80th-percentile durations.
Winner results compare the logistic Elo model with raw Elo probabilities using
log loss and Brier score.

| Discipline | Timed test matches | Model median MAE (min) | Baseline MAE (min) | Model P80 covered |
|---|---:|---:|---:|---:|
| Men's singles | 105 | 12.44 | 12.83 | 83/105 |
| Women's singles | 112 | 11.32 | 11.31 | 87/112 |
| Men's doubles | 100 | 10.98 | 10.98 | 86/100 |
| Women's doubles | 109 | 12.21 | 13.14 | 94/109 |
| Mixed doubles | 114 | 11.84 | 11.47 | 97/114 |

Winner log loss is higher than raw Elo for men's singles and men's doubles in
this test set, and lower for the other three disciplines. Timed results cover
only four test editions. These are exploratory subgroup comparisons, not
independent random samples or evidence of a statistically significant gain.
P80 coverage is measured for the model's unrounded prediction, whereas the
scheduler rounds the allowance up to integer minutes.

### Setup readiness

Run `.venv/bin/python check_setup.py` for a read-only check of Python, pinned
package versions and required local files. Add `--ollama` to check the local
Ollama model listing, or `--json` for structured output. Missing or mismatched
checks produce exit code 1 and name the affected feature. This command does
not load trusted model artifacts or validate dataset contents, and model
availability does not prove a successful inference run.

### Continuous integration

The Core and UI tests GitHub workflow runs on pushes and pull requests.
It installs the pinned dependencies and executes two selections:

- `python -m pytest -c pytest-core.ini -q` runs 150 core scheduling, verification,
  feeder, repair, advancement and storage tests.
- `python -m pytest -c pytest-ui.ini -q` runs 47 Streamlit workflow tests without
  datasets, trained artifacts, rulebook PDF or a running LLM. Assistant responses
  are mocked where interpretation is outside the test's scope.

The 197 CI checks cover software regression behavior rather than real-model
accuracy. Seven UI tests need local ML resources and carry `local_models` marks;
the UI CI selection excludes them explicitly. The full default local suite still
runs all 226 tests and requires the excluded resources. UI tests use an isolated
snapshot database per test. A clean source copy with local assets absent passed
the UI selection; no raw datasets or trained artifacts are downloaded in CI.

For table-based winner entry, enable Enter results in a table in the next-round panel. Match IDs and team names are read-only. Select side a or b for completed matches and supply the actual finish minute. Unrecorded rows are omitted. The fixture mappings still use JSON, and valid table entries are included when you save a snapshot or download the current event JSON. Reopening restores the table and fixture. Invalid or stale entries are excluded. Legacy JSON result-entry fields are not saved as table entries. Advancement still validates the recorded match timeline.

### Evaluate observed tournament timings

Keep a frozen export of the approved schedule before play. Record one CSV row
per match using the columns in `templates/trial-log.csv.example`, with actual
start and finish as whole minutes from the same event origin. Run
`python evaluate_trial.py approved-event.json actual.csv --output trial-report.json`.
The evaluator requires the complete approved match list and reports early and
late starts, total lateness, court changes, allowance-duration MAE and verifier
violations. It preserves violations in the report rather than silently fixing
the observed log. A real trial report must use observed data and a schedule
frozen before observing outcomes. Comparing one timetable to its actual log
does not establish an improvement over a scheduling baseline.

The model and evaluation tab also has an actual-timing CSV upload panel. It
compares against the current approved event and displays delays, per-match
records and constraint violations. Download the resulting JSON report for
review. Changing the uploaded file or event hides the previous report until
it is evaluated again. The report does not change the approved schedule.

Optionally upload the original approved event JSON in the timing-log panel.
When present, that validated backup is the reference even if the active event
has since been repaired. Reports include a copy of the reference problem and
schedule, plus a label identifying the source. Changing either input hides the
old report. The app cannot prove that the uploaded schedule was actually frozen
before play; that must be documented as part of the trial.

Known-participant draws can also be entered in a table in the model tab. Select Known participants, enable Build the known-participant draw in a table, and enter match IDs, discipline, round and teams. Separate doubles partners with `|`. Set the event date, courts, minimum rest and event end above the table. Forecasts still require verification and approval. Changing inputs requires a fresh forecast. This table schedules known opponents on one timeline and does not infer bracket dependencies.

For a supervised tournament trial, approve the schedule and download the trial pack in Model & evaluation. It bundles the frozen event JSON, a planned timetable, a matching blank actual-timing CSV and instructions. Fill actual observations during play, then evaluate against the bundled original event. See TRIAL_READINESS.md.

Optional ML next-round forecasting is available after all feeder results are
confirmed. Enable Use ML forecasts for confirmed next-round matches and provide
the event date. Every next-match definition must include `discipline` and `round`,
for example `{"feeders": ["q1", "q2"], "discipline": "MS", "round": "SF"}`.
The trained models estimate winner probabilities and median/P80 durations for
the confirmed teams. The P80 allowance replaces any manual duration. The next
schedule retains recorded occupancy, prior rest, closures and current time.
Use the preview as a draft and approve in Schedule, or export and restore as before. Ratings use historical
results strictly before the supplied date; this workflow does not update Elo
from the just-entered results. Partial previews retain manual allowances.
Changing the mode, date or fixture invalidates the displayed next-round preview.

Next-round drafts are rejected if the active setup, approved schedule or started flags changed after drafting. Partial-round previews remain exploratory and cannot be applied. Automatic archives are local SQLite snapshots; continue downloading backups for storage beyond this Cloud workspace.

Editing next-round fixture mappings, results (table or JSON), event time, preview mode or ML settings clears any pending next-round draft before approval. Recreate the preview after corrections. Ordinary schedule-repair drafts are unaffected by edits in the next-round panel.

### Stronger duration baseline comparison

Run `python compare_durations.py` with the local duration data and artifact.
The report `duration_comparison.json` compares frozen model forecasts with
training-only discipline and discipline-plus-round medians and P80 quantiles.
Across 540 holdout matches, discipline-plus-round has lower median MAE
(11.57 minutes) than the model (11.76). Model P80 pinball loss is lower
(4.750 versus 4.888), with coverage 447/540 versus 424/540 and larger
average allowance (62.05 versus 59.43 minutes). Adding two minutes to the
stronger baseline gives coverage 441/540 with 61.43 average allowance.
Results by edition and limitations are included in the JSON and available
from Model & evaluation. This is reused historical evidence, with four test
editions, and does not demonstrate a causal scheduling benefit.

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

Setup-table entry rejects fractional, missing and nonfinite minute values instead
of rounding them. Match IDs and players must be text. Surrounding ID whitespace
is trimmed before looking up existing constraints, preserving fields such as
fixed starts and latest starts. The scheduler validates the resulting setup
before replacing session state. If local snapshot reads or writes fail, the app
shows the error while retaining the active event and its JSON backup download.

### Repair without local inference

In Schedule, expand Repair without the AI assistant. Choose a court closure,
match duration change, or current event time and propose the repair. This path
uses the scheduler and independent verifier directly, without calling Ollama.
It keeps the current approved timetable active until approval. Started matches
retain their approved court and start, and infeasible proposals are refused.
Setting current time prevents unstarted matches from being scheduled before
that minute; mark already-started matches first. Current time cannot precede
the existing notice time. A failed proposal clears an older pending draft so
it cannot be mistaken for the attempted repair. These controls use supplied
organizer constraints and do not infer tournament rest policy.

Repair drafts now include a before-and-after comparison against the approved
schedule captured when the draft was created. It lists changed court, start and
end values and counts start, court and duration changes separately. Added and
removed IDs have no inferred start shift. Download the comparison JSON while
reviewing the draft. It records proposed slot changes, not observed delays, and
does not prove that the solver found minimum disruption. Initial schedules and
next-round advancement use their normal review flow.

### Portable snapshot archives

Under Save or reopen a tournament, use Prepare saved-snapshot backup and then
Download saved snapshots ZIP. The ZIP contains `index.json`, restore instructions
and one independently validated event JSON per saved snapshot, including saved
results. Extract the event listed in the index and upload it through Restore
event JSON. This reuses normal event validation and replaces only the active
session; it does not bulk-import the snapshot database. The saved-snapshot ZIP
does not include unsaved session changes, datasets, models, rulebooks or code.

Save or download the current session before replacing it. Keep the ZIP outside
this Cloud workspace. Adding a snapshot invalidates the prepared download until
you prepare it again. Exports are capped at 100 snapshots and 20 MB of serialized
event content, and a corrupt record aborts preparation rather than silently
omitting an event. Each event retains its existing 2 MB restore limit.

Use Discard draft during review to clear a proposal while keeping the active
setup, approved schedule and started flags. This works for initial schedules,
repairs, ML forecasts and next-round drafts. A discarded next-round draft keeps
its preview available for reuse and creates an archive only when a subsequent
draft is approved. Generate or propose again whenever another draft is needed.

Starting a new Generate schedule or Ask DrawLock scheduling request clears the
previous pending proposal. Failed requests, clarifications and unsupported
changes therefore leave the approved event active with no older draft available
for approval. Assistant connection failures and malformed response envelopes
are displayed as errors, preserving access to manual repair controls. A failed
question in the separate Rules assistant tab preserves an existing scheduling
draft. Feasible scheduling results still pass independent verification before
becoming pending proposals.

Rule answers stay visible across unrelated reruns within the current session.
Editing the question hides the earlier answer until a new lookup is run.
The display validates citation titles, positive page numbers and HTTP/HTTPS
source links, renders supplied quotes as plain text and offers Download rule
answer JSON. This records the question, answer and source fields for later
review; event snapshots contain tournament state rather than rule-answer
history. Display-field validation is separate from the rule agent's existing
quote-to-source check, and neither establishes semantic correctness by itself.
Malformed citations show an error while preserving any pending schedule draft.

The evaluation tab now exposes stored RAG and agent evidence with case inspection
and JSON downloads. It keeps retrieval development queries, additional same-source
questions, fixed-decision LangGraph checks, live smoke cases, initial extra-live
attempts and later extra-live responses in separate rows. The extra-live initial
2/4 and latest 4/4 refer to the same cases after targeted changes. The viewer
checks totals against individual outcome flags, and retrieval flags against
recorded expected/retrieved pages. Reports with inconsistent or missing fields
are shown as unavailable while other evidence stays accessible. These checks
validate report consistency; they do not independently establish answer quality.

Use `python start_ollama.py --check` to inspect the existing local installation
without starting it, then `python start_ollama.py` in a terminal when its local
service is offline. The launcher searches PATH, then the Cloud workspace's
existing sibling `ollama-runtime/bin/ollama`; set `DRAWLOCK_OLLAMA_BIN` for another
executable. It reuses `OLLAMA_MODELS` when supplied or the sibling `ollama-models`
directory when present, binds to `127.0.0.1:11434` and disables Ollama cloud
routes. The foreground process stays under terminal control. It does not install
Ollama, download models or replace an existing listener. Verify readiness with
`python check_setup.py --ollama`. Service lifetime is tied to this Cloud computer;
a restart may require running the launcher again.

`live_resume_results.json` records a fresh 4/4 repeat of the original smoke
prompts on the resumed local qwen3:8b service, with timestamp and Ollama version.
It covers scheduling, started-match repair, a source-quoted scoring answer and
unsupported-topic abstention. The evidence viewer keeps it separate from the
older smoke and extra-case reports. These repeated development prompts do not
expand the independent evaluation sample.

### Record actual trial timings in the app

In Model & evaluation, expand Record actual match timings and start a log from
the approved schedule before play. Match IDs and the reference schedule are
frozen for that session log. Actual times begin blank; enter whole minutes
since one agreed event start and choose the court actually used. A start can
be recorded before its end is known. Download partial CSVs to preserve progress.
Later schedule repairs leave this log tied to its original reference.

Download both the recorded timings CSV and timing reference JSON. Once every
match is complete, upload both to the existing comparison panel. Partial CSVs
retain blanks and are deliberately rejected by the complete-log evaluator.
Entry validation checks IDs, courts and individual time values; observed rest
or scheduling violations remain recordable for evaluation. Session timing
entries are separate from tournament snapshots, so download them before
closing the session or discarding the log. Starting another log requires
discarding the current session log first. No real observations are prefilled.

Timing logs also support Download resumable timing log JSON. This single file
contains the validated frozen event reference and all partial observations.
In a fresh browser session, choose it under Resume timing log JSON and click
Resume uploaded timing log. The active tournament remains unchanged. Download
and discard an existing session log before replacing it. Resumed logs retain
blank values and use a fresh editor key, keeping prior sessions' widget edits
separate. Files are capped at 5 MB, with the existing 2 MB event-reference limit.
Malformed versions, mismatched rows, invalid references, nonfinite JSON values
and invalid times are rejected before the session log is changed. CSV and
reference JSON exports remain available for the complete-log evaluator.

Completed session timing logs can now be evaluated directly with Evaluate
recorded timings. This always uses the recording's frozen reference, including
after active-schedule repairs, and leaves the active event unchanged. Partial
logs keep the button disabled. Results show observed lateness, constraint
violations and per-match comparisons, with a report JSON download. Editing
observations clears the prior result until evaluation is run again. Discarding
the session log clears its cached report. CSV-upload evaluation remains available
and uses the same report display. All trial-report interpretation limits apply.

Event backups now use one compact UTF-8 JSON encoder and pass the corresponding
restore validator before being offered for download. Current-event, next-round
and timing-reference exports and trial packs share this encoding. Snapshot
saves enforce the same 2 MB event limit before writing to SQLite. Accepted
backups must remain serializable within that limit; nonfinite numbers, invalid
Unicode and excessively nested states are rejected as validation errors.
Existing valid version-1 backup schemas remain supported. An invalid active
event shows an export warning while the rest of the interface stays available.

Draft comparisons now list input-definition changes separately from slot
changes. A closure outside all planned matches can leave every announced slot
unchanged while still appearing as a proposed input change. Event fields and
per-match participants, duration, bounds, fixed assignments and dependencies
are compared. Common omitted defaults such as zero notice are treated equally.
The review JSON retains both problem definitions, both schedules and started IDs
for inspection. Counts of moved matches remain slot-based; input changes do not
imply measured disruption or a minimum-disruption proof. Next-round advancement
continues to use its separate review flow.

### Duration prediction validation

Duration inference accepts a nonempty DataFrame with unique row indexes and
column names, disciplines MS/WS/MD/WD/XD, rounds R32/R16/QF/SF/Final and finite
real Elo gaps (numeric strings are accepted; booleans are rejected). Trusted
local model artifacts must provide P50 and P80 predictors, a finite calibration
correction and one finite real forecast per input row. Invalid forecasts and
calibration overflow fail before scheduling. Nonnegative P50 and noncrossing
P80 behavior are retained. All 540 historical test rows produced exactly the
same predictions as the previous formula after these validation changes; this
is a compatibility check, not evidence of improved predictive accuracy.

### Live repair evaluation

With local Ollama serving qwen3:8b, run `python eval_live_repairs.py` from
the repository root. It overwrites `repair_rerun.json` after each case.
The first run in [live_repairs_initial.json](live_repairs_initial.json)
passed 6/6 using the same two-match fixture throughout. All three explicit
edits matched exactly and yielded independently verified drafts requiring
approval. All three incomplete requests produced questions without drafts.
The questions repeated details already supplied. The score checks for a
nonempty question and absence of a proposal, so it misses that usability issue.
These project-authored prompts exercise the combined model and deterministic
guards. The sample is too small to estimate reliability across tournaments.

Run `python eval_live_repairs.py --clarifications-only` to replay the three
incomplete requests. After the follow-up change, the [live replay](live_clarifications_retest.json)
asked for m2's duration, court B's reopening minute and the missing match ID,
respectively. All three withheld proposals. These were the original prompts
reused during development. The automated live score still checks only for
a question without a proposal. The regression test checks exact wording.
For unclear wording or multiple matches the assistant may still ask a broader
question. Include the original details when resubmitting a corrected request.

For numeric identifiers in assistant repairs, write “match 17” or “court 2”
and supply times separately in whole minutes. For example, “Court 2 closed
until minute 50” lacks a start time. “Court 2 closed from minute 2 until
minute 50” includes both times. The guard checks explicit values in the
message. Review which times belong to each edit before approving a draft,
especially when combining multiple changes.

For combined repairs, give each edit its own clause, such as “Court B closed
from 90 to 140. Match m1 takes 55 minutes.” DrawLock compares each recognized
target and its ordered minutes with the proposed edits before scheduling.
Unclear grouping, repeated targets or omitted recognized edits can trigger
a request for separate instructions. Use one request at a time for multiple
closures on the same court. This text check depends on recognizable labels
and clause boundaries. The regression tests inject model decisions to isolate
the check from Ollama's interpretation.

Run `python eval_live_repairs.py --combined` with local Ollama to write
`combined_rerun.json`. The [first run](live_combined_initial.json) with
qwen3:8b on Ollama 0.40.26 passed 4/4 project-authored cases on the same
two-match fixture. Two durations, a closure plus a duration, and two closures
each produced the exact requested edits in any order and a verified draft
requiring approval. An incomplete second duration triggered clarification
without a draft. The question asked for both edits again. The score measures
whether the assistant paused, leaving question quality for manual review.

The [combined clarification replay](live_combined_clarification_retest.json)
uses the same incomplete request from the first run. Run
`python eval_live_repairs.py --combined --clarifications-only` to repeat it.
DrawLock asked only for m2's duration and withheld the draft. The replay
now checks the exact question for this case. Multiple incomplete edits or
repeated targets can still require broader clarification. Edit the original
request to include the missing value before resubmitting.

### Repairs during play

Run `python eval_live_started.py` with local Ollama to produce
`started_rerun.json`. The [initial run](live_started_initial.json) used
qwen3:8b on a synthetic four-match event with two matches underway. All
three requests passed. Extending Q1 moved Q3 to preserve 45 minutes of rest.
A future court closure moved only Q4. A closure overlapping Q1 was infeasible
and produced no draft. Each request used the same original event.

The evaluator independently compares started slots with the published
timetable. The live run began before the additional verifier check was
installed. The agent and UI now also pass the published timetable to
`verify_schedule` during review. Regression tests exercise changed starts,
swapped courts, missing references and allowed finish updates.

When the solver proves a repair infeasible, the draft panel can explain a
closure overlapping a started match, a missed latest start or a finish
beyond the event horizon. These checks use the proposed duration and
published start for running matches. Other conflicts may show only the
solver status. A rejected draft leaves the approved schedule in place.

DrawLock also reports when a recorded prior finish plus required rest puts
a player past the last legal start, or when closures leave no continuous
slot on any eligible court. A match may finish exactly when a closure
begins or start when it ends. Conflicts involving competition among several
unassigned matches may still return only the solver status.

For competing matches, DrawLock can identify when the total playing time
plus mandatory rest exceeds a player's window, or when court demand exceeds
the open minutes on one assigned court or across all courts. These checks
use the full window for each group. DrawLock also counts how many uninterrupted slots fit at each match
duration. For example, gaps of 45 and 25 minutes can hold only one
30-minute match even though 70 minutes are open. This upper bound can
miss conflicts involving different durations or narrower start windows.
The solver still determines feasibility.

After a proven infeasible solve, if the full window hides a conflict,
DrawLock checks up to 256 narrower groups per player, assigned court or
combined court pool. Each group includes matches whose entire possible
playing window lies within the interval. This limits diagnostic work and
can leave some infeasible schedules without a detailed explanation.

For players with up to 12 matches, DrawLock also checks whether any order
can satisfy their start windows and minimum rest. It keeps the earliest
reachable finish for each subset. This check runs only when simpler
capacity checks leave that player's conflict unexplained.

Run `python eval_conflict_windows.py` to reproduce the
[synthetic benchmark](conflict_windows_results.json). Each seed generated
600 five-match tournaments with two courts and one shared-player identifier
per match. Seed 55 guided development. Seed 87 used the same distribution.
Each yielded 39 infeasible cases with explanations and 561 feasible cases
without warnings. This measures explanation coverage against solver status.
It does not establish coverage for real tournaments or mixed constraints.

### Doubles scheduling diagnostics

Run `python eval_doubles_conflicts.py` to reproduce the
[900 simulated draws](doubles_conflict_results.json). Each draw uses six
four-player matches sampled from 24 players, two courts, a closure on A,
optional court assignments, start windows and 30 minutes of rest.

On seeds 101 and 202, explanations rose from 152/346 infeasible draws
(before this change, scheduler at 27cc773) to 252/346. The additional
seed 303 yielded 119/158. No warnings appeared on the 396 feasible draws.
The benchmark counts specific explanations against solver status. It does
not assess explanation wording or represent a live venue trial.

The order check now accounts for closures on assigned courts. It also
looks for groups where every pair of matches shares a player, even if
different players create each conflict. For draws up to 32 matches it
tries up to 64 such groups of at most 12 matches each. This bounded search
can miss interacting restrictions. The solver remains authoritative.

### Deadline options for rejected schedules

If direct checks give no explanation after an infeasible solve, DrawLock
can spend up to 0.5 additional solver seconds looking for later start
deadlines. It minimizes total minutes of extension while preserving fixed
starts, running matches, rest, court restrictions and the event end.
A time-limited solution may be suboptimal. The verifier checks the revised
problem before the app displays an option. The original request stays
infeasible with no draft. In the schedule panel, compare the original and proposed deadlines.
Choose **Preview revised schedule** to solve and verify a new draft with
the requested changes and later deadlines. **Dismiss deadline option** or
**Discard draft** keeps the existing timetable. Only **Approve revised
deadlines and schedule** applies the changes. Replacing the event or changing
which matches have started clears the suggestion.

The current doubles benchmark produces [deadline results](deadline_results.json).
The earlier report records direct explanations only. In 900 synthetic draws,
371 infeasible cases received direct explanations and the other 133 received
verified deadline options. The benchmark applied each option to a separate
copy and solved it again successfully. This demonstrates a feasible alternative
for those fixtures, without identifying a unique cause or establishing that
the revised times would be acceptable at a venue.

When a revised deadline draft replaces a published timetable, approval
first saves **Before deadline change** in local snapshot storage. If saving
fails, the current schedule and pending draft remain available for retry.
Previewing and discarding create no snapshots. To recover the earlier event,
select the snapshot by timestamp and choose **Open snapshot**. This restores
the entire saved event, including its previous started flags. Save subsequent
progress before restoring. Download the snapshots ZIP for an external copy.

Approving a manual or assistant repair saves **Before schedule repair**
when it changes the published timetable or event setup, including a closure
that leaves every match in place. Initial publication and unchanged approvals
skip this backup. If storage fails, the draft stays available for retry.
Use **Open snapshot** and the timestamp to recover the earlier event.

Opening a saved snapshot or restoring an uploaded event JSON first saves
**Before event restore** locally if the active approved event differs from
the incoming one. This includes changes to started flags and valid saved
result-table entries. If the backup fails, the restore stops before replacing
the active event. Unpublished setups and pending drafts are outside this
backup. Download any setup or timing data you need before switching events.

**Save setup** keeps the schedule and draft when the form is unchanged.
Changing an approved setup saves **Before setup change** locally before
clearing the timetable and draft. If storage fails, the active setup and
schedule remain in place. Use **Open snapshot** to recover the previous
approved event. Setup replacement stays blocked while any match is marked
started. A saved setup still needs a new schedule and approval.

The evaluation tab includes a **Doubles scheduling benchmark** with totals,
per-seed outcomes and a JSON download. The agent evidence selector also
includes single repairs, combined edits, their clarification replays and
the during-play experiment. These panels read stored reports and do not
start Ollama or rerun the scheduler. Replays reuse earlier prompts.

### Duration sensitivity by tournament

Run `python compare_durations.py` with the local duration data and trained
artifact to regenerate the dashboard's comparison. Each omission scores the
remaining matches together using unchanged predictions. Negative differences
favor the model for MAE and P80 pinball loss. Positive allowance differences
mean more court time reserved.

On 540 matches from four editions, the model had lower P80 loss than each
baseline across all four omissions. Against the discipline-and-round baseline
its median forecast had lower MAE only when Syed Modi India International
was excluded. The four subsets overlap and reuse the existing holdout.
These comparisons show sensitivity to event mix, with no independent
replication or evidence of statistical significance.
