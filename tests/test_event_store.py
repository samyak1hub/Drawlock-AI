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


def backup_event():
    problem={'courts':['A'],'rest':10,'horizon':100,
             'matches':[{'id':'m','players':['álîce','bob'],'duration':30}]}
    return {'version':1,'problem':problem,'published':[{'id':'m','court':'A','start':0,'end':30}],'started':[]}


def test_compact_backup_round_trips_under_limit_when_pretty_json_would_fail(monkeypatch):
    from event_store import encode_backup, parse_backup
    from trial_pack import build_trial_pack
    from io import BytesIO
    from zipfile import ZipFile
    state=backup_event()
    compact=json.dumps(state,ensure_ascii=False,separators=(',',':')).encode()
    pretty=json.dumps(state,ensure_ascii=False,indent=2).encode()
    assert len(pretty)>len(compact)
    monkeypatch.setattr('event_store.MAX_BACKUP_BYTES',len(compact))
    encoded=encode_backup(state)
    assert encoded==compact and parse_backup(encoded)==state
    with pytest.raises(ValueError,match='2 MB'):
        parse_backup(pretty)
    with ZipFile(BytesIO(build_trial_pack(state))) as archive:
        assert parse_backup(archive.read('approved-event.json'))==state


def test_backup_parser_and_encoder_reject_nonfinite_and_deep_json(monkeypatch):
    from event_store import encode_backup, parse_backup
    state=backup_event();state['problem']['annotation']=float('nan')
    with pytest.raises(ValueError,match='nonfinite'):
        parse_backup(json.dumps(state).encode())
    with pytest.raises(ValueError):
        encode_backup(state)
    with pytest.raises(ValueError):
        parse_backup(b'['*1100+b']'*1100)
    invalid_unicode=backup_event();invalid_unicode['problem']['annotation']='\ud800'
    with pytest.raises(ValueError):
        parse_backup(json.dumps(invalid_unicode).encode())
    def too_deep(value):
        raise RecursionError('nested state')
    monkeypatch.setattr('event_store.deepcopy',too_deep)
    with pytest.raises(ValueError,match='Invalid backup'):
        parse_backup(json.dumps(backup_event()).encode())
    with pytest.raises(ValueError,match='prepare snapshot'):
        state=backup_event()
        save_snapshot('Nested',state['problem'],state['published'],[])


def test_unrestorable_snapshot_is_rejected_before_database_write(tmp_path,monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'snapshots.sqlite3'))
    state=backup_event()
    first=save_snapshot('First',state['problem'],state['published'],[])
    monkeypatch.setattr('event_store.MAX_BACKUP_BYTES',10)
    with pytest.raises(ValueError,match='2 MB'):
        save_snapshot('Too large',state['problem'],state['published'],[])
    assert [row['id'] for row in list_snapshots()]==[first]
