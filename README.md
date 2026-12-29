# DrawLock scheduling and duration prototype

Set up Python 3.12 with `python -m venv .venv` and install dependencies using `.venv/bin/pip install -r requirements.txt`. Run `.venv/bin/python scheduler.py example_schedule.json` for a verified schedule and `.venv/bin/python -m pytest -q` for checks.

The scheduler accepts a JSON problem with unique court IDs, a minute horizon, a rest period, optional notice and closures, prior player finishes, and known-participant matches. See `example_schedule.json` for its format and `scheduler.py` for optional fields. Times are integer minutes on one timeline and intervals are half-open. A feasible result passes `verifier.py` before it is returned. The solver reports its status and best bound. Unknown or infeasible problems have no schedule.

The scheduler currently handles known participants and fixed estimated durations. An overrun requires providing the updated prior finish and re-solving the remaining matches. It does not yet select feeder matches or handle uncertain finalists. It also does not yet minimize edits to a published schedule.

Run `.venv/bin/python train_duration.py` with `timed_matches.csv` present to rebuild the duration artifact and validation metrics. `predict_duration.predict_duration` accepts a pandas DataFrame with discipline, round and pre-match elo_gap. It returns P50 and calibrated P80 in minutes. Scores, winners and actual durations are not input features. The artifact is loaded with joblib and must come from a trusted source. Use ceiling when converting its predictions to scheduler minutes.

Training uses pre-2023 data, 2023 for calibration and 2024 for validation. The 2025 test partition remains reserved. Calibration is empirical and coverage can change under tournament dependence or distribution shift. Elo features assume results up to the previous day are available. The 21 selected elite tournament editions and data-matching process limit generalization. Confirm source rights and duration semantics before distribution or deployment.
