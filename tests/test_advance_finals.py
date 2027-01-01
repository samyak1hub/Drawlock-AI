from copy import deepcopy
import pytest
from advance_finals import advance_finals
from verifier import verify_schedule


def setup():
    fixture = {'feeders':{'a':{'side_a':['alice'],'side_b':['amy']},
                          'b':{'side_a':['bob'],'side_b':['ben']},
                          'c':{'side_a':['alice'],'side_b':['cara']},
                          'd':{'side_a':['dan'],'side_b':['dee']}},
               'finals':{'single':{'feeders':['a','b'],'duration':20},
                         'mixed':{'feeders':['c','d'],'duration':20}}}
    problem = {'courts':['A','B'], 'rest':10, 'horizon':200, 'matches':[
        {'id':k,'players':v['side_a']+v['side_b'],'duration':20} for k,v in fixture['feeders'].items()]}
    published = [dict(id='a',court='A',start=0,end=20), dict(id='b',court='B',start=0,end=20),
                 dict(id='c',court='A',start=30,end=50), dict(id='d',court='B',start=30,end=50)]
    results = {k:dict(winner='a',end=20 if k in ('a','b') else 50) for k in fixture['feeders']}
    return problem,published,fixture,results


def test_finalists_and_shared_player_rest():
    problem,published,fixture,results=setup()
    original=deepcopy((problem,published,fixture,results))
    output=advance_finals(problem,published,fixture,results,50)
    assert (problem,published,fixture,results)==original
    assert output['draft']['status']=='OPTIMAL'
    matches={m['id']:m for m in output['problem']['matches']}
    assert matches['single']['players']==['alice','bob']
    assert matches['mixed']['players']==['alice','dan']
    assert not verify_schedule(output['problem'],output['draft']['matches'])
    slots=sorted(output['draft']['matches'],key=lambda m:m['start'])
    assert slots[0]['start']>=60 and slots[1]['start']>=slots[0]['end']+10


def test_reject_incomplete_and_inconsistent_results():
    p,s,f,r=setup()
    missing=dict(r);missing.pop('a')
    with pytest.raises(ValueError,match='every feeder'):
        advance_finals(p,s,f,missing,50)
    bad=deepcopy(r);bad['a']['end']=35
    with pytest.raises(ValueError,match='conflict'):
        advance_finals(p,s,f,bad,50)
    bad=deepcopy(r);bad['d']['end']=51
    with pytest.raises(ValueError,match='future'):
        advance_finals(p,s,f,bad,50)
    bad=deepcopy(f);bad['feeders']['a']['side_a']=['stranger']
    with pytest.raises(ValueError,match='Participants'):
        advance_finals(p,s,bad,r,50)


def test_quarterfinals_to_semifinals_to_final():
    from advance_finals import advance_stage
    from event_store import parse_backup
    import json

    players = ['p1','p2','p3','p4','p5','p6','p7','p8']
    feeders = {f'q{i}': {'side_a':[players[2*i]], 'side_b':[players[2*i+1]]} for i in range(4)}
    problem = {'courts':['A','B'], 'rest':10, 'horizon':300,
               'matches':[{'id':k,'players':v['side_a']+v['side_b'],'duration':20} for k,v in feeders.items()]}
    slots = [dict(id=f'q{i}', court=['A','B'][i%2], start=(i//2)*20, end=(i//2)*20+20) for i in range(4)]
    results = {m['id']:{'winner':'a','end':m['end']} for m in slots}
    fixture = {'feeders':feeders, 'next_matches':{
        'sf1':{'feeders':['q0','q1'],'duration':20}, 'sf2':{'feeders':['q2','q3'],'duration':20}}}
    semis = advance_stage(problem, slots, fixture, results, 40)
    assert semis['draft']['status'] == 'OPTIMAL'
    assert {tuple(m['players']) for m in semis['problem']['matches']} == {('p1','p3'),('p5','p7')}
    backup = {'version':1,'problem':semis['problem'],'published':semis['draft']['matches'],'started':[]}
    restored = parse_backup(json.dumps(backup).encode())
    semi_feeders = {m['id']:{'side_a':[m['players'][0]],'side_b':[m['players'][1]]} for m in restored['problem']['matches']}
    semi_results = {m['id']:{'winner':'a','end':m['end']} for m in restored['published']}
    now = max(m['end'] for m in restored['published'])
    final = advance_stage(restored['problem'], restored['published'],
                          {'feeders':semi_feeders,'next_matches':{'final':{'feeders':['sf1','sf2'],'duration':25}}},
                          semi_results, now)
    assert final['problem']['matches'][0]['players'] == ['p1','p5']
    assert not verify_schedule(final['problem'], final['draft']['matches'])
    assert len(final['problem']['prior']) == 6


def test_reject_ambiguous_stage_schema():
    from advance_finals import advance_stage
    p,s,f,r=setup()
    f['next_matches'] = deepcopy(f['finals'])
    with pytest.raises(ValueError, match='exactly one'):
        advance_stage(p,s,f,r,50)
