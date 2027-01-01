import json
import sqlite3

import pytest

from event_store import list_snapshots, load_snapshot, save_snapshot
from scheduler import schedule


def test_snapshot_round_trip_and_rejects_corruption(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'tournaments.sqlite3'))
    problem = {'courts':['A'], 'rest':20, 'horizon':120,
               'matches':[{'id':'m1','players':['A','B'],'duration':30}]}
    published = schedule(problem)['matches']
    identifier = save_snapshot('Day one', problem, published, ['m1'])
    problem['matches'][0]['duration'] = 99
    assert list_snapshots()[0]['id'] == identifier
    restored = load_snapshot(identifier)
    assert restored['problem']['matches'][0]['duration'] == 30
    assert restored['published'] == published
    assert restored['started'] == ['m1']
    second = save_snapshot('Day one', restored['problem'], restored['published'], [])
    assert second != identifier
    assert len(list_snapshots()) == 2
    with sqlite3.connect(tmp_path/'tournaments.sqlite3') as connection:
        bad = dict(restored)
        bad['published'] = [dict(published[0], end=31)]
        connection.execute('UPDATE snapshots SET state = ? WHERE id = ?', (json.dumps(bad), identifier))
    with pytest.raises(ValueError, match='verification'):
        load_snapshot(identifier)


def test_started_match_requires_approved_schedule(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'tournaments.sqlite3'))
    problem = {'courts':['A'], 'rest':0, 'horizon':100,
               'matches':[{'id':'m1','players':['A','B'],'duration':30}]}
    with pytest.raises(ValueError, match='approved'):
        save_snapshot('Invalid', problem, [], ['m1'])


def test_backup_round_trip_and_validation():
    from event_store import parse_backup
    problem = {'courts':['A'], 'rest':10, 'horizon':120,
               'matches':[{'id':'m1','players':['A','B'],'duration':30}]}
    published = schedule(problem)['matches']
    event = {'version':1, 'problem':problem, 'published':published, 'started':['m1']}
    assert parse_backup(json.dumps(event).encode()) == event
    for invalid in (b'{', b'[]', b'\xff', json.dumps(dict(event, version=True)).encode(),
                    json.dumps(dict(event, started=['missing'])).encode(), b' ' * (2*1024*1024+1)):
        with pytest.raises(ValueError):
            parse_backup(invalid)
    corrupted = dict(event, published=[dict(published[0], end=31)])
    with pytest.raises(ValueError, match='verification'):
        parse_backup(json.dumps(corrupted).encode())


def test_recorded_results_survive_snapshot_and_backup(tmp_path,monkeypatch):
    from pathlib import Path
    from event_store import parse_backup
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'events.sqlite3'))
    example=json.loads((Path(__file__).parents[1]/'example_finals_input.json').read_text())
    entry={'fixture':example['fixture'],'results':{'a':example['results']['a']}}
    identifier=save_snapshot('Results',example['problem'],example['published'],[],result_entry=entry)
    restored=load_snapshot(identifier)
    assert restored['result_entry']==entry
    assert parse_backup(json.dumps(restored).encode())==restored
    invalid=json.loads(json.dumps(restored))
    invalid['result_entry']['fixture']['feeders']['a']['side_a']=['wrong player']
    with pytest.raises(ValueError,match='participants'):
        parse_backup(json.dumps(invalid).encode())
    invalid=json.loads(json.dumps(restored))
    invalid['result_entry']['results']['a']['end']=True
    with pytest.raises(ValueError,match='result'):
        parse_backup(json.dumps(invalid).encode())
