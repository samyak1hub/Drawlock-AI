# DrawLock AI progress checkpoint

This checkpoint describes the current build and its limits. See Git history for the latest update.
The repository is https://github.com/samyak1hub/Drawlock-AI.

## Built

- Verified OR-Tools scheduling and repair with an independent verifier.
- Feeder ordering with uniform, probability weighted, degree and expected conflict reduction per predicted minute policies. The duration-aware policy remains experimental.
- Trained winner and match duration models, historical replay and an automatic new tournament forecast command. New tournament forecasts are available in the Streamlit model tab as reviewed semifinal drafts, showing median and P80 durations, Elo differences, probabilities and cold starts. The manual match editor does not populate ML fields automatically.
- Local BWF rulebook retrieval, a LangGraph agent and local Ollama integration.
- A Streamlit dashboard with the shuttle and court carousel, setup editor, schedule approval, rules assistant, local SQLite snapshots and JSON backup download and restore. Forecasts are cleared when reopening or changing a tournament, and setup replacement is blocked while matches are marked started.

## Evidence

- Latest full suite ran 224 tests successfully.
- The fixed-decision agent matrix passed 40/40 cases. It does not measure model interpretation.
- Rulebook page retrieval found the annotated page first in 33/40 development queries and within three results in 37/40. A later set of 20 questions scored 15/20 first and 19/20 within three. Focused model excerpts included the annotated answer phrase for 16/20. Both sets use the same rulebook and project author.
- The latest four-case live Ollama smoke test passed 4/4 after focused rule evidence shortened the model prompt. The scoring quote was verified against page 5. Four further live cases found an invented closure and an unrelated service-height citation. Both now pass after deterministic input checks and retrieval adjustment. The small set remains development-guided.
- In a paired replay of 59 historical editions, winner weighting changed starts in eight, made finals publication earlier in zero and later in four. A scheduling benefit has not been demonstrated.
- The duration replay evaluated 540 timed holdout matches across 77 simulated sessions. Model P80 had 78 late starts and 853 total delay minutes. The discipline P80 baseline had 87 and 1095. Adding two minutes to that baseline reached 78 and 883.

## Remaining work

1. Collect independently authored rule questions and repair scenarios across multiple fixtures. Six additional live repair prompts passed on one fixture (see live_repairs_initial.json).
2. Integrate predictions into the editable match workflow where useful. Partial-round preview supports running feeders with explicit projected end times and can propose repairs to future feeders without publishing them.
3. Add authenticated shared storage and automated backup if the app is deployed beyond a single organizer.
4. Evaluate feeder decisions on more measured conflict cases, then extend the consolidated evaluation report and demo checklist with those findings.
5. Revisit UI polish when requested.

## Local resources and restart

The Git repository excludes local `tournaments.sqlite3` snapshots as well as `matches.csv`, `timed_matches.csv`, source ZIPs, `duration_models.joblib`, `rulebook.pdf`, the virtual environment and Ollama model files. They currently exist in this Cloud workspace, but a fresh checkout does not contain them. Data provenance and rebuild commands are in README.md. Do not assume a clone alone will reproduce every run.

From this project directory, use `.venv/bin/python -m pytest -q` for tests and `.venv/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 3000` for the interface. Ollama serves the local `qwen3:8b` model on port 11434. The private Cloud preview requires a running environment and may not persist between sessions. Saved snapshots live on this Cloud computer and need backup before replacing the environment.

The UI screenshots `ui-1440.png` and `ui-390.png` are saved in the repository as design snapshots. The README and JSON reports contain detailed methods and results.

Discipline-level duration and winner results are saved in discipline_results.json. Coverage varies by discipline, and raw Elo has lower winner log loss for men's singles and men's doubles in the test set. These subgroup results are exploratory.

The read-only check_setup.py command checks pinned dependencies, resource presence and optional local Ollama availability. The latest workspace run passed 23/23 readiness checks after starting Ollama.

GitHub Actions now defines 149 core tests and 46 resource-independent Streamlit UI tests (195 checks total). A clean source copy passed the UI selection without excluded datasets, model artifact or PDF. Seven model-dependent UI tests are tagged and remain included in the full default local suite of 224 tests. UI snapshot storage is isolated per test.

