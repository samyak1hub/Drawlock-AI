"""Compare frozen forecasts against training-only duration baselines."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_pinball_loss

from predict_duration import predict_duration

ROOT = Path(__file__).resolve().parent


def compare(data, predictor=predict_duration):
    train = data[data['split'].eq('train')]
    test = data[data['split'].eq('test')].copy()
    if train.empty or test.empty:
        raise ValueError('Nonempty training and test partitions are required')
    if pd.to_datetime(train.date).max() >= pd.to_datetime(test.date).min():
        raise ValueError('Training records must precede the test period')
    if not np.isfinite(data.duration_minutes).all() or (data.duration_minutes <= 0).any():
        raise ValueError('Observed durations must be positive and finite')
    predictions = predictor(test[['discipline', 'round', 'elo_gap']])
    if not predictions.index.equals(test.index):
        raise ValueError('Predictions must retain test row indexes')
    if (not np.isfinite(predictions[['p50_minutes', 'p80_minutes']]).all().all()
        or (predictions.p50_minutes < 0).any() or (predictions.p80_minutes < predictions.p50_minutes).any()):
        raise ValueError('Invalid duration forecasts')
    estimates = {'model': (predictions.p50_minutes.to_numpy(), predictions.p80_minutes.to_numpy())}
    fallback = 0
    for name, fields in [('discipline', ['discipline']), ('discipline_round', ['discipline', 'round'])]:
        grouped = train.groupby(fields).duration_minutes
        medians, uppers = grouped.median(), grouped.quantile(.8)
        p50, p80 = [], []
        for row in test.itertuples():
            key = row.discipline if len(fields) == 1 else (row.discipline, row.round)
            if key not in medians:
                fallback += name == 'discipline_round'
                prior = train[train.discipline.eq(row.discipline)].duration_minutes
                if prior.empty:
                    prior = train.duration_minutes
                p50.append(prior.median())
                p80.append(prior.quantile(.8))
            else:
                p50.append(medians[key])
                p80.append(uppers[key])
        estimates[name] = (np.array(p50), np.array(p80))
    estimates['discipline_round_plus_two'] = (estimates['discipline_round'][0], estimates['discipline_round'][1] + 2)

    def metrics(mask):
        observed = test.duration_minutes.to_numpy()[mask]
        return {name: {'mae_minutes': float(mean_absolute_error(observed, median[mask])),
                       'p80_pinball': float(mean_pinball_loss(observed, upper[mask], alpha=.8)),
                       'coverage_count': int((observed <= upper[mask]).sum()),
                       'coverage': float((observed <= upper[mask]).mean()),
                       'mean_allowance_minutes': float(upper[mask].mean())}
                for name, (median, upper) in estimates.items()}

    if test.edition.isna().any():
        raise ValueError('Every test match requires an edition')
    sensitivity = {}
    if test.edition.nunique() > 1:
        for edition in sorted(test.edition.unique()):
            retained = test.edition.ne(edition).to_numpy()
            scores = metrics(retained)
            sensitivity[str(edition)] = {
                'retained_matches': int(retained.sum()),
                'model_minus_baseline': {
                    name: {field: scores['model'][field] - baseline[field]
                           for field in ('mae_minutes', 'p80_pinball', 'mean_allowance_minutes')}
                    for name, baseline in scores.items() if name != 'model'
                },
            }

    return {'training_matches': len(train), 'test_matches': len(test),
            'training_through': str(train.date.max()), 'test_from': str(test.date.min()),
            'discipline_round_fallback_matches': int(fallback),
            'leave_one_edition_out': sensitivity,
            'overall': metrics(np.ones(len(test), dtype=bool)),
            'editions': {str(edition): {'matches': int(mask.sum()), 'methods': metrics(mask)}
                         for edition in sorted(test.edition.unique())
                         for mask in [test.edition.eq(edition).to_numpy()]},
            'limitations': 'Descriptive comparison on the existing chronological holdout. Baseline quantiles use training rows only; the frozen model also uses its existing calibration partition. No retraining or tuning was performed here. Few tournament editions and reused development evidence preclude a new independent confirmation or statistical significance claim. This measures duration forecasts, not scheduling benefit.'}


if __name__ == '__main__':
    report = compare(pd.read_csv(ROOT / 'timed_matches.csv'))
    (ROOT / 'duration_comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report['overall'], indent=2))
