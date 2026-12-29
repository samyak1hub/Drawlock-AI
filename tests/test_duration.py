import joblib
import numpy as np
import pandas as pd
import pytest

from predict_duration import predict_duration


class ConstantModel:
    def __init__(self, value):
        self.value = value

    def predict(self, inputs):
        return np.full(len(inputs), self.value)


def test_predictions_clamp_crossing_and_keep_index(tmp_path):
    path = tmp_path / 'model.joblib'
    joblib.dump({'models': {'0.5': ConstantModel(40), '0.8': ConstantModel(30)},
                 'p80_correction_minutes': 2}, path)
    matches = pd.DataFrame({'discipline': ['MS'], 'round': ['Final'], 'elo_gap': [-20]}, index=[7])
    result = predict_duration(matches, path)
    assert result.loc[7, 'p50_minutes'] == 40
    assert result.loc[7, 'p80_minutes'] == 40


def test_missing_and_nonfinite_features_rejected(tmp_path):
    with pytest.raises(ValueError):
        predict_duration(pd.DataFrame({'discipline': ['MS']}), tmp_path / 'unused')
    with pytest.raises(ValueError):
        predict_duration(pd.DataFrame({'discipline': ['MS'], 'round': ['Final'],
                                       'elo_gap': [float('inf')]}), tmp_path / 'unused')
