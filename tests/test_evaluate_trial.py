from copy import deepcopy
import pytest
from evaluate_trial import evaluate, read_actual


def event():
    return {'version':1,'started':[], 'problem':{'courts':['A'],'rest':10,'horizon':150,
        'matches':[{'id':'a','players':['x','y'],'duration':20},{'id':'b','players':['x','z'],'duration':20}]},
        'published':[{'id':'a','court':'A','start':0,'end':20},{'id':'b','court':'A','start':30,'end':50}]}


def test_observed_overrun_and_rest_violation_are_reported():
    approved=event();before=deepcopy(approved)
    rows=[{'id':'a','court':'A','actual_start':0,'actual_end':30},
          {'id':'b','court':'A','actual_start':35,'actual_end':55}]
    report=evaluate(approved,rows)
    assert approved==before
    assert report['late_starts']==1 and report['total_late_minutes']==5
    assert report['duration_allowance_mae_minutes']==5
    assert any(v['code']=='player_rest' for v in report['violations'])


def test_reject_incomplete_duplicate_and_fractional_logs(tmp_path):
    row={'id':'a','court':'A','actual_start':0,'actual_end':20}
    for rows in ([row],[row,row],[dict(row,actual_start=.5)]):
        with pytest.raises(ValueError): evaluate(event(),rows)
    file=tmp_path/'actual.csv'
    file.write_text('id,court,actual_start,actual_end\na,A,0,20.5\n')
    with pytest.raises(ValueError):read_actual(file)
    file.write_text('id,court,actual_start,actual_end\na,A,0,20\n')
    assert read_actual(file)==[row]
