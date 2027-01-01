from copy import deepcopy
import pytest
from scheduler import schedule
from verifier import verify_schedule
from manual_repair import propose_repair


def setup():
    p = {'courts':['A','B'],'rest':10,'horizon':200,'matches':[
        {'id':'a','players':['x','y'],'duration':20},
        {'id':'b','players':['x','z'],'duration':20}]}
    return p,schedule(p)['matches']


def test_duration_and_notice_repair_preserve_running_slot_and_inputs():
    p,slots=setup()
    original=deepcopy((p,slots))
    running=next(m for m in slots if m['id']=='a')
    output=propose_repair(p,slots,['a'],[{'kind':'duration','id':'a','duration':35}],now=25)
    assert (p,slots)==original
    repaired={m['id']:m for m in output['result']['matches']}
    assert repaired['a']['start']==running['start'] and repaired['a']['court']==running['court']
    assert repaired['b']['start']>=repaired['a']['end']+10
    assert not verify_schedule(output['problem'],output['result']['matches'],started_ids=['a'])


def test_closure_conflicting_with_running_match_is_infeasible():
    p,slots=setup()
    running=slots[0]
    output=propose_repair(p,slots,[running['id']],
                         [{'kind':'closure','court':running['court'],'start':running['start'],'end':running['end']}])
    assert output['result']['status']=='INFEASIBLE'


def test_invalid_changes_are_rejected_and_notice_cannot_move_backwards():
    p,slots=setup()
    for changes in ([{'kind':'duration','id':'unknown','duration':30}],
                    [{'kind':'duration','id':'a','duration':30.5}],
                    [{'kind':'closure','court':'A','start':20,'end':10}],
                    [{'kind':'unknown'}],[]):
        with pytest.raises(ValueError):
            propose_repair(p,slots,[],changes)
    p['notice']=10
    for now in (9,-1,True,10.5):
        with pytest.raises(ValueError):
            propose_repair(p,slots,[],[],now=now)
