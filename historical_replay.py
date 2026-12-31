"""Score frozen forecasts and replay complete historical semifinal brackets."""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, mean_pinball_loss

from predict_duration import predict_duration
from workflow import simulate_event

ROOT = Path(__file__).resolve().parent


def forecast_fixture(fixture, features, winner_model, *, include_details=False):
    """Populate a copy of the fixture from pre-match feeder features only."""
    ids = list(fixture["feeders"])
    inputs = pd.DataFrame.from_dict(features, orient="index").loc[ids]
    durations = predict_duration(inputs)
    probabilities = winner_model.predict_proba(inputs[["elo_gap"]])[:, 1]
    feeders = {
        key: dict(fixture["feeders"][key], probability_a=float(probability),
                  planned_duration=max(1, math.ceil(durations.at[key, "p80_minutes"])))
        for key, probability in zip(ids, probabilities)
    }
    if include_details:
        for key in ids:
            feeders[key]['median_duration'] = float(durations.at[key, 'p50_minutes'])
            feeders[key]['elo_gap'] = float(inputs.at[key, 'elo_gap'])
    return dict(fixture, feeders=feeders)


def replay_edition(rows, allowances, winner_model):
    """Use completed brackets to identify eligible disciplines and replay feeders."""
    feeders, finals, features, scenario = {}, {}, {}, {}
    for discipline, matches in rows.groupby("discipline"):
        semis = matches[matches["round"].eq("SF")].sort_values("bwf_match_id")
        final = matches[matches["round"].eq("Final")]
        if len(semis) != 2 or len(final) != 1:
            continue
        winners = set(np.where(semis.a_won.eq(1), semis.side_a, semis.side_b))
        if winners != {final.iloc[0].side_a, final.iloc[0].side_b}:
            continue
        ids = []
        for row in semis.itertuples():
            key = str(row.bwf_match_id)
            ids.append(key)
            features[key] = dict(discipline=discipline, round="SF", elo_gap=row.elo_gap)
            feeders[key] = dict(side_a=row.side_a.split("|"), side_b=row.side_b.split("|"),
                                probability_a=0.5, planned_duration=allowances[discipline])
            scenario[key] = dict(winner="a" if row.a_won else "b", duration=int(row.duration_minutes))
        finals[discipline] = dict(feeders=ids, duration=allowances[discipline])
    if len(finals) < 2:
        return None
    fixture = dict(courts=["A", "B"], rest=60, horizon=480, feeders=feeders, finals=finals)
    learned = forecast_fixture(fixture, features, winner_model)
    results = {}
    for name, inputs, policy in (
        ("uniform_historical_p80", fixture, "uniform"),
        ("uniform_model_p80", learned, "uniform"),
        ("weighted_model_p80", learned, "weighted"),
    ):
        result = simulate_event(inputs, scenario, policy)
        draft = result.get("publication")
        results[name] = dict(
            status=result["status"],
            publication_minute=draft["time"] if draft else None,
            publication_violations=result.get("publication_violations"),
            final_plan_end=(result.get("final_draft") or {}).get("makespan"),
        )
    return dict(disciplines=list(finals), results=results)


def main():
    matches = pd.read_csv(ROOT / "matches.csv")
    timed = pd.read_csv(ROOT / "timed_matches.csv")
    train = matches[matches.split.eq("train")]
    test = matches[matches.split.eq("test")]
    winner_model = LogisticRegression().fit(train[["elo_gap"]], train.a_won)
    probability = winner_model.predict_proba(test[["elo_gap"]])[:, 1]
    elo = 1 / (1 + 10 ** (-test.elo_gap / 400))
    historical = timed[timed.split.eq("train")]
    later = timed[timed.split.eq("test")]
    predicted = predict_duration(later)
    quantiles = historical.groupby("discipline").duration_minutes.quantile(0.8)
    duration = later.duration_minutes
    report = dict(
        winner_matches=len(test),
        winner={name: dict(log_loss=log_loss(test.a_won, values),
                           brier=brier_score_loss(test.a_won, values))
                for name, values in [("logistic_elo", probability), ("raw_elo", elo)]},
        duration_matches=len(later),
        duration={name: dict(mae=mean_absolute_error(duration, median),
                             p80_pinball=mean_pinball_loss(duration, upper, alpha=0.8),
                             p80_coverage=float((duration <= upper).mean()))
                  for name, median, upper in [
                      ("model", predicted.p50_minutes, predicted.p80_minutes),
                      ("discipline", later.discipline.map(historical.groupby("discipline").duration_minutes.median()),
                       later.discipline.map(quantiles)),
                  ]},
        replay={edition: replay_edition(rows, quantiles.map(math.ceil).to_dict(), winner_model)
                for edition, rows in later.groupby("edition")},
    )
    (ROOT / "historical_results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
