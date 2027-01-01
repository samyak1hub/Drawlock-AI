"""Paired, independent two-court sessions from held-out match records."""
import json
import math
from pathlib import Path

import pandas as pd

from predict_duration import predict_duration
from scheduler import schedule
from verifier import verify_schedule

ROOT = Path(__file__).resolve().parent


def simulate_delays(problem, plan, actual):
    """Keep court and announced order. Delay starts only when required."""
    if verify_schedule(problem, plan):
        raise ValueError("Invalid initial schedule")
    definitions = {m["id"]: m for m in problem["matches"]}
    courts, ready, played, delays = {}, {}, [], []
    for slot in sorted(plan, key=lambda x: x["start"]):
        key, court = slot["id"], slot["court"]
        players = definitions[key]["players"]
        start = max(slot["start"], courts.get(court, 0), *(ready.get(p, 0) for p in players))
        end = start + actual[key]
        delays.append(start - slot["start"])
        played.append(dict(slot, start=start, end=end))
        courts[court] = end
        for player in players:
            ready[player] = end + problem["rest"]
    observed = dict(problem, matches=[dict(m, duration=actual[m["id"]]) for m in definitions.values()])
    errors = verify_schedule(observed, played)
    if errors:
        raise RuntimeError(errors)
    return dict(matches=len(plan), late_starts=sum(d > 0 for d in delays),
                delay_minutes=sum(delays), reserved_minutes=sum(m["duration"] for m in definitions.values()),
                planned_finish=max(s["end"] for s in plan), actual_finish=max(courts.values()))


def evaluate(data):
    train = data[data.split.eq("train")]
    test = data[data.split.eq("test")].copy()
    if train.empty or test.empty:
        raise ValueError('Nonempty training and test partitions are required')
    if pd.to_datetime(train.date).max() >= pd.to_datetime(test.date).min():
        raise ValueError('Training records must precede the test period')
    forecasts = predict_duration(test[["discipline", "round", "elo_gap"]])
    if not forecasts.index.equals(test.index):
        raise ValueError('Predictions must retain test row indexes')
    methods = ["discipline_p80", "discipline_plus_two", "discipline_round_p80",
               "discipline_round_plus_two", "model_p50", "model_p80"]
    test["discipline_p80"] = test.discipline.map(train.groupby("discipline").duration_minutes.quantile(.8))
    test["discipline_plus_two"] = test.discipline_p80 + 2
    grouped = train.groupby(['discipline', 'round']).duration_minutes.quantile(.8)
    test['discipline_round_p80'] = [grouped.get((r.discipline, r.round), r.discipline_p80)
                                    for r in test.itertuples()]
    test['discipline_round_plus_two'] = test.discipline_round_p80 + 2
    test["model_p50"] = forecasts.p50_minutes
    test["model_p80"] = forecasts.p80_minutes
    sessions = []
    for (edition, stage), rows in test.groupby(["edition", "round"]):
        rows = rows.sort_values("bwf_match_id")
        for offset in range(0, len(rows), 8):
            batch = rows.iloc[offset:offset + 8]
            actual = {str(r.bwf_match_id): int(r.duration_minutes) for r in batch.itertuples()}
            results = {}
            for method in methods:
                matches = [dict(id=str(r.bwf_match_id), players=(r.side_a + "|" + r.side_b).split("|"),
                                duration=max(1, math.ceil(getattr(r, method)))) for r in batch.itertuples()]
                problem = dict(matches=matches, rest=60, courts=["A", "B"], horizon=2400)
                draft = schedule(problem)
                if draft["status"] != "OPTIMAL":
                    raise RuntimeError(draft["status"])
                results[method] = simulate_delays(problem, draft["matches"], actual)
            sessions.append(dict(edition=edition, stage=stage, batch=offset // 8, results=results))
    totals = {method: {key: sum(s["results"][method][key] for s in sessions)
                       for key in sessions[0]["results"][method]} for method in methods}
    if any(t["matches"] != len(test) for t in totals.values()):
        raise ValueError("Incomplete holdout coverage")
    editions = {}
    for edition in sorted(test.edition.unique()):
        subset = [s for s in sessions if s['edition'] == edition]
        editions[str(edition)] = {method: {key: sum(s['results'][method][key] for s in subset)
                                          for key in totals[method]} for method in methods}
    paired = {}
    for baseline in methods:
        if baseline == 'model_p80':
            continue
        deltas = [s['results']['model_p80']['delay_minutes'] - s['results'][baseline]['delay_minutes']
                  for s in sessions]
        paired[baseline] = dict(model_lower_delay_sessions=sum(d < 0 for d in deltas),
                                equal_delay_sessions=sum(d == 0 for d in deltas),
                                model_higher_delay_sessions=sum(d > 0 for d in deltas),
                                model_minus_baseline_delay_minutes=sum(deltas))
    return dict(session_count=len(sessions), totals=totals, sessions=sessions,
                editions=editions, paired_model_p80=paired,
                limitations='Reused historical holdout grouped into simulated sessions of up to eight matches by edition and round. Each method can produce a different verified schedule. Recorded durations are replayed with fixed announced court/order and delayed starts. No venue disruptions or complete event timelines are modeled. Session outcomes share editions and are not independent samples. All total fields, including finish times, sum across separate sessions. Baselines use training rows only; frozen model calibration is unchanged. No causal or significance claim.')


if __name__ == "__main__":
    report = evaluate(pd.read_csv(ROOT / "timed_matches.csv"))
    print(report["session_count"], report["totals"])
    (ROOT / "delay_results.json").write_text(json.dumps(report, indent=2) + "\n")
