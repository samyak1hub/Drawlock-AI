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
    forecasts = predict_duration(test[["discipline", "round", "elo_gap"]])
    methods = ["discipline_p80", "discipline_plus_two", "model_p50", "model_p80"]
    test["discipline_p80"] = test.discipline.map(train.groupby("discipline").duration_minutes.quantile(.8))
    test["discipline_plus_two"] = test.discipline_p80 + 2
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
    return dict(session_count=len(sessions), totals=totals, sessions=sessions)


if __name__ == "__main__":
    report = evaluate(pd.read_csv(ROOT / "timed_matches.csv"))
    print(report["session_count"], report["totals"])
    (ROOT / "delay_results.json").write_text(json.dumps(report, indent=2) + "\n")
