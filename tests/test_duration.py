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
    pd.testing.assert_frame_equal(predict_duration(matches.assign(elo_gap='-20'),path),result)


def test_missing_and_nonfinite_features_rejected(tmp_path):
    with pytest.raises(ValueError):
        predict_duration(pd.DataFrame({'discipline': ['MS']}), tmp_path / 'unused')
    with pytest.raises(ValueError):
        predict_duration(pd.DataFrame({'discipline': ['MS'], 'round': ['Final'],
                                       'elo_gap': [float('inf')]}), tmp_path / 'unused')


class ScalarModel:
    def predict(self, inputs):
        return 40.


class InvalidShapeModel:
    def predict(self, inputs):
        return np.zeros((len(inputs), 1))


def test_invalid_categories_types_and_ambiguous_rows_rejected_before_loading(tmp_path):
    row={'discipline':'MS','round':'Final','elo_gap':20}
    for change in ({'discipline':'unknown'},{'round':'R64'},{'elo_gap':True},{'elo_gap':1+2j},{'elo_gap':pd.Timestamp('2025-01-01')}):
        with pytest.raises(ValueError):
            predict_duration(pd.DataFrame([dict(row,**change)]),tmp_path/'unused')
    for frame in (pd.DataFrame(columns=row),pd.DataFrame([row,row],index=[1,1]),
                  pd.DataFrame([['MS','MS','Final',20]],columns=['discipline','discipline','round','elo_gap'])):
        with pytest.raises(ValueError,match='unique'):
            predict_duration(frame,tmp_path/'unused')


def test_invalid_forecast_shapes_and_nonfinite_outputs_are_rejected(tmp_path):
    frame=pd.DataFrame([dict(discipline='MS',round='Final',elo_gap=20)])
    for model in (ScalarModel(),InvalidShapeModel(),ConstantModel(float('nan')),ConstantModel(float('inf')),ConstantModel(True),ConstantModel(1+2j)):
        path=tmp_path/'bad-output.joblib'
        joblib.dump({'models':{'0.5':model,'0.8':ConstantModel(40)},'p80_correction_minutes':2},path)
        with pytest.raises(ValueError):
            predict_duration(frame,path)


def test_invalid_calibration_and_artifact_structure_are_rejected(tmp_path):
    frame=pd.DataFrame([dict(discipline='MS',round='Final',elo_gap='20')])
    models={'0.5':ConstantModel(30),'0.8':ConstantModel(40)}
    invalid=[{}, {'models':{'0.5':ConstantModel(30)},'p80_correction_minutes':0}]
    invalid += [{'models':models,'p80_correction_minutes':value} for value in (True,float('nan'),float('inf'),'2')]
    invalid += [{'models':{'0.5':ConstantModel(30),'0.8':ConstantModel(1e308)},'p80_correction_minutes':1e308}]
    for artifact in invalid:
        path=tmp_path/'bad-calibration.joblib';joblib.dump(artifact,path)
        with pytest.raises(ValueError):
            predict_duration(frame,path)
