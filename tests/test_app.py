from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")



@pytest.fixture(autouse=True)
def isolated_snapshot_storage(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path / 'ui-snapshots.sqlite3'))


def button(at, label):
    return next(item for item in at.button if item.label == label)


def test_generate_and_approve_schedule():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    button(app, "Generate schedule").click().run()
    assert not app.exception
    assert app.session_state["pending"]
    assert not app.session_state["published"]
    button(app, "Approve draft").click().run()
    assert not app.exception
    assert app.session_state["published"]
    assert app.session_state["pending"] is None


def test_natural_language_repair_requires_approval():
    import event_store
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, "Generate schedule").click().run()
    button(app, "Approve draft").click().run()
    original = list(app.session_state["published"])
    app.text_area[0].set_value("Close Court 1 from minute 0 to 15")
    app.run()
    response = {"action": "repair", "changes": [{"kind": "closure", "court": "Court 1", "start": 0, "end": 15}]}
    from copy import deepcopy
    from scheduler import schedule
    problem = deepcopy(app.session_state["problem"])
    problem.setdefault("closures", []).append({"court": "Court 1", "start": 0, "end": 15})
    response["result"] = schedule(problem, published_schedule=original)
    response.update(violations=[], error="", requires_approval=True)
    with patch("rules_agent.natural_agent.invoke", return_value={"response": response}):
        button(app, "Ask DrawLock").click().run()
    assert not app.exception
    assert app.session_state["published"] == original
    assert app.session_state["pending"]
    assert not event_store.list_snapshots()
    with patch("event_store.save_snapshot", side_effect=OSError("disk full")):
        button(app, "Approve draft").click().run()
        assert any("Approval was not applied" in error.value for error in app.error)
        assert app.session_state["pending"] and app.session_state["published"] == original
    button(app, "Approve draft").click().run()
    assert app.session_state["problem"]["closures"][-1]["end"] == 15
    saved, = event_store.list_snapshots()
    assert saved["name"] == "Before schedule repair"
    assert event_store.load_snapshot(saved["id"])["published"] == original


def test_rules_display_source_page():
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(t for t in app.text_input if t.label == "Your question").set_value("How many points?")
    app.run()
    response = {"answer": "21 points", "citations": [{"title": "BWF Laws", "page": 5, "url": "https://example.org/rules.pdf"}]}
    with patch("rules_agent.natural_agent.invoke", return_value={"response": response}):
        button(app, "Find an answer").click().run()
    assert not app.exception
    assert any("BWF Laws" in m.value and "page 5" in m.value for m in app.text)


def test_regeneration_preserves_started_match():
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, "Generate schedule").click().run()
    button(app, "Approve draft").click().run()
    entry = app.session_state["published"][0]
    app.multiselect[0].set_value([entry["id"]]).run()
    button(app, "Generate schedule").click().run()
    assert not app.exception
    draft = {match["id"]: match for match in app.session_state["pending"]["matches"]}
    assert draft[entry["id"]]["start"] == entry["start"]
    assert draft[entry["id"]]["court"] == entry["court"]


@pytest.mark.local_models
def test_duration_and_feeder_controls():
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, "Estimate duration").click().run()
    assert not app.exception
    assert any("P80 allowance" in element.value for element in app.markdown)
    button(app, "Rank feeders").click().run()
    assert not app.exception
    assert any("expected_removed" in dataframe.value.columns for dataframe in app.dataframe)


def test_snapshot_reopens_approved_schedule(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'tournaments.sqlite3'))
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Generate schedule').click().run()
    button(app, 'Approve draft').click().run()
    published = list(app.session_state['published'])
    button(app, 'Save snapshot').click().run()
    assert not app.exception
    fresh = AppTest.from_file(APP, default_timeout=30).run()
    assert fresh.session_state['published'] == []
    button(fresh, 'Open snapshot').click().run()
    assert not fresh.exception
    assert fresh.session_state['published'] == published
    assert fresh.session_state['pending'] is None


@pytest.mark.local_models
def test_ml_forecast_can_be_reviewed_and_approved():
    app = AppTest.from_file(APP, default_timeout=90).run()
    button(app, 'Forecast and verify semifinals').click().run()
    assert not app.exception
    forecast = app.session_state['ml_forecast']['data']
    assert forecast['semifinal_draft']['status'] in ('OPTIMAL', 'FEASIBLE')
    assert all(0 <= feeder['probability_a'] <= 1 for feeder in forecast['fixture']['feeders'].values())
    assert all(feeder['planned_duration'] > 0 for feeder in forecast['fixture']['feeders'].values())
    forecast_tables = [table.value for table in app.dataframe if 'Median duration (min)' in table.value.columns]
    assert len(forecast_tables) == 1
    assert 'Elo difference (first − second)' in forecast_tables[0].columns
    assert all(forecast_tables[0]['Median duration (min)'] <= forecast_tables[0]['P80 duration (min)'])
    assert app.session_state['pending'] is None
    button(app, 'Use forecast as draft').click().run()
    assert app.session_state['pending']['matches'] == forecast['semifinal_draft']['matches']
    button(app, 'Approve draft').click().run()
    assert app.session_state['published'] == forecast['semifinal_draft']['matches']
    assert not app.exception
    first_match = app.session_state['published'][0]['id']
    app.multiselect[0].set_value([first_match]).run()
    button(app, 'Forecast and verify semifinals').click().run()
    assert button(app, 'Use forecast as draft').disabled


@pytest.mark.local_models
def test_forecast_save_reopen_repair_and_started_guard(tmp_path, monkeypatch):
    from copy import deepcopy
    from scheduler import schedule
    from verifier import verify_schedule

    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'state.sqlite3'))
    app = AppTest.from_file(APP, default_timeout=90).run()
    button(app, 'Forecast and verify semifinals').click().run()
    button(app, 'Use forecast as draft').click().run()
    button(app, 'Approve draft').click().run()
    original = deepcopy(app.session_state['published'])
    started = original[0]['id']
    app.multiselect[0].set_value([started]).run()
    button(app, 'Save snapshot').click().run()
    fresh = AppTest.from_file(APP, default_timeout=90).run()
    button(fresh, 'Open snapshot').click().run()
    assert fresh.session_state['published'] == original
    assert fresh.session_state['started'] == [started]
    button(fresh, 'Save setup').click().run()
    assert fresh.session_state['published'] == original
    assert fresh.session_state['started'] == [started]
    assert any('Cannot replace' in error.value for error in fresh.error)
    problem = deepcopy(fresh.session_state['problem'])
    match = next(m for m in problem['matches'] if m['id'] == started)
    match['duration'] += 10
    result = schedule(problem, published_schedule=original, started_ids=[started])
    request = f'Match {started} duration is {match["duration"]} minutes. Repair the schedule.'
    fresh.text_area[0].set_value(request).run()
    response = {'action':'repair', 'changes':[{'kind':'duration','id':started,'duration':match['duration']}],
                'result':result, 'violations':[], 'error':'', 'requires_approval':True}
    with patch('rules_agent.natural_agent.invoke', return_value={'response':response}):
        button(fresh, 'Ask DrawLock').click().run()
    assert fresh.session_state['published'] == original
    button(fresh, 'Approve draft').click().run()
    repaired = fresh.session_state['published']
    before = next(m for m in original if m['id'] == started)
    after = next(m for m in repaired if m['id'] == started)
    assert (after['start'],after['court']) == (before['start'],before['court'])
    assert not verify_schedule(fresh.session_state['problem'], repaired, started_ids=[started])
    assert not fresh.exception


