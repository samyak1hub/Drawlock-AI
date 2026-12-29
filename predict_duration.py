"""Predict durations from pre-match features with a trained duration artifact."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


def predict_duration(matches, artifact_path=None):
    """Accept a DataFrame with discipline, round and pre-match elo_gap columns."""
    required = ['discipline', 'round', 'elo_gap']
    if any(column not in matches for column in required) or matches[required].isna().any().any():
        raise ValueError('discipline, round and elo_gap are required')
    elo = pd.to_numeric(matches['elo_gap'], errors='raise')
    if not np.isfinite(elo).all():
        raise ValueError('elo_gap must be finite')
    path = artifact_path or Path(__file__).resolve().parent / 'duration_models.joblib'
    artifact = joblib.load(path)
    inputs = matches.assign(abs_elo_gap=elo.abs())[['discipline', 'round', 'abs_elo_gap']]
    p50 = np.maximum(0, artifact['models']['0.5'].predict(inputs))
    p80 = np.maximum(p50, artifact['models']['0.8'].predict(inputs) + artifact['p80_correction_minutes'])
    return pd.DataFrame({'p50_minutes': p50, 'p80_minutes': p80}, index=matches.index)
