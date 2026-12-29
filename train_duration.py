"""Train duration quantiles on the existing temporal split and evaluate validation."""
import json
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
DATA = ROOT / 'timed_matches.csv'
FEATURES = ['discipline', 'round', 'abs_elo_gap']

def main():
    data = pd.read_csv(DATA, parse_dates=['date'])
    required = ['duration_minutes', 'elo_gap', 'discipline', 'round', 'split', 'date', 'edition']
    if data[required].isna().any().any():
        raise ValueError('Required columns contain missing values')
    if data.groupby('edition')['split'].nunique().max() != 1:
        raise ValueError('Tournament edition appears in multiple splits')
    train = data[data['split'] == 'train'].copy()
    val = data[data['split'] == 'validation'].copy()
    test = data[data['split'] == 'test']
    if not (train.date.max() < val.date.min() and val.date.max() < test.date.min()):
        raise ValueError('Split is not chronological')
    for part in (train, val):
        part['abs_elo_gap'] = part.elo_gap.abs()
    result = {'counts': {'train': len(train), 'validation': len(val), 'reserved_test': len(test)},
              'features': FEATURES, 'validation': {}}
    models = {}
    for q in (0.5, 0.8):
        baseline = train.groupby('discipline').duration_minutes.quantile(q)
        predictions = val.discipline.map(baseline).fillna(train.duration_minutes.quantile(q)).to_numpy()
        prep = ColumnTransformer([('categorical', OneHotEncoder(handle_unknown='ignore'), ['discipline', 'round']),
                                  ('numeric', 'passthrough', ['abs_elo_gap'])])
        model = make_pipeline(prep, GradientBoostingRegressor(loss='quantile', alpha=q, n_estimators=100,
                                                              max_depth=2, min_samples_leaf=20, random_state=42))
        model.fit(train[FEATURES], train.duration_minutes)
        model_predictions = model.predict(val[FEATURES])
        models[str(q)] = model
        for name, values in [('discipline_baseline', predictions), ('gradient_boosting', model_predictions)]:
            metrics = {'pinball_loss': float(mean_pinball_loss(val.duration_minutes, values, alpha=q)),
                       'coverage': float(np.mean(val.duration_minutes <= values))}
            if q == 0.5:
                metrics['mae_minutes'] = float(mean_absolute_error(val.duration_minutes, values))
            result['validation'].setdefault(name, {})[str(q)] = metrics
        result['validation'].setdefault('crossing_check', {})[str(q)] = model_predictions
    values = result['validation'].pop('crossing_check')
    result['quantile_crossing_fraction'] = float(np.mean(values['0.5'] > values['0.8']))
    # Preserve models trained exclusively on training partition; test remains unopened.
    joblib.dump(models, ROOT / 'duration_models.joblib')
    (ROOT / 'duration_validation.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))

if __name__ == '__main__':
    main()
