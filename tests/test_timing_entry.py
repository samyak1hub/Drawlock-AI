from copy import deepcopy
import pytest
from timing_entry import timing_csv
from evaluate_trial import parse_actual_csv, evaluate


def event():
    return {'problem':{'courts':['A'],'rest':10,'horizon':100,
                       'matches':[{'id':'a,1','players':['x','y'],'duration':20},{'id':'b','players':['x','z'],'duration':20}]},
            'published':[{'id':'a,1','court':'A','start':0,'end':20},{'id':'b','court':'A','start':30,'end':50}], 'started':[]}


def test_partial_csv_preserves_blanks_and_running_match_start():
    rows=[dict(id='a,1',court='A',actual_start=0.,actual_end=None),dict(id='b',court='A',actual_start=float('nan'),actual_end=None)]
    result=timing_csv(rows,event())
    assert result['completed']==0 and result['total']==2
    assert '"a,1",A,0,' in result['csv']
    assert 'b,A,,\r\n' in result['csv']
    with pytest.raises(ValueError):
        parse_actual_csv(result['csv'])


def test_completed_csv_round_trips_to_frozen_reference_evaluation():
    reference=event();before=deepcopy(reference)
    rows=[dict(id=m['id'],court=m['court'],actual_start=float(m['start']),actual_end=float(m['end'])) for m in reference['published']]
    result=timing_csv(rows,reference)
    assert result['completed']==result['total']==2
    report=evaluate(reference,parse_actual_csv(result['csv']))
    assert report['late_starts']==0 and report['violations']==[]
    assert reference==before
    rows[0]['actual_end']=30
    rows[1].update(actual_start=35,actual_end=55)
    recorded=timing_csv(rows,reference)
    violations=evaluate(reference,parse_actual_csv(recorded['csv']))['violations']
    assert any(v['code']=='player_rest' for v in violations)
    assert reference==before


def test_invalid_times_ids_and_courts_are_rejected():
    base=[dict(id=m['id'],court=m['court'],actual_start=m['start'],actual_end=m['end']) for m in event()['published']]
    for change in (dict(actual_start=.5),dict(actual_end=True),dict(actual_end=-1),dict(actual_end=float('inf')),
                   dict(actual_start=None),dict(actual_end=0),dict(court='unknown'),dict(id='unknown')):
        rows=deepcopy(base);rows[0].update(change)
        with pytest.raises(ValueError):
            timing_csv(rows,event())
    for rows in (base[:1],[base[0],base[0]]):
        with pytest.raises(ValueError):
            timing_csv(rows,event())
