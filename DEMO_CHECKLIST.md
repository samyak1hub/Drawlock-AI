# DrawLock AI demo checklist

Run from the project directory with the local datasets, rulebook, trusted
trained artifact and installed Ollama model available. Use a fresh sample
session so demonstration changes do not overwrite a live tournament.

1. Run `.venv/bin/python check_setup.py --ollama` and `.venv/bin/python -m pytest -q`. Explain that the latest saved run passed
   221 tests and identify any changes since that run.
2. Start Ollama and the app using the workspace runtime instructions. Launch
   `.venv/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 3000`.
3. Generate the example schedule, review it, and approve the draft. Explain
   player rest, court availability and independent verification.
4. Save a snapshot. Download the JSON backup and demonstrate restoration in a
   fresh session. Prepare the saved-snapshot ZIP, inspect its index and explain
   individual-event restoration. Pending drafts are excluded from snapshots.
5. Use the model tab's sample draw. Show winner probabilities, Elo difference,
   median and P80 duration, and missing-history warnings. Create a draft and
   approve it only after review. The sample contains fictional participants.
6. Mark one approved match started and request an explicit duration repair using
   that match's actual ID. Show the proposed schedule before approving. Confirm
   its court and start remain fixed. Allow several minutes for local inference.
   Also demonstrate Repair without the AI assistant for an explicit duration
   update or court closure. This path works without local model inference.
   Inspect the draft comparison and download its JSON before approval. Explain
   the difference between changed starts, courts and duration-only updates.
   Propose a closure outside all match slots and inspect its input change even
   though no match moves. Discard an unwanted draft and confirm that the
   approved timetable stays active.
7. Ask the scoring question and inspect its page 5 source quote. Explain that
   provenance checking is separate from semantic correctness. Show the literal
   quote and download the rule-answer JSON. Edit the question to demonstrate
   that an earlier answer is hidden until another lookup.
8. Demonstrate completed-round advancement with example_finals_input.json via
   the command line, then show the app's results table and manual fixture mappings.
   Create a completed-round preview and use it as a draft. Confirm the old round
   stays active until approval and the completed round and results are archived.
   Correct a result before approval and show that a fresh preview is required.
   Optional ML next-round forecasts need discipline and round on every target.
   Partial-round previews use projected durations and have no publication path.
9. Download a trial pack from the evaluation panel. Show the original approved
   event and timing template with blank observed times. Explain how a completed
   log is compared with that original schedule after play. Demonstrate the
   actual-timings table with blank observations, partial CSV download and frozen
   reference JSON. Export a resumable log and reopen it in a fresh session.
   Label any demonstration observations as synthetic. Complete the sample log,
   evaluate it directly and export its report. Edit an observation and show
   that the previous report disappears until reevaluation.
10. Present EVALUATION_REPORT.md and both baseline comparison expanders. Explain
    that discipline-plus-round has lower median MAE, while model P80 has lower
    simulated delay at higher reserved time than its padded baseline. Include
    the absence of demonstrated historical gains from winner weighting. Inspect
    the rule/agent evidence viewer and its original extra-live failures. Keep
    fixed-decision checks distinct from live model interpretation.
11. Finish by saving a new snapshot or restoring the original demonstration
    snapshot. Preserve downloaded backups outside the Cloud environment.

Useful commands for reproducing stored evidence include
`python eval_by_discipline.py`, `python eval_rag_holdout.py`,
`python eval_agent_matrix.py` and `python live_eval.py` from the virtual
environment. Live evaluations are slow and stored reports may be preferable
when presentation time is limited. Say explicitly when showing stored results.

For the resource-independent CI selections, use `python -m pytest -c pytest-core.ini -q`
and `python -m pytest -c pytest-ui.ini -q`. The UI selection mocks assistant
responses and excludes seven model-dependent UI tests. Keep these regression
results distinct from real-model interpretation or retrieval-quality evidence.
