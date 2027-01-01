"""Evaluate frozen duration and winner predictions by badminton discipline."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, mean_pinball_loss
from predict_duration import predict_duration

ROOT = Path(__file__).resolve().parent
DISCIPLINES = ('MS','WS','MD','WD','XD')


def duration_breakdown(data, predictor=predict_duration):
    train = data[data.split == 'train']
    test = data[data.split == 'test'].copy()
    if not set(DISCIPLINES) <= set(train.discipline) or not set(DISCIPLINES) <= set(test.discipline):
        raise ValueError('Training and test data must cover all five disciplines')
    predictions = predictor(test[['discipline','round','elo_gap']])
    if not predictions.index.equals(test.index):
        raise ValueError('Predictions must retain test row indexes')
    test['p50'] = predictions.p50_minutes
    test['p80'] = predictions.p80_minutes
    medians = train.groupby('discipline').duration_minutes.median()
    upper = train.groupby('discipline').duration_minutes.quantile(.8)
    rows = {}
    for discipline in DISCIPLINES:
        group = test[test.discipline == discipline]
        observed = group.duration_minutes
        baseline50 = np.full(len(group), medians[discipline])
        baseline80 = np.full(len(group), upper[discipline])
        def metrics(median, p80):
            return {'mae_minutes':float(mean_absolute_error(observed,median)),
                    'p80_pinball':float(mean_pinball_loss(observed,p80,alpha=.8)),
                    'p80_coverage_count':int((observed <= p80).sum()),
                    'p80_coverage':float((observed <= p80).mean()),
                    'mean_p80_minutes':float(np.mean(p80))}
        rows[discipline] = {'test_matches':len(group), 'training_matches':int((train.discipline == discipline).sum()),
                            'test_editions':int(group.edition.nunique()),
                            'model':metrics(group.p50,group.p80),
                            'discipline_baseline':metrics(baseline50,baseline80)}
    return rows


def winner_breakdown(data):
    train = data[data.split == 'train']
    test = data[data.split == 'test'].copy()
    if not set(DISCIPLINES) <= set(test.discipline):
        raise ValueError('Test data must cover all five disciplines')
    model = LogisticRegression().fit(train[['elo_gap']],train.a_won)
    test['model_probability'] = model.predict_proba(test[['elo_gap']])[:,1]
    test['elo_probability'] = 1/(1+10**(-test.elo_gap/400))
    rows={}
    for discipline in DISCIPLINES:
        group=test[test.discipline==discipline]
        def metrics(probability):
            return {'log_loss':float(log_loss(group.a_won,probability,labels=[0,1])),
                    'brier':float(brier_score_loss(group.a_won,probability))}
        rows[discipline] = {'test_matches':len(group),'test_editions':int(group.edition.nunique()),
                            'model':metrics(group.model_probability), 'raw_elo':metrics(group.elo_probability)}
    return rows


def main():
    timed=pd.read_csv(ROOT/'timed_matches.csv')
    matches=pd.read_csv(ROOT/'matches.csv')
    report={'duration':duration_breakdown(timed),'winner':winner_breakdown(matches),
            'limitations':'Descriptive analysis of reserved chronological test sets. Duration records span only four test editions. Disciplines and events are not independent random samples. Subgroup comparisons are exploratory, with no causal or statistical significance claim.'}
    (ROOT/'discipline_results.json').write_text(json.dumps(report,indent=2)+'\n')
    for d,row in report['duration'].items():
        print(d,row['test_matches'],round(row['model']['mae_minutes'],2),round(row['discipline_baseline']['mae_minutes'],2),round(row['model']['p80_coverage'],3))


if __name__ == '__main__':
    main()
