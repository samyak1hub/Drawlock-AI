import io
import json
import sqlite3
from zipfile import ZipFile
import pytest

from event_store import save_snapshot, parse_backup, load_snapshot
from scheduler import schedule
from snapshot_bundle import build_bundle


def source():
    p={'courts':['A'],'rest':10,'horizon':100,'matches':[{'id':'a','players':['x','y'],'duration':20}]}
    return p,schedule(p)['matches']


def test_bundle_restores_events_and_results_into_fresh_storage(tmp_path,monkeypatch):
    from event_store import list_snapshots
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'source.sqlite3'))
    p,slots=source()
    entry={'fixture':{'feeders':{'a':{'side_a':['x'],'side_b':['y']}}},'results':{'a':{'winner':'a','end':20}}}
    save_snapshot('../Round é',p,slots,['a'],result_entry=entry)
    save_snapshot('Draft setup',p,[],[])
    bundle=build_bundle()
    assert len(list_snapshots())==2
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'restored.sqlite3'))
    with ZipFile(io.BytesIO(bundle)) as archive:
        manifest=json.loads(archive.read('index.json'))
        assert manifest['version']==1 and len(manifest['snapshots'])==2
        for item in manifest['snapshots']:
            assert item['file'].startswith('events/') and '..' not in item['file']
            event=parse_backup(archive.read(item['file']))
            restored_id=save_snapshot(item['name'],event['problem'],event['published'],event['started'],result_entry=event.get('result_entry'))
            assert load_snapshot(restored_id)==event
        assert len(list_snapshots())==2
        assert any(load_snapshot(s['id']).get('result_entry')==entry for s in list_snapshots())


def test_corrupt_snapshot_aborts_complete_bundle(tmp_path,monkeypatch):
    database=tmp_path/'snapshots.sqlite3'
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(database))
    p,slots=source()
    save_snapshot('Good',p,slots,[])
    bad=save_snapshot('Bad',p,slots,[])
    with sqlite3.connect(database) as connection:
        connection.execute('UPDATE snapshots SET state = ? WHERE id = ?',('{',bad))
    with pytest.raises(ValueError):
        build_bundle()


def test_empty_and_oversized_bundles_are_rejected(tmp_path,monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'snapshots.sqlite3'))
    with pytest.raises(ValueError,match='at least one'):
        build_bundle()
    p,slots=source()
    save_snapshot('One',p,slots,[])
    monkeypatch.setattr('snapshot_bundle.MAX_SNAPSHOTS',0)
    with pytest.raises(ValueError,match='at most'):
        build_bundle()
    monkeypatch.setattr('snapshot_bundle.MAX_SNAPSHOTS',100)
    monkeypatch.setattr('snapshot_bundle.MAX_TOTAL_BYTES',1)
    with pytest.raises(ValueError,match='bundle limit'):
        build_bundle()