@pytest.mark.local_models
def test_reopening_snapshot_clears_stale_forecast(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'state.sqlite3'))
    app = AppTest.from_file(APP, default_timeout=90).run()
    button(app, 'Save snapshot').click().run()
    button(app, 'Forecast and verify semifinals').click().run()
    assert app.session_state['ml_forecast']
    button(app, 'Open snapshot').click().run()
    assert 'ml_forecast' not in app.session_state
    assert not any(b.label == 'Use forecast as draft' for b in app.button)


@pytest.mark.local_models
def test_known_round_forecast_review_and_approval():
    app = AppTest.from_file(APP, default_timeout=90).run()
    next(r for r in app.radio if r.label == 'Draw type').set_value('Known participants').run()
    button(app, 'Forecast and verify semifinals').click().run()
    assert not app.exception
    forecast = app.session_state['ml_forecast']['data']
    assert {m['id'] for m in forecast['semifinal_problem']['matches']} == {'QF1', 'R16-1'}
    button(app, 'Use forecast as draft').click().run()
    assert not app.session_state['published']
    button(app, 'Approve draft').click().run()
    assert {m['id'] for m in app.session_state['published']} == {'QF1', 'R16-1'}


def test_finals_preview_from_recorded_semifinals(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Completed semifinals', example['problem'], example['published'], [])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    button(app, 'Create next-round preview').click().run()
    assert not app.exception
    preview = app.session_state['finals_preview']['output']
    assert preview['draft']['status'] in ('OPTIMAL', 'FEASIBLE')
    assert {m['id'] for m in preview['problem']['matches']} == {'single', 'mixed'}
    assert app.session_state['published'] == example['published']
    next(t for t in app.text_area if t.label == 'Confirmed winners and finish times JSON').set_value('{}').run()
    assert not any(b.label == 'Download next-round event JSON' for b in app.get('download_button'))


def test_incomplete_round_is_preview_only(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Semifinals', example['problem'], example['published'], [])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    results = {k:v for k,v in example['results'].items() if k in ('a','b')}
    next(t for t in app.text_area if t.label == 'Confirmed winners and finish times JSON').set_value(json.dumps(results)).run()
    next(n for n in app.number_input if n.label == 'Current time in event minutes').set_value(20).run()
    next(c for c in app.checkbox if c.label == 'Preview while the round is incomplete').check().run()
    button(app, 'Create next-round preview').click().run()
    assert not app.exception
    assert app.session_state['finals_preview']['output']['preview_only']
    assert not any(b.label == 'Use next-round preview as draft' for b in app.button)
    assert not any(b.label == 'Download next-round event JSON' for b in app.get('download_button'))
    assert app.session_state['published'] == example['published']


def test_running_feeder_preview_requires_explicit_projection(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Running', example['problem'], example['published'], ['c','d'])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    results = {k:v for k,v in example['results'].items() if k in ('a','b')}
    next(t for t in app.text_area if t.label == 'Confirmed winners and finish times JSON').set_value(json.dumps(results)).run()
    next(n for n in app.number_input if n.label == 'Current time in event minutes').set_value(35).run()
    next(c for c in app.checkbox if c.label == 'Preview while the round is incomplete').check().run()
    button(app, 'Create next-round preview').click().run()
    assert any('projected end times' in e.value for e in app.error)
    next(t for t in app.text_area if t.label == 'Running feeder projected end times JSON').set_value('{"c": 55, "d": 50}').run()
    button(app, 'Create next-round preview').click().run()
    assert not app.exception
    output=app.session_state['finals_preview']['output']
    assert output['preview_only']
    assert next(m for m in output['draft']['matches'] if m['id']=='c')['end']==55
    assert app.session_state['published']==example['published']
    assert not any(b.label == 'Download next-round event JSON' for b in app.get('download_button'))
    next(t for t in app.text_area if t.label == 'Running feeder projected end times JSON').set_value('{"c": 60, "d": 50}').run()
    assert not any('Exploratory preview only' in w.value for w in app.warning)


def test_partial_repair_preview_shows_changes_without_publishing(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    for item in example['published']:
        if item['id'] == 'd':
            item.update(court='A', start=70, end=90)
    save_snapshot('Running', example['problem'], example['published'], ['c'])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    results = {k:v for k,v in example['results'].items() if k in ('a','b')}
    next(t for t in app.text_area if t.label == 'Confirmed winners and finish times JSON').set_value(json.dumps(results)).run()
    next(n for n in app.number_input if n.label == 'Current time in event minutes').set_value(45).run()
    next(c for c in app.checkbox if c.label == 'Preview while the round is incomplete').check().run()
    next(t for t in app.text_area if t.label == 'Running feeder projected end times JSON').set_value('{"c": 75}').run()
    next(c for c in app.checkbox if c.label == 'Repair future feeder times if needed').check().run()
    button(app, 'Create next-round preview').click().run()
    assert not app.exception and not app.error
    output = app.session_state['finals_preview']['output']
    assert [x['id'] for x in output['changed_future']] == ['d']
    assert app.session_state['published'] == example['published']
    assert not any(b.label == 'Download next-round event JSON' for b in app.get('download_button'))


def test_result_table_does_not_invent_completed_matches(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example=json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Example', example['problem'],example['published'],[])
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Open snapshot').click().run()
    next(c for c in app.checkbox if c.label=='Enter results in a table').check().run()
    button(app,'Create next-round preview').click().run()
    assert any('every feeder' in e.value for e in app.error)
    assert 'finals_preview' not in app.session_state
    assert app.session_state['published']==example['published']


def test_completed_result_table_creates_verified_preview(tmp_path, monkeypatch):
    import hashlib
    import json
    from event_store import save_snapshot
    from verifier import verify_schedule
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example=json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Example',example['problem'],example['published'],[])
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Open snapshot').click().run()
    next(c for c in app.checkbox if c.label=='Enter results in a table').check().run()
    fixture_text=next(t.value for t in app.text_area if t.label=='Completed-round fixture JSON')
    key='results_'+hashlib.sha256((fixture_text+json.dumps(example['published'])).encode()).hexdigest()
    app.session_state[key]={'edited_rows':{i:{'winner':'a','end':example['results'][match_id]['end']}
                                          for i,match_id in enumerate(example['fixture']['feeders'])},
                            'added_rows':[],'deleted_rows':[]}
    app.run()
    button(app,'Create next-round preview').click().run()
    assert not app.exception and not app.error
    preview=app.session_state['finals_preview']['output']
    assert not verify_schedule(preview['problem'],preview['draft']['matches'])
    assert app.session_state['published']==example['published']


def test_table_results_reopen_in_new_session(tmp_path,monkeypatch):
    import hashlib
    import json
    from event_store import save_snapshot,load_snapshot,list_snapshots
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'events.sqlite3'))
    example=json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Original',example['problem'],example['published'],[])
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Open snapshot').click().run()
    next(c for c in app.checkbox if c.label=='Enter results in a table').check().run()
    fixture_text=next(t.value for t in app.text_area if t.label=='Completed-round fixture JSON')
    key='results_'+hashlib.sha256((fixture_text+json.dumps(example['published'])).encode()).hexdigest()
    app.session_state[key]={'edited_rows':{i:{'winner':'a','end':example['results'][match_id]['end']}
                                          for i,match_id in enumerate(example['fixture']['feeders'])},
                            'added_rows':[],'deleted_rows':[]}
    app.run()
    button(app,'Save snapshot').click().run()
    stored=load_snapshot(list_snapshots()[0]['id'])
    assert stored['result_entry']['results']==example['results']
    fresh=AppTest.from_file(APP,default_timeout=30).run()
    button(fresh,'Open snapshot').click().run()
    assert next(c for c in fresh.checkbox if c.label=='Enter results in a table').value
    button(fresh,'Create next-round preview').click().run()
    assert not fresh.exception and not fresh.error
    assert fresh.session_state['finals_preview']['output']['draft']['status'] in ('OPTIMAL','FEASIBLE')


def test_trial_upload_evaluates_against_approved_event():
    import csv
    from io import StringIO, BytesIO
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=list(app.session_state['published'])
    text=StringIO()
    writer=csv.DictWriter(text,fieldnames=['id','court','actual_start','actual_end'])
    writer.writeheader()
    for slot in original:
        writer.writerow({'id':slot['id'],'court':slot['court'],'actual_start':slot['start'],'actual_end':slot['end']})
    upload=BytesIO(text.getvalue().encode())
    uploader=st.file_uploader
    def supplied(label,*args,**kwargs):
        return upload if label=='Actual timing log CSV' else uploader(label,*args,**kwargs)
    with patch('streamlit.file_uploader',side_effect=supplied):
        app.run()
        button(app,'Evaluate actual timings').click().run()
        assert app.session_state['trial_report']['report']['late_starts']==0
        assert app.session_state['trial_report']['report']['violations']==[]
        assert app.session_state['published']==original
        assert not app.exception
        assert any(b.label=='Download trial report JSON' for b in app.get('download_button'))
        upload.seek(0)
        upload.truncate()
        upload.write(b'id,court,actual_start,actual_end\n')
        app.run()
        assert not any(b.label=='Download trial report JSON' for b in app.get('download_button'))


def test_trial_uses_uploaded_original_schedule(tmp_path,monkeypatch):
    import csv,json
    from copy import deepcopy
    from io import BytesIO,StringIO
    import streamlit as st
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'events.sqlite3'))
    example=json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    reference={'version':1,'problem':example['problem'],'published':example['published'],'started':[]}
    repaired=deepcopy(reference)
    for slot in repaired['published']:
        slot['start']+=20;slot['end']+=20
    save_snapshot('Repaired',repaired['problem'],repaired['published'],[])
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Open snapshot').click().run()
    log=StringIO();writer=csv.DictWriter(log,fieldnames=['id','court','actual_start','actual_end']);writer.writeheader()
    for slot in reference['published']:
        writer.writerow({'id':slot['id'],'court':slot['court'],'actual_start':slot['start']+5,'actual_end':slot['end']+5})
    files={'Actual timing log CSV':BytesIO(log.getvalue().encode()),
           'Original approved event JSON (optional)':BytesIO(json.dumps(reference).encode())}
    uploader=st.file_uploader
    with patch('streamlit.file_uploader',side_effect=lambda label,*a,**k: files[label] if label in files else uploader(label,*a,**k)):
        app.run()
        button(app,'Evaluate actual timings').click().run()
        report=app.session_state['trial_report']['report']
        assert report['late_starts']==4 and report['total_late_minutes']==20
        assert report['reference_event']['published']==reference['published']
        assert app.session_state['published']==repaired['published']
        assert not app.exception
        files['Original approved event JSON (optional)']=BytesIO(b'{}')
        app.run()
        assert not any(b.label=='Download trial report JSON' for b in app.get('download_button'))


@pytest.mark.local_models
def test_known_draw_table_forecast_and_input_invalidation():
    from verifier import verify_schedule
    app = AppTest.from_file(APP, default_timeout=90).run()
    next(x for x in app.radio if x.label == 'Draw type').set_value('Known participants').run()
    next(x for x in app.checkbox if x.label == 'Build the known-participant draw in a table').check().run()
    button(app, 'Forecast and verify semifinals').click().run()
    assert not app.exception
    assert app.session_state['ml_forecast']['mode'] == 'Known participants'
    next(x for x in app.number_input if x.label == 'Forecast minimum rest (minutes)').set_value(61).run()
    assert not any(x.label == 'Use forecast as draft' for x in app.button)
    button(app, 'Forecast and verify semifinals').click().run()
    button(app, 'Use forecast as draft').click().run()
    button(app, 'Approve draft').click().run()
    assert not app.exception
    assert app.session_state['problem']['rest'] == 61
    assert not verify_schedule(app.session_state['problem'], app.session_state['published'])
    next(x for x in app.text_input if x.label == 'Forecast event date (YYYY-MM-DD)').set_value('bad-date').run()
    assert button(app, 'Forecast and verify semifinals').disabled


def test_trial_pack_available_only_after_schedule_approval():
    app = AppTest.from_file(APP, default_timeout=30).run()
    def downloads():
        return [x.label for x in app.get('download_button')]
    assert 'Download trial pack before play' not in downloads()
    button(app, 'Generate schedule').click().run()
    assert 'Download trial pack before play' not in downloads()
    button(app, 'Approve draft').click().run()
    assert not app.exception
    assert 'Download trial pack before play' in downloads()


@pytest.mark.local_models
def test_next_round_real_ml_preview_and_stale_date(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    from verifier import verify_schedule
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    example['problem']['horizon'] = 480
    for target in example['fixture']['finals'].values():
        target.update(discipline='MS', round='Final')
    save_snapshot('Completed', example['problem'], example['published'], [])
    app = AppTest.from_file(APP, default_timeout=90).run()
    button(app, 'Open snapshot').click().run()
    next(x for x in app.text_area if x.label == 'Completed-round fixture JSON').set_value(json.dumps(example['fixture'])).run()
    next(x for x in app.checkbox if x.label == 'Use ML forecasts for confirmed next-round matches').check().run()
    button(app, 'Create next-round preview').click().run()
    assert not app.exception
    assert not app.error, [x.value for x in app.error]
    output = app.session_state['finals_preview']['output']
    assert set(output['forecasts']) == {'single','mixed'}
    assert not verify_schedule(output['problem'], output['draft']['matches'])
    assert app.session_state['published'] == example['published']
    assert any(x.label == 'Download next-round event JSON' for x in app.get('download_button'))
    next(x for x in app.text_input if x.label == 'Next-round event date (YYYY-MM-DD)').set_value('2026-07-13').run()
    assert not any(x.label == 'Download next-round event JSON' for x in app.get('download_button'))


def next_round_draft(tmp_path, monkeypatch):
    import json
    from event_store import save_snapshot
    monkeypatch.setenv('DRAWLOCK_DB_PATH', str(tmp_path/'events.sqlite3'))
    example = json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    save_snapshot('Completed semifinals', example['problem'], example['published'], ['a'])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    button(app, 'Create next-round preview').click().run()
    button(app, 'Use next-round preview as draft').click().run()
    assert not app.exception
    return app, example


def test_direct_next_round_approval_archives_completed_results(tmp_path, monkeypatch):
    from event_store import list_snapshots, load_snapshot
    from verifier import verify_schedule
    app, example = next_round_draft(tmp_path, monkeypatch)
    proposed = app.session_state['pending']['matches']
    assert app.session_state['published'] == example['published']
    assert app.session_state['started'] == ['a']
    button(app, 'Approve draft').click().run()
    assert not app.exception
    assert app.session_state['published'] == proposed
    assert app.session_state['started'] == []
    assert not verify_schedule(app.session_state['problem'], proposed)
    archive = next(s for s in list_snapshots() if s['name'] == 'Completed round before advancement')
    restored = load_snapshot(archive['id'])
    assert restored['problem'] == example['problem']
    assert restored['published'] == example['published']
    assert restored['result_entry'] == {'fixture':example['fixture'], 'results':example['results']}


def test_next_round_archive_failure_keeps_current_round_and_draft(tmp_path, monkeypatch):
    import sqlite3
    app, example = next_round_draft(tmp_path, monkeypatch)
    with patch('event_store.save_snapshot', side_effect=sqlite3.OperationalError('disk full')):
        button(app, 'Approve draft').click().run()
    assert not app.exception
    assert app.session_state['published'] == example['published']
    assert app.session_state['started'] == ['a']
    assert app.session_state['pending']['next_round']
    assert any('Approval was not applied' in x.value for x in app.error)


def test_next_round_stale_setup_and_invalid_draft_are_rejected(tmp_path, monkeypatch):
    from copy import deepcopy
    app, example = next_round_draft(tmp_path, monkeypatch)
    changed = deepcopy(app.session_state['problem'])
    changed['rest'] += 1
    app.session_state['problem'] = changed
    button(app, 'Approve draft').click().run()
    assert app.session_state['published'] == example['published']
    assert app.session_state['pending'] is None
    assert any('event changed' in x.value for x in app.error)
    app.session_state['problem'] = example['problem']
    button(app, 'Create next-round preview').click().run()
    button(app, 'Use next-round preview as draft').click().run()
    pending = deepcopy(app.session_state['pending'])
    pending['matches'][0]['end'] = pending['matches'][0]['start']
    app.session_state['pending'] = pending
    button(app, 'Approve draft').click().run()
    assert app.session_state['published'] == example['published']
    assert app.session_state['pending'] is None
    assert any('no longer passes verification' in x.value for x in app.error)


def test_corrected_results_clear_next_round_draft_before_approval(tmp_path, monkeypatch):
    import json
    from event_store import list_snapshots
    app, example = next_round_draft(tmp_path, monkeypatch)
    corrected = dict(example['results'], a={'winner':'b','end':20})
    next(x for x in app.text_area if x.label == 'Confirmed winners and finish times JSON').set_value(json.dumps(corrected)).run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert 'finals_preview' not in app.session_state
    assert not any(x.label == 'Approve draft' for x in app.button)
    assert app.session_state['published'] == example['published']
    assert len(list_snapshots()) == 1
    button(app, 'Create next-round preview').click().run()
    button(app, 'Use next-round preview as draft').click().run()
    assert 'amy' in next(m for m in app.session_state['pending']['problem']['matches'] if m['id']=='single')['players']
    button(app, 'Approve draft').click().run()
    assert not app.exception
    assert len(list_snapshots()) == 2


def test_fixture_and_time_edits_clear_next_round_drafts(tmp_path, monkeypatch):
    import json
    app, example = next_round_draft(tmp_path, monkeypatch)
    fixture = example['fixture']
    fixture['finals']['single']['duration'] += 5
    next(x for x in app.text_area if x.label == 'Completed-round fixture JSON').set_value(json.dumps(fixture)).run()
    assert app.session_state['pending'] is None
    button(app, 'Create next-round preview').click().run()
    button(app, 'Use next-round preview as draft').click().run()
    next(x for x in app.number_input if x.label == 'Current time in event minutes').set_value(55).run()
    assert app.session_state['pending'] is None
    button(app, 'Create next-round preview').click().run()
    button(app, 'Use next-round preview as draft').click().run()
    next(x for x in app.checkbox if x.label == 'Use ML forecasts for confirmed next-round matches').check().run()
    assert app.session_state['pending'] is None
    assert not app.exception


def test_result_mode_change_clears_next_round_but_not_normal_drafts(tmp_path, monkeypatch):
    app, example = next_round_draft(tmp_path, monkeypatch)
    control = next(x for x in app.checkbox if x.label == 'Enter results in a table')
    control.check().run()
    assert app.session_state['pending'] is None
    button(app, 'Generate schedule').click().run()
    ordinary = app.session_state['pending']
    next(x for x in app.checkbox if x.label == 'Enter results in a table').uncheck().run()
    assert app.session_state['pending'] == ordinary
    assert not app.exception


def test_fractional_setup_does_not_replace_approved_event():
    from copy import deepcopy
    import streamlit as st
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Generate schedule').click().run()
    button(app, 'Approve draft').click().run()
    original = deepcopy(app.session_state['problem'])
    approved = deepcopy(app.session_state['published'])
    editor = st.data_editor
    def fractional(data, **kwargs):
        if 'duration' in data and 'earliest' in data:
            data = data.copy()
            data['duration'] = data['duration'].astype(float)
            data.loc[0,'duration'] = 30.5
            return data
        return editor(data, **kwargs)
    with patch('streamlit.data_editor', side_effect=fractional):
        button(app, 'Save setup').click().run()
    assert not app.exception
    assert app.session_state['problem'] == original
    assert app.session_state['published'] == approved
    assert any('whole number' in x.value for x in app.error)


def test_snapshot_storage_errors_keep_backup_and_current_state_available():
    import sqlite3
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Generate schedule').click().run()
    button(app, 'Approve draft').click().run()
    approved = list(app.session_state['published'])
    with patch('event_store.list_snapshots', side_effect=sqlite3.OperationalError('read unavailable')):
        app.run()
        assert not app.exception
        assert any('Local snapshots unavailable' in x.value for x in app.warning)
        assert any(x.label == 'Download current event JSON' for x in app.get('download_button'))
        with patch('event_store.save_snapshot', side_effect=sqlite3.OperationalError('write unavailable')):
            button(app, 'Save snapshot').click().run()
        assert not app.exception
        assert any('Could not save tournament' in x.value for x in app.error)
    assert app.session_state['published'] == approved


def test_manual_duration_repair_works_without_llm_and_requires_approval():
    from copy import deepcopy
    from verifier import verify_schedule
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=deepcopy(app.session_state['published'])
    running=original[0]
    app.multiselect[0].set_value([running['id']]).run()
    next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
    next(x for x in app.selectbox if x.label=='Match to update').set_value(running['id'])
    next(x for x in app.number_input if x.label=='Updated match duration (minutes)').set_value(45)
    with patch('rules_agent.natural_agent.invoke',side_effect=AssertionError('LLM must not run')):
        button(app,'Propose manual repair').click().run()
    assert not app.exception
    assert app.session_state['published']==original
    assert app.session_state['pending']
    button(app,'Approve draft').click().run()
    repaired=next(m for m in app.session_state['published'] if m['id']==running['id'])
    assert (repaired['start'],repaired['court'])==(running['start'],running['court'])
    assert repaired['end']-repaired['start']==45
    assert not verify_schedule(app.session_state['problem'],app.session_state['published'],started_ids=[running['id']])


def test_invalid_manual_repair_clears_old_draft_and_keeps_approved_schedule():
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=list(app.session_state['published'])
    button(app,'Generate schedule').click().run()
    assert app.session_state['pending']
    next(x for x in app.number_input if x.label=='Closure starts at minute').set_value(20)
    next(x for x in app.number_input if x.label=='Closure ends at minute').set_value(10)
    button(app,'Propose manual repair').click().run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert app.session_state['published']==original
    assert any('Could not repair' in x.value for x in app.error)


def test_repair_draft_displays_frozen_before_and_after_comparison():
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
    next(x for x in app.number_input if x.label=='Updated match duration (minutes)').set_value(45)
    button(app,'Propose manual repair').click().run()
    assert not app.exception
    pending=app.session_state['pending']
    from schedule_review import compare_schedules
    review=compare_schedules(pending['published'],pending['matches'])
    assert review['counts']['duration_changes']==1
    comparisons=[x.value for x in app.dataframe if 'previous_court' in x.value.columns]
    assert len(comparisons)==1
    assert set(comparisons[0]['id'])=={r['id'] for r in review['changes']}
    assert any(x.label=='Download draft comparison JSON' for x in app.get('download_button'))
    button(app,'Approve draft').click().run()
    assert not any(x.label=='Download draft comparison JSON' for x in app.get('download_button'))
    assert not app.exception


def test_saved_snapshot_bundle_requires_refresh_after_new_snapshot(tmp_path,monkeypatch):
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'snapshots.sqlite3'))
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=list(app.session_state['published'])
    button(app,'Save snapshot').click().run()
    button(app,'Prepare saved-snapshot backup').click().run()
    assert not app.exception
    assert any(x.label=='Download saved snapshots ZIP' for x in app.get('download_button'))
    button(app,'Save snapshot').click().run()
    assert not any(x.label=='Download saved snapshots ZIP' for x in app.get('download_button'))
    button(app,'Prepare saved-snapshot backup').click().run()
    assert any(x.label=='Download saved snapshots ZIP' for x in app.get('download_button'))
    assert app.session_state['published']==original
    assert not app.exception


