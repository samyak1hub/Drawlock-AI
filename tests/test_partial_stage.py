from copy import deepcopy
import pytest
from advance_finals import preview_partial_stage
from verifier import verify_schedule


def example():
    feeders = {'a':{'side_a':['alice'],'side_b':['amy']}, 'b':{'side_a':['bob'],'side_b':['ben']},
               'c':{'side_a':['alice'],'side_b':['cara']}, 'd':{'side_a':['dan'],'side_b':['dee']}}
    problem = {'courts':['A','B'], 'rest':10, 'horizon':200,
               'matches':[{'id':k,'players':v['side_a']+v['side_b'],'duration':20} for k,v in feeders.items()]}
    slots = [dict(id='a',court='A',start=0,end=20),dict(id='b',court='B',start=0,end=20),
             dict(id='c',court='A',start=40,end=60),dict(id='d',court='B',start=40,end=60)]
    fixture = {'feeders':feeders,'next_matches':{'final1':{'feeders':['a','b'],'duration':20},
                                                  'final2':{'feeders':['c','d'],'duration':20}}}
    results = {'a':{'winner':'a','end':20},'b':{'winner':'a','end':20}}
    return problem,slots,fixture,results


def test_preview_preserves_future_slots_and_player_conflicts():
    p,s,f,r = example()
    original=deepcopy((p,s,f,r))
    output=preview_partial_stage(p,s,f,r,20)
    assert original==(p,s,f,r)
    assert output['preview_only'] and output['deferred']==['final2']
    matches={m['id']:m for m in output['draft']['matches']}
    assert (matches['c']['start'],matches['c']['court'])==(40,'A')
    assert (matches['d']['start'],matches['d']['court'])==(40,'B')
    assert matches['final1']['start']>=70
    assert not verify_schedule(output['problem'],output['draft']['matches'])


def test_partial_refuses_unfinished_started_and_overrun():
    p,s,f,r=example()
    with pytest.raises(ValueError,match='started or is overdue'):
        preview_partial_stage(p,s,f,r,45)
    late=deepcopy(r); late['a']['end']=35
    with pytest.raises(ValueError,match='conflict'):
        preview_partial_stage(p,s,f,late,35)


def test_partial_rejects_unsafe_brackets_and_missing_matches():
    p,s,f,r=example()
    bad=deepcopy(f);bad['next_matches']['final2']['feeders']=['c','c']
    with pytest.raises(ValueError,match='exactly one'):
        preview_partial_stage(p,s,bad,r,20)
    with pytest.raises(ValueError,match='some, but not all'):
        preview_partial_stage(p,s,f,{},20)
    with pytest.raises(ValueError,match='exactly the feeders'):
        preview_partial_stage(p,s[:-1],f,r,20)


def test_running_projection_preserves_start_court_and_rest():
    p,s,f,r=example()
    output=preview_partial_stage(p,s,f,r,45,running={'c':65,'d':60})
    entries={m['id']:m for m in output['draft']['matches']}
    assert (entries['c']['start'],entries['c']['court'],entries['c']['end']) == (40,'A',65)
    assert (entries['d']['start'],entries['d']['court'],entries['d']['end']) == (40,'B',60)
    assert entries['final1']['start'] >= 75
    assert not verify_schedule(output['problem'],output['draft']['matches'],started_ids=['c','d'])
    assert output['preview_only'] and output['deferred'] == ['final2']


def test_running_requires_valid_explicit_future_estimate():
    p,s,f,r=example()
    for running in ({'c':45,'d':60},{'c':True,'d':60},{'c':60},{'a':60,'c':60,'d':60},
                    {'unknown':60}, {'c':250,'d':60}):
        with pytest.raises(ValueError):
            preview_partial_stage(p,s,f,r,45,running=running)
    with pytest.raises(ValueError,match='Invalid projected end'):
        preview_partial_stage(p,s,f,r,20,running={'c':60})


def test_running_overrun_conflicting_with_reserved_feeder_is_refused():
    p,s,f,r=example()
    s[3] = dict(s[3], court='A', start=70, end=90)
    with pytest.raises(ValueError,match='conflict'):
        preview_partial_stage(p,s,f,r,45,running={'c':75})


def test_repair_moves_future_feeder_and_preserves_running_match():
    p,s,f,r=example()
    s[3] = dict(s[3], court='A', start=70, end=90)
    with pytest.raises(ValueError,match='conflict'):
        preview_partial_stage(p,s,f,r,45,running={'c':75})
    output=preview_partial_stage(p,s,f,r,45,running={'c':75},repair_future=True)
    assert output['draft']['status'] in ('OPTIMAL','FEASIBLE')
    matches={m['id']:m for m in output['draft']['matches']}
    assert (matches['c']['start'],matches['c']['court'],matches['c']['end']) == (40,'A',75)
    assert matches['d'] != s[3]
    assert [row['id'] for row in output['changed_future']] == ['d']
    assert not verify_schedule(output['problem'],output['draft']['matches'],started_ids=['c'])
    assert output['preview_only']


def test_repair_keeps_completed_predecessor_finish():
    p,s,f,r=example()
    p['matches'][3]['predecessors']=['b']
    s[3] = dict(s[3],start=25,end=45)
    s[2] = dict(s[2],start=40,end=60)
    # The predecessor finishes later than originally scheduled, so repair must
    # not place its successor before the actual finish even for different players.
    r['b']['end']=25
    out=preview_partial_stage(p,s,f,r,25,repair_future=True)
    assert out['draft']['status'] in ('OPTIMAL','FEASIBLE')
    assert next(m for m in out['draft']['matches'] if m['id']=='d')['start'] >= 25


def test_repair_refuses_conflicts_between_running_and_completed():
    p,s,f,r=example()
    r['a']['end']=45
    with pytest.raises(ValueError,match='conflict'):
        preview_partial_stage(p,s,f,r,45,running={'c':75,'d':60},repair_future=True)


def test_partial_preview_schedules_two_byes_with_future_feeders_reserved():
    p,s,f,r = example()
    f['next_matches']['bye-match'] = {'feeders':[], 'bye_teams':[['fresh-a'],['fresh-b']], 'duration':20}
    original = deepcopy((p,s,f,r))
    output = preview_partial_stage(p,s,f,r,20)
    assert (p,s,f,r) == original
    assert output['deferred'] == ['final2']
    assert next(m for m in output['problem']['matches'] if m['id']=='bye-match')['players'] == ['fresh-a','fresh-b']
    assert not verify_schedule(output['problem'],output['draft']['matches'])
    assert output['preview_only']


def test_partial_validates_unresolved_target_team_sizes_and_durations():
    p,s,f,r = example()
    f['feeders']['d']['side_a'].append('extra')
    p['matches'][3]['players'].append('extra')
    with pytest.raises(ValueError, match='same team size'):
        preview_partial_stage(p,s,f,r,20)
    p,s,f,r = example()
    f['next_matches']['final2']['duration'] = -1
    with pytest.raises(ValueError, match='positive whole'):
        preview_partial_stage(p,s,f,r,20)
