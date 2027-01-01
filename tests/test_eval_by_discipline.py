import pandas as pd
import pytest
from eval_by_discipline import DISCIPLINES, duration_breakdown


def test_discipline_baseline_uses_training_only_and_retains_indexes():
    rows=[]
    for discipline in DISCIPLINES:
        for split, value in [('train',10),('train',20),('test',100)]:
            rows.append({'split':split,'discipline':discipline,'round':'SF',
                         'elo_gap':0,'duration_minutes':value,'edition':split+' edition'})
    data=pd.DataFrame(rows,index=range(100,100+len(rows)))
    def predictor(test):
        assert len(test)==5
        return pd.DataFrame({'p50_minutes':90,'p80_minutes':110},index=test.index)
    result=duration_breakdown(data,predictor)
    for values in result.values():
        assert values['training_matches']==2 and values['test_matches']==1
        assert values['model']['mae_minutes']==10
        assert values['model']['p80_coverage_count']==1
        assert values['discipline_baseline']['mae_minutes']==85
        assert values['discipline_baseline']['p80_coverage_count']==0


def test_incomplete_discipline_data_is_reported():
    data=pd.DataFrame([{'split':'train','discipline':'MS'}, {'split':'test','discipline':'MS'}])
    with pytest.raises(ValueError,match='all five'):
        duration_breakdown(data)