def test_discard_initial_and_repair_drafts_preserves_active_event():
    from copy import deepcopy
    app=AppTest.from_file(APP,default_timeout=30).run()
    original=deepcopy(app.session_state['problem'])
    button(app,'Generate schedule').click().run()
    button(app,'Discard draft').click().run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert app.session_state['published']==[]
    assert app.session_state['problem']==original
    assert not any(x.label=='Approve draft' for x in app.button)
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    approved=deepcopy(app.session_state['published'])
    running=approved[0]['id']
    app.multiselect[0].set_value([running]).run()
    next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
    next(x for x in app.selectbox if x.label=='Match to update').set_value(running)
    next(x for x in app.number_input if x.label=='Updated match duration (minutes)').set_value(45)
    button(app,'Propose manual repair').click().run()
    assert app.session_state['pending']
    button(app,'Discard draft').click().run()
    assert not app.exception
    assert app.session_state['problem']==original
    assert app.session_state['published']==approved
    assert app.session_state['started']==[running]
    assert app.session_state['pending'] is None
    assert not any(x.label=='Download draft comparison JSON' for x in app.get('download_button'))


def test_discard_next_round_draft_does_not_archive_or_advance(tmp_path,monkeypatch):
    from event_store import list_snapshots
    app,example=next_round_draft(tmp_path,monkeypatch)
    button(app,'Discard draft').click().run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert app.session_state['published']==example['published']
    assert app.session_state['problem']==example['problem']
    assert app.session_state['started']==['a']
    assert len(list_snapshots())==1
    assert 'finals_preview' in app.session_state
    button(app,'Use next-round preview as draft').click().run()
    assert app.session_state['pending']['next_round']


