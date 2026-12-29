"""Fit P50/P80 duration forecasts using a chronological calibration split."""
import json
import math
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_pinball_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parent
FEATURES = ['discipline', 'round', 'abs_elo_gap']


def build_model(quantile):
    preprocessor = ColumnTransformer([
        ('categorical', OneHotEncoder(handle_unknown='ignore'), ['discipline', 'round']),
        ('numeric', 'passthrough', ['abs_elo_gap']),
    ])
    estimator = GradientBoostingRegressor(
        loss='quantile', alpha=quantile, n_estimators=100,
        max_depth=2, min_samples_leaf=20, random_state=42,
    )
    return make_pipeline(preprocessor, estimator)


def features(data):
    return data.assign(abs_elo_gap=data.elo_gap.abs())[FEATURES]


def metrics(observed, predicted, quantile):
    return {
        'pinball_loss': float(mean_pinball_loss(observed, predicted, alpha=quantile)),
        'coverage': float(np.mean(observed <= predicted)),
        **({'mae_minutes': float(mean_absolute_error(observed, predicted))} if quantile == 0.5 else {}),
    }


def main():
    data = pd.read_csv(ROOT / 'timed_matches.csv', parse_dates=['date'])
    required = ['duration_minutes', 'elo_gap', 'discipline', 'round', 'split', 'date', 'edition']
    if data[required].isna().any().any() or data.groupby('edition').split.nunique().max() != 1:
        raise ValueError('Missing values or tournament split across partitions')
    train = data[data.split == 'train']
    validation = data[data.split == 'validation']
    test = data[data.split == 'test']
    if not (train.date.max() < validation.date.min() and validation.date.max() < test.date.min()):
        raise ValueError('Split is not chronological')
    editions = validation.groupby('edition').date.min().sort_values()
    midpoint = len(editions) // 2
    calibration = validation[validation.edition.isin(editions.index[:midpoint])]
    evaluation = validation[validation.edition.isin(editions.index[midpoint:])]
    if calibration.empty or evaluation.empty or calibration.date.max() >= evaluation.date.min():
        raise ValueError('Validation requires ordered, non-overlapping tournament groups')
    models = {str(q): build_model(q).fit(features(train), train.duration_minutes) for q in (0.5, 0.8)}
    residuals = np.sort(calibration.duration_minutes.to_numpy() - models['0.8'].predict(features(calibration)))
    rank = math.ceil((len(residuals) + 1) * 0.8)
    if rank > len(residuals):
        raise ValueError('Insufficient calibration observations')
    correction = float(residuals[rank - 1])
    p50 = np.maximum(0, models['0.5'].predict(features(evaluation)))
    raw_p80 = models['0.8'].predict(features(evaluation))
    p80 = np.maximum(p50, raw_p80 + correction)
    baseline50 = evaluation.discipline.map(train.groupby('discipline').duration_minutes.quantile(0.5)).fillna(train.duration_minutes.quantile(0.5))
    baseline80 = evaluation.discipline.map(train.groupby('discipline').duration_minutes.quantile(0.8)).fillna(train.duration_minutes.quantile(0.8))
    result = {
        'counts': {'train': len(train), 'calibration': len(calibration), 'validation_evaluation': len(evaluation), 'reserved_test': len(test)},
        'calibration_editions': editions.index[:midpoint].tolist(),
        'evaluation_editions': editions.index[midpoint:].tolist(),
        'p80_correction_minutes': correction,
        'uncalibrated_crossing_count': int(np.sum(raw_p80 < p50)),
        'calibrated_crossing_count': int(np.sum(p80 < p50)),
        'validation_evaluation': {
            'baseline_p50': metrics(evaluation.duration_minutes, baseline50, 0.5),
            'baseline_p80': metrics(evaluation.duration_minutes, baseline80, 0.8),
            'model_p50': metrics(evaluation.duration_minutes, p50, 0.5),
            'model_p80_calibrated': metrics(evaluation.duration_minutes, p80, 0.8),
            'model_p80_uncalibrated': metrics(evaluation.duration_minutes, raw_p80, 0.8),
        },
        'note': 'Calibration is empirical and tournament-level dependence or future distribution shift can affect coverage.',
    }
    joblib.dump({'models': models, 'p80_correction_minutes': correction}, ROOT / 'duration_models.joblib')
    (ROOT / 'duration_validation.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
