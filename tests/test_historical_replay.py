import numpy as np
import pandas as pd

import historical_replay


def test_model_forecasts_feed_scheduler_without_changing_source(monkeypatch):
    class Winner:
        def predict_proba(self, inputs):
            assert inputs.to_dict("list") == {"elo_gap": [100]}
            return np.array([[0.2, 0.8]])

    def predict(inputs):
        assert list(inputs.columns) == ["discipline", "round", "elo_gap"]
        return pd.DataFrame({"p80_minutes": [42.1]}, index=inputs.index)

    monkeypatch.setattr(historical_replay, "predict_duration", predict)
    fixture = {"feeders": {"sf": {"probability_a": .5, "planned_duration": 40}}}
    features = {"sf": {"discipline": "MS", "round": "SF", "elo_gap": 100}}
    updated = historical_replay.forecast_fixture(fixture, features, Winner())
    assert updated["feeders"]["sf"] == {"probability_a": .8, "planned_duration": 43}
    assert fixture["feeders"]["sf"]["planned_duration"] == 40