def test_failed_or_incomplete_assistant_requests_clear_older_drafts():
    from copy import deepcopy
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    approved=deepcopy(app.session_state['published'])
    responses=[{'error':'Model unavailable'}, {'action':'clarify','question':'Which court?'},
               {'action':'repair','changes':[{'kind':'duration','id':'missing','duration':30}]},
               {'action':'repair','result':{'status':'OPTIMAL','matches':None}}]
    for response in responses:
        button(app,'Generate schedule').click().run()
        assert app.session_state['pending']
        next(x for x in app.text_area if x.label=='Request a change').set_value('Repair the schedule').run()
        with patch('rules_agent.natural_agent.invoke',return_value={'response':response}):
            button(app,'Ask DrawLock').click().run()
        assert not app.exception
        assert app.session_state['pending'] is None
        assert app.session_state['published']==approved


def test_assistant_transport_and_envelope_failures_keep_rules_ui_usable():
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    pending=app.session_state['pending']
    next(x for x in app.text_input if x.label=='Your question').set_value('How many points?').run()
    with patch('rules_agent.natural_agent.invoke',side_effect=OSError('server offline')):
        button(app,'Find an answer').click().run()
    assert not app.exception
    assert app.session_state['pending']==pending
    assert any('Could not complete assistant request' in x.value for x in app.error)
    with patch('rules_agent.natural_agent.invoke',return_value={'response':None}):
        button(app,'Find an answer').click().run()
    assert not app.exception
    assert app.session_state['pending']==pending
    assert any('Invalid assistant response' in x.value for x in app.error)
    next(x for x in app.text_area if x.label=='Request a change').set_value('Repair schedule').run()
    with patch('rules_agent.natural_agent.invoke',side_effect=OSError('server offline')):
        button(app,'Ask DrawLock').click().run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert any(x.label=='Propose manual repair' for x in app.button)


