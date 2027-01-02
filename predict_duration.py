"""Predict durations from pre-match features with a trained duration artifact."""
from pathlib import Path
from numbers import Real

import joblib
import numpy as np
import pandas as pd


def predict_duration(matches, artifact_path=None):
    """Accept a DataFrame with discipline, round and pre-match elo_gap columns."""
    if not isinstance(matches, pd.DataFrame) or matches.empty or not matches.columns.is_unique or not matches.index.is_unique:
        raise ValueError('Provide a nonempty DataFrame with unique columns and row indexes')
    required = ['discipline', 'round', 'elo_gap']
    if any(column not in matches for column in required) or matches[required].isna().any().any():
        raise ValueError('discipline, round and elo_gap are required')
    if not matches['discipline'].isin(('MS','WS','MD','WD','XD')).all():
        raise ValueError('Unsupported badminton discipline')
    if not matches['round'].isin(('R32','R16','QF','SF','Final')).all():
        raise ValueError('Unsupported badminton round')
    if matches['elo_gap'].map(lambda value: isinstance(value, (bool, np.bool_)) or not isinstance(value, (Real, str))).any():
        raise ValueError('elo_gap must contain finite real numbers')
    elo = pd.to_numeric(matches['elo_gap'], errors='raise')
    if not np.isfinite(elo).all():
        raise ValueError('elo_gap must be finite')
    path = artifact_path or Path(__file__).resolve().parent / 'duration_models.joblib'
    artifact = joblib.load(path)
    models = artifact.get('models') if isinstance(artifact, dict) else None
    correction = artifact.get('p80_correction_minutes') if isinstance(artifact, dict) else None
    if not isinstance(models, dict) or any(not callable(getattr(models.get(q), 'predict', None)) for q in ('0.5','0.8')):
        raise ValueError('Duration artifact requires P50 and P80 prediction models')
    if isinstance(correction, (bool, np.bool_)) or not isinstance(correction, Real) or not np.isfinite(correction):
        raise ValueError('Duration calibration correction must be a finite real number')
    inputs = matches.assign(abs_elo_gap=elo.abs())[['discipline', 'round', 'abs_elo_gap']]
    forecasts = []
    for q in ('0.5','0.8'):
        raw = np.asarray(models[q].predict(inputs))
        if raw.shape != (len(matches),) or np.iscomplexobj(raw) or raw.dtype.kind == 'b':
            raise ValueError('Duration models must return one real prediction per match')
        try:
            values = raw.astype(float)
        except (ValueError, TypeError) as exc:
            raise ValueError('Duration model predictions must be numeric') from exc
        if not np.isfinite(values).all():
            raise ValueError('Duration model predictions must be finite')
        forecasts.append(values)
    p50 = np.maximum(0, forecasts[0])
    with np.errstate(over='ignore', invalid='ignore'):
        calibrated = forecasts[1] + float(correction)
    if not np.isfinite(calibrated).all():
        raise ValueError('Calibrated duration predictions must be finite')
    p80 = np.maximum(p50, calibrated)
    return pd.DataFrame({'p50_minutes': p50, 'p80_minutes': p80}, index=matches.index)