The advancement panel now offers result-table entry with immutable teams and match IDs. Recorded rows are validated and unrecorded rows are excluded. Fixture mappings still require JSON.

Validated table results and their fixture now persist in snapshots and JSON backups. Old backups remain supported. A fresh-session test verifies reopening results and generating a next-round preview.

The evaluate_trial.py command now compares an approved event with a complete observed timing CSV. Its command-line check used sample data only; no real tournament observations have been collected.

Actual timing logs can now be uploaded and evaluated in the app, with report export and stale-report checks. The app test used sample timings only.

Trial evaluation now supports a separately uploaded original approved event and embeds the reference schedule in reports, avoiding comparison against a later repaired timetable.

Known-participant forecast entry now has an optional editable match table with discipline and round selectors, team-size validation and normalized names. An app test covers forecast, changed-input invalidation, approval and independent verification, plus an invalid-date check. JSON entry remains available.

The evaluation panel now exports a trial ZIP after approval, containing a verified frozen event, planned timetable, blank actual-timing template and recording instructions. Round-trip tests use synthetic observations only. No real tournament trial has yet been collected.

Next-round scheduling now supports a target with two bye teams using zero feeder references, alongside the current feeder stage. Full advancement and partial preview share team-size and positive-duration validation, including unresolved targets. Full advancement also rejects reused feeder IDs for next matches. Entirely feeder-free events still use Known participants.

Confirmed next-round teams now support optional winner and duration forecasts. ML P80 allowances feed the next-stage schedule while recorded occupancy, priors, closures and notice are retained. The app displays forecast details and cold starts, and changed dates invalidate preview export. Ratings remain frozen before the supplied event date. Partial-round mode still uses supplied durations.

Completed-round previews can now become pending drafts directly. Approval independently verifies the draft and checks the original setup, schedule and started flags. A local snapshot of the completed round and confirmed results must save successfully before activation. Storage failure preserves the active event and draft. Partial previews cannot be applied.

Trial-pack validation failures now display a warning instead of interrupting the app, so a changed setup with an invalid old timetable can still be corrected.

Next-round input widgets now invalidate both the preview and its pending advancement draft before approval can run. This covers fixture edits, result-table changes, corrected JSON outcomes, current time, partial-preview settings and ML date/mode changes. A corrected-winner app test recreates and approves the revised matchup; regular schedule drafts remain independent.

A stronger training-only discipline-plus-round duration baseline now appears in duration_comparison.json and the evaluation panel. Its median MAE (11.57) beats the model (11.76), while the model has better P80 pinball loss and higher coverage at larger average allowance. The comparison retains four-edition results and does not claim independent confirmation or scheduling benefit.

The scheduling replay now includes discipline-plus-round P80 and its two-minute padded baseline, with per-edition totals and paired session comparisons. Model P80 totals 853 delay minutes versus 949 for the stronger padded baseline, both with 78 late starts, at 555 additional reserved match-minutes. The evaluation tab exposes the six-policy report. Historical simulation limits remain.

Setup-table conversion now rejects fractional minutes, missing identifiers and invalid player values without altering the active event. Padded IDs retain hidden constraints. Snapshot listing and manual save/open handle SQLite failures without crashing the interface, keeping current-event JSON backup accessible.

Deterministic repair controls now support court closures, duration updates and current event time without LLM calls. They retain started court/start positions and require verified draft approval. Invalid or infeasible repair proposals clear an old pending draft while keeping the approved schedule.

The setup checker now also checks both evaluation JSON files required by the interface and distinguishes empty files from present resources. The current dependency/resource check passed 24/24 without probing Ollama.

Repair draft review now shows before/after slots, changed/unchanged/added/removed match counts, start/court/duration change counts and total absolute start shift. A downloadable JSON preserves both schedules. It describes proposed changes rather than measured delays; next-round advancement remains separate.