def test_failed_regeneration_clears_old_draft_without_altering_approved_schedule():
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    approved=list(app.session_state['published'])
    button(app,'Generate schedule').click().run()
    assert app.session_state['pending']
    with patch('scheduler.schedule',side_effect=ValueError('Scheduling request failed')):
        button(app,'Generate schedule').click().run()
    assert not app.exception
    assert app.session_state['pending'] is None
    assert app.session_state['published']==approved


def test_rule_answer_persists_across_reruns_and_hides_after_question_edit():
    app=AppTest.from_file(APP,default_timeout=30).run()
    next(x for x in app.text_input if x.label=='Your question').set_value('How many points?').run()
    quote='A game shall be won by the side which first scores 21 points.'
    response={'answer':quote,'citations':[{'title':'BWF Laws','page':5,'url':'https://example.org/rules.pdf','quote':quote}]}
    with patch('rules_agent.natural_agent.invoke',return_value={'response':response}) as invoke:
        button(app,'Find an answer').click().run()
        next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
        assert invoke.call_count==1
    assert not app.exception
    assert any(x.value==quote for x in app.text)
    assert any(x.label=='Download rule answer JSON' for x in app.get('download_button'))
    next(x for x in app.text_input if x.label=='Your question').set_value('What is the service height?').run()
    assert not any(x.label=='Download rule answer JSON' for x in app.get('download_button'))
    assert not any(x.value==quote for x in app.text)


def test_malformed_rule_citations_show_errors_without_changing_draft():
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    pending=app.session_state['pending']
    next(x for x in app.text_input if x.label=='Your question').set_value('How many points?').run()
    for citations in (None,[{'page':5}],[{'title':'Rules','page':True,'url':'https://example.org'}],
                      [{'title':'Rules','page':5,'url':'file:///tmp/rules.pdf'}]):
        with patch('rules_agent.natural_agent.invoke',return_value={'response':{'answer':'21 points','citations':citations}}):
            button(app,'Find an answer').click().run()
        assert not app.exception
        assert app.session_state['pending']==pending
        assert any('Could not display rule answer' in x.value for x in app.error)
        assert not any(x.label=='Download rule answer JSON' for x in app.get('download_button'))


def test_evaluation_evidence_keeps_initial_live_failures_visible():
    app=AppTest.from_file(APP,default_timeout=30).run()
    assert not app.exception
    tables=[x.value for x in app.dataframe if 'Evaluation' in x.value.columns]
    assert len(tables)==1
    sensitivity = next(x.value for x in app.dataframe if 'Excluded edition' in x.value.columns)
    assert len(sensitivity) == 4 and sensitivity['Matches scored'].sum() == 3 * 540
    next(x for x in app.selectbox if x.label == 'Compare duration forecasts with').set_value('Discipline').run()
    changed = next(x.value for x in app.dataframe if 'Excluded edition' in x.value.columns)
    assert not changed.equals(sensitivity)
    rows=tables[0].set_index('Evaluation')
    assert rows.loc['LangGraph fixed decisions','passed']==40
    assert rows.loc['Ollama during play','passed']==3
    assert rows.loc['Ollama combined repairs','total']==4
    assert rows.loc['Ollama combined clarification replay','total']==1
    assert next(m.value for m in app.metric if m.label=='Verified deadline options')=='133'
    assert rows.loc['Additional Ollama first attempts','passed']==2
    assert rows.loc['Additional Ollama latest responses','passed']==4
    assert rows.loc['Rule retrieval additional questions','hit_at_3']==19
    next(x for x in app.selectbox if x.label=='Evaluation evidence set').set_value('Additional Ollama first attempts').run()
    assert not app.exception
    assert any(x.label=='Download selected evaluation evidence JSON' for x in app.get('download_button'))


def test_timing_log_freezes_reference_through_schedule_repair():
    from copy import deepcopy
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    assert button(app,'Start timing log from approved schedule').disabled
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=deepcopy(app.session_state['published'])
    editor=st.data_editor
    def observed(data, **kwargs):
        if 'actual_start' in data and 'actual_end' in data:
            data=data.copy();slots={m['id']:m for m in original}
            data['actual_start']=[slots[key]['start'] for key in data['id']]
            data['actual_end']=[slots[key]['end'] for key in data['id']]
            return data
        return editor(data,**kwargs)
    with patch('streamlit.data_editor',side_effect=observed):
        button(app,'Start timing log from approved schedule').click().run()
        reference=deepcopy(app.session_state['timing_log'])
        next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
        next(x for x in app.number_input if x.label=='Updated match duration (minutes)').set_value(45)
        button(app,'Propose manual repair').click().run()
        button(app,'Approve draft').click().run()
    assert not app.exception
    assert app.session_state['timing_log']==reference
    assert app.session_state['published']!=original
    assert any('original frozen reference' in x.value for x in app.info)
    assert any(x.label=='Download recorded timings CSV' for x in app.get('download_button'))
    assert any(x.label=='Download timing reference JSON' for x in app.get('download_button'))