Saved snapshots can now be exported as a portable ZIP with an index and individual validated event JSON files. It includes completed-round archives and saved results, supports restoration through the existing event loader, and never changes the active event. Prepared downloads are invalidated after the snapshot list changes. Export limits are 100 events and 20 MB serialized event content. This remains a manual download, not off-machine automated backup.

Draft review now supports explicit discard. It preserves the active problem, approved timetable and started flags, removes the pending comparison, and keeps a next-round preview available for reuse. Tests cover initial, repair and next-round drafts, including the absence of an archive before approval.

Approval-flow hardening clears old drafts before scheduling/regeneration and natural-language scheduling requests. Clarifications and failures preserve the approved event while leaving no older draft to approve. Assistant transport and envelope errors are displayed without interrupting the UI; rule-question failures preserve unrelated schedule drafts. Malformed match lists and unsupported assistant changes are rejected before proposal.

Rule-answer display now persists per question across reruns, shows literal supplied quotes and source buttons, and exports a question/answer/citation JSON record. Invalid citation fields and source URL forms are rejected without disrupting a schedule draft. Edited questions hide the earlier answer. Retrieval and semantic evaluation are unchanged.

The app now displays separate stored RAG, fixed-decision and real-LLM evidence sets, including the original extra-live failures. Counts are checked against cases and page outcomes before display. Missing or inconsistent reports produce warnings without hiding other evidence. Rerunning additional-question retrieval retained 19/20 top-three hits and fixed-decision checks retained 40/40; no new live-LLM trial was run.

A local-only Ollama launcher now locates an existing executable and model directory, preserves explicit paths and runs the service in the foreground on loopback. Configuration can be inspected without launch. It avoids package/model downloads and leaves Cloud startup configuration unchanged.

After restarting the existing local Ollama service, readiness passed 25/25 and a fresh repeat of the original four live smoke prompts passed 4/4. The new live_resume_results.json preserves every response/check, completion timestamp and server version; earlier reports remain unchanged. Its rule response also passed the new display validator. This repeats development prompts and is not independent evidence.

Actual timing entry now supports a frozen approved reference, editable observed courts and blank start/end fields, partial CSV export and reference JSON download. Repair approval preserves the recording reference. Invalid minute values are rejected, while valid observations that reveal rest violations remain recordable. Logs are session-only and need separate downloads; no real venue observations have been collected.

Partial observation logs now have a versioned resumable JSON export and import. It validates the embedded approved event, exact row schema, match coverage, courts and minute values before loading into a fresh editor. Imports leave the active tournament unchanged; existing session logs must be discarded explicitly before replacement. Limits are 5 MB overall and 2 MB for the reference. This remains operator-downloaded storage, separate from event snapshots.

The timing recorder now evaluates complete observations directly against its frozen reference, exports the report, rejects partial evaluation and invalidates cached results after edits. Active repairs leave a report valid when its frozen inputs remain unchanged. Uploaded CSV reports share the same display helper. Tests use synthetic observations; no venue trial has been collected.

Event export now uses validated compact encoding consistently across current events, next-round setup, trial packs and timing references. Snapshot saves enforce the restore-size limit before database writes. Parsing rejects nonfinite JSON and handles nested/copy failures as validation errors. Tests exercise the compact-versus-pretty size boundary, invalid Unicode, nonfinite metadata, failed writes and UI recovery.

Draft review now exposes problem-definition changes even when no match moves, including closures, notice, rest/horizon, participants, bounds and fixed assignments. Downloads preserve original/proposed problems and started IDs alongside slots. A closure-only app test proves that the unchanged timetable can still carry a visible, reviewable constraint update before approval.

The CI workflow now exercises scheduling approval, manual repair, timing logs, backups, source display and failure recovery through Streamlit AppTest. Mocked assistant responses and stored reports are not a live-LLM evaluation. Model-dependent UI tests remain part of the full local run.

Duration inference now rejects unsupported categories, ambiguous DataFrames,
boolean/nonfinite Elo gaps, malformed model artifacts and invalid forecast
shapes or nonfinite calibration results. Regression checks cover these failure
paths. Predictions on all 540 historical test rows remain exactly unchanged;
no retraining or accuracy improvement is claimed.