def test_timing_log_blank_and_invalid_entries_and_discard():
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    approved=list(app.session_state['published'])
    button(app,'Start timing log from approved schedule').click().run()
    assert any('Recorded 0 of' in x.value for x in app.caption)
    first_key=app.session_state['timing_log']['editor_key']
    editor=st.data_editor
    def fractional(data,**kwargs):
        if 'actual_start' in data:
            data=data.copy();data['actual_start']=.5
            return data
        return editor(data,**kwargs)
    with patch('streamlit.data_editor',side_effect=fractional):
        app.run()
    assert not app.exception
    assert any('Check timing entries' in x.value for x in app.error)
    assert not any(x.label=='Download recorded timings CSV' for x in app.get('download_button'))
    button(app,'Discard session timing log').click().run()
    assert 'timing_log' not in app.session_state
    assert app.session_state['published']==approved
    button(app,'Start timing log from approved schedule').click().run()
    assert app.session_state['timing_log']['editor_key']!=first_key
    assert any('Recorded 0 of' in x.value for x in app.caption)


def test_partial_timing_log_resumes_in_fresh_session_without_replacing_event():
    from copy import deepcopy
    from io import BytesIO
    import json
    import streamlit as st
    from timing_log_backup import encode_timing_log
    example=json.loads(Path(APP).with_name('example_finals_input.json').read_text())
    reference=dict(version=1,problem=example['problem'],published=example['published'],started=[])
    rows=[dict(id=m['id'],court=m['court'],actual_start=m['start'] if i==0 else None,
               actual_end=m['end'] if i==0 else None) for i,m in enumerate(reference['published'])]
    upload=BytesIO(encode_timing_log(reference,rows))
    app=AppTest.from_file(APP,default_timeout=30).run()
    original=deepcopy(app.session_state['problem'])
    uploader=st.file_uploader
    def supplied(label,*args,**kwargs):
        return upload if label=='Resume timing log JSON' else uploader(label,*args,**kwargs)
    with patch('streamlit.file_uploader',side_effect=supplied):
        app.run()
        button(app,'Resume uploaded timing log').click().run()
    assert not app.exception
    assert app.session_state['problem']==original and app.session_state['published']==[]
    assert app.session_state['timing_log']['event']==reference
    assert any('Recorded 1 of 4' in x.value for x in app.caption)
    assert any(x.label=='Download resumable timing log JSON' for x in app.get('download_button'))


def test_bad_timing_log_import_preserves_current_event():
    from io import BytesIO
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    approved=list(app.session_state['published'])
    uploader=st.file_uploader
    def supplied(label,*args,**kwargs):
        return BytesIO(b'{') if label=='Resume timing log JSON' else uploader(label,*args,**kwargs)
    with patch('streamlit.file_uploader',side_effect=supplied):
        app.run()
        button(app,'Resume uploaded timing log').click().run()
    assert not app.exception
    assert app.session_state['published']==approved
    assert 'timing_log' not in app.session_state
    assert any('Could not resume timing log' in x.value for x in app.error)


def test_recorded_timings_evaluate_frozen_reference_and_invalidate_after_edits():
    from copy import deepcopy
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=deepcopy(app.session_state['published'])
    shift=0
    editor=st.data_editor
    def observed(data,**kwargs):
        if 'actual_start' in data:
            data=data.copy();slots={m['id']:m for m in original}
            data['actual_start']=[slots[key]['start']+shift for key in data['id']]
            data['actual_end']=[slots[key]['end']+shift for key in data['id']]
            return data
        return editor(data,**kwargs)
    with patch('streamlit.data_editor',side_effect=observed):
        button(app,'Start timing log from approved schedule').click().run()
        button(app,'Evaluate recorded timings').click().run()
        report=app.session_state['recorded_timing_report']['report']
        assert report['late_starts']==0
        assert report['reference_event']['published']==original
        next(x for x in app.selectbox if x.label=='Manual repair type').set_value('Match duration').run()
        next(x for x in app.number_input if x.label=='Updated match duration (minutes)').set_value(45)
        button(app,'Propose manual repair').click().run()
        button(app,'Approve draft').click().run()
        assert app.session_state['published']!=original
        assert app.session_state['recorded_timing_report']['report']==report
        assert any(x.label=='Download recorded timing report JSON' for x in app.get('download_button'))
        shift=5
        app.run()
        assert 'recorded_timing_report' not in app.session_state
        assert not any(x.label=='Download recorded timing report JSON' for x in app.get('download_button'))
        button(app,'Evaluate recorded timings').click().run()
        revised=app.session_state['recorded_timing_report']['report']
        assert revised['late_starts']==len(original)
        assert revised['total_late_minutes']==5*len(original)
    assert not app.exception


def test_incomplete_recording_cannot_evaluate_and_discard_clears_report():
    import streamlit as st
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    slots={m['id']:m for m in app.session_state['published']}
    button(app,'Start timing log from approved schedule').click().run()
    assert button(app,'Evaluate recorded timings').disabled
    editor=st.data_editor
    def complete(data,**kwargs):
        if 'actual_start' in data:
            data=data.copy()
            data['actual_start']=[slots[key]['start'] for key in data['id']]
            data['actual_end']=[slots[key]['end'] for key in data['id']]
            return data
        return editor(data,**kwargs)
    with patch('streamlit.data_editor',side_effect=complete):
        app.run()
        button(app,'Evaluate recorded timings').click().run()
        assert app.session_state['recorded_timing_report']
        button(app,'Discard session timing log').click().run()
    assert not app.exception
    assert 'recorded_timing_report' not in app.session_state
    assert 'timing_log' not in app.session_state


def test_invalid_event_serialization_hides_backup_without_crashing_interface():
    from copy import deepcopy
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Generate schedule').click().run()
    button(app,'Approve draft').click().run()
    original=deepcopy(app.session_state['problem'])
    modified=deepcopy(original);modified['annotation']=float('nan')
    app.session_state['problem']=modified
    app.run()
    assert not app.exception
    assert not any(x.label=='Download current event JSON' for x in app.get('download_button'))
    assert any('Download current event JSON unavailable' in x.value for x in app.warning)
    app.session_state['problem']=original
    app.run()
    assert not app.exception
    assert any(x.label=='Download current event JSON' for x in app.get('download_button'))


def test_closure_only_repair_shows_input_change_with_unchanged_slots(tmp_path,monkeypatch):
    import json
    from event_store import save_snapshot
    from scheduler import schedule
    monkeypatch.setenv('DRAWLOCK_DB_PATH',str(tmp_path/'snapshots.sqlite3'))
    problem={'courts':['A'],'rest':10,'horizon':100,'matches':[{'id':'m','players':['x','y'],'duration':20}]}
    published=schedule(problem)['matches']
    save_snapshot('One match',problem,published,[])
    app=AppTest.from_file(APP,default_timeout=30).run()
    button(app,'Open snapshot').click().run()
    next(x for x in app.number_input if x.label=='Closure starts at minute').set_value(50)
    next(x for x in app.number_input if x.label=='Closure ends at minute').set_value(60)
    button(app,'Propose manual repair').click().run()
    assert not app.exception
    assert app.session_state['pending']['matches']==published
    changes=[x.value for x in app.dataframe if 'field' in x.value.columns and 'scope' in x.value.columns]
    assert len(changes)==1 and changes[0].iloc[0]['field']=='closures'
    assert json.loads(changes[0].iloc[0]['proposed'])==[dict(court='A',start=50,end=60)]
    button(app,'Approve draft').click().run()
    assert app.session_state['published']==published
    assert app.session_state['problem']['closures']==[dict(court='A',start=50,end=60)]
    from event_store import list_snapshots, load_snapshot
    saved = list_snapshots()
    assert saved[0]['name'] == 'Before schedule repair'
    assert load_snapshot(saved[0]['id'])['problem'] == problem
    button(app, 'Generate schedule').click().run()
    button(app, 'Approve draft').click().run()
    assert not app.exception and list_snapshots() == saved
    assert not app.exception


def test_started_match_closure_explains_overlap_without_replacing_schedule():
    from event_store import save_snapshot
    from scheduler import schedule

    problem = dict(courts=['A'], rest=10, horizon=100,
                   matches=[dict(id='S1', players=['x', 'y'], duration=40)])
    published = schedule(problem)['matches']
    save_snapshot('Running', problem, published, ['S1'])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    next(x for x in app.number_input if x.label == 'Closure starts at minute').set_value(25)
    next(x for x in app.number_input if x.label == 'Closure ends at minute').set_value(55)
    button(app, 'Propose manual repair').click().run()
    assert not app.exception
    assert any(all(word in e.value for word in ('S1', 'court A', '0–40', '25–55')) for e in app.error)
    assert app.session_state['pending'] is None
    assert app.session_state['published'] == published
    assert app.session_state['problem'] == problem


def test_deadline_preview_requires_separate_approval(monkeypatch):
    import event_store
    from event_store import save_snapshot
    from scheduler import schedule

    problem = dict(courts=['A'], horizon=120, rest=0, matches=[
        dict(id='semi', duration=30, players=['a']),
        dict(id='final', duration=20, players=['b'], predecessors=['semi'], latest=40)])
    published = schedule(problem)['matches']
    save_snapshot('Deadline', problem, published, [])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    next(x for x in app.number_input if x.label == 'Closure starts at minute').set_value(0)
    next(x for x in app.number_input if x.label == 'Closure ends at minute').set_value(20)
    button(app, 'Propose manual repair').click().run()
    assert not app.exception and app.session_state['pending'] is None
    button(app, 'Dismiss deadline option').click().run()
    assert not any(b.label == 'Preview revised schedule' for b in app.button)
    assert app.session_state['problem'] == problem
    button(app, 'Propose manual repair').click().run()
    button(app, 'Preview revised schedule').click().run()
    button(app, 'Discard draft').click().run()
    assert app.session_state['pending'] is None and app.session_state['published'] == published
    button(app, 'Propose manual repair').click().run()
    button(app, 'Preview revised schedule').click().run()
    assert not app.exception and app.session_state['published'] == published
    assert app.session_state['problem'] == problem
    assert app.session_state['pending']['problem']['matches'][1]['latest'] == 50
    assert len(event_store.list_snapshots()) == 1

    def storage_failure(*args, **kwargs):
        raise OSError('storage full')

    with monkeypatch.context() as patch:
        patch.setattr(event_store, 'save_snapshot', storage_failure)
        button(app, 'Approve revised deadlines and schedule').click().run()
        assert any('Approval was not applied' in e.value for e in app.error)
        assert app.session_state['published'] == published
        assert app.session_state['problem'] == problem
        assert app.session_state['pending']['deadline_rows']

    button(app, 'Approve revised deadlines and schedule').click().run()
    assert not app.exception
    assert app.session_state['problem']['matches'][1]['latest'] == 50
    assert app.session_state['problem']['closures'][0]['end'] == 20
    assert app.session_state['published'][1]['start'] == 50

    snapshots = event_store.list_snapshots()
    assert len(snapshots) == 2 and snapshots[0]['name'] == 'Before deadline change'
    saved = event_store.load_snapshot(snapshots[0]['id'])
    assert saved['problem'] == problem and saved['published'] == published
    picker = next(x for x in app.selectbox if any('Before deadline change' in o for o in x.options))
    picker.select(next(o for o in picker.options if 'Before deadline change' in o))
    button(app, 'Open snapshot').click().run()
    assert not app.exception and app.session_state['problem'] == problem
    assert app.session_state['published'] == published and app.session_state['pending'] is None


def test_restore_preserves_newer_started_flags_and_handles_backup_failure():
    import event_store
    from scheduler import schedule

    problem = dict(courts=['A'], horizon=120, rest=0,
                   matches=[dict(id='Q1', duration=30, players=['a'])])
    published = schedule(problem)['matches']
    event_store.save_snapshot('Original', problem, published, [])
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Open snapshot').click().run()
    button(app, 'Open snapshot').click().run()
    assert len(event_store.list_snapshots()) == 1
    next(w for w in app.multiselect if w.label == 'Matches already started').select('Q1').run()
    with patch('event_store.save_snapshot', side_effect=OSError('disk full')):
        button(app, 'Open snapshot').click().run()
        assert any('Restore cancelled' in e.value for e in app.error)
        assert app.session_state['started'] == ['Q1']
    button(app, 'Open snapshot').click().run()
    assert not app.exception and app.session_state['started'] == []
    backup, original = event_store.list_snapshots()
    assert backup['name'] == 'Before event restore'
    assert event_store.load_snapshot(backup['id'])['started'] == ['Q1']
    assert event_store.load_snapshot(original['id'])['started'] == []


def test_setup_change_archives_only_after_successful_save():
    import event_store
    app = AppTest.from_file(APP, default_timeout=30).run()
    button(app, 'Generate schedule').click().run()
    button(app, 'Approve draft').click().run()
    original = app.session_state['problem']
    published = app.session_state['published']
    button(app, 'Save setup').click().run()
    assert app.session_state['published'] == published and not event_store.list_snapshots()
    rest = next(w for w in app.number_input if w.label == 'Minimum rest (minutes)')
    rest.set_value(original['rest'] + 5)
    with patch('event_store.save_snapshot', side_effect=OSError('disk full')):
        button(app, 'Save setup').click().run()
        assert any('disk full' in e.value for e in app.error)
        assert app.session_state['published'] == published and app.session_state['problem'] == original
    button(app, 'Save setup').click().run()
    assert not app.exception and app.session_state['published'] == []
    assert app.session_state['problem']['rest'] == original['rest'] + 5
    saved, = event_store.list_snapshots()
    assert saved['name'] == 'Before setup change'
    button(app, 'Open snapshot').click().run()
    assert app.session_state['published'] == published and app.session_state['problem'] == original
