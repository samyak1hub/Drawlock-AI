from copy import deepcopy
import csv
import io
from zipfile import ZipFile

import pytest

from event_store import parse_backup
from evaluate_trial import evaluate, parse_actual_csv
from trial_pack import build_trial_pack


def event():
    return {'version': 1, 'started': [],
            'problem': {'courts': ['A'], 'rest': 10, 'horizon': 150,
                        'matches': [{'id': 'a,1', 'players': ['x', 'y'], 'duration': 20},
                                    {'id': 'b', 'players': ['x', 'z'], 'duration': 20}]},
            'published': [{'id': 'b', 'court': 'A', 'start': 30, 'end': 50},
                          {'id': 'a,1', 'court': 'A', 'start': 0, 'end': 20}]}


def test_pack_preserves_reference_and_leaves_observations_blank():
    source = event()
    original = deepcopy(source)
    with ZipFile(io.BytesIO(build_trial_pack(source))) as archive:
        assert set(archive.namelist()) == {'approved-event.json', 'actual-timings.csv', 'planned-schedule.csv', 'READ-ME.txt'}
        restored = parse_backup(archive.read('approved-event.json'))
        assert restored == original
        actual = archive.read('actual-timings.csv').decode()
        rows = list(csv.DictReader(io.StringIO(actual)))
        assert [r['id'] for r in rows] == ['a,1', 'b']
        assert all(r['actual_start'] == r['actual_end'] == '' for r in rows)
        with pytest.raises(ValueError):
            parse_actual_csv(actual)
        planned = list(csv.DictReader(io.StringIO(archive.read('planned-schedule.csv').decode())))
        assert planned[1]['planned_start'] == '30'
        assert 'minute 0' in archive.read('READ-ME.txt').decode()
    assert source == original
    source['published'][0]['start'] = 99
    assert restored == original


def test_completed_template_round_trips_to_evaluation():
    source = event()
    with ZipFile(io.BytesIO(build_trial_pack(source))) as archive:
        rows = list(csv.DictReader(io.StringIO(archive.read('actual-timings.csv').decode())))
        slots = {m['id']: m for m in source['published']}
        for row in rows:
            row['actual_start'] = slots[row['id']]['start']
            row['actual_end'] = slots[row['id']]['end']
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=['id', 'court', 'actual_start', 'actual_end'])
        writer.writeheader()
        writer.writerows(rows)
        report = evaluate(parse_backup(archive.read('approved-event.json')), parse_actual_csv(output.getvalue()))
    assert report['matches'] == 2
    assert report['late_starts'] == 0 and report['violations'] == []


def test_pack_rejects_missing_or_invalid_approved_schedule():
    source = event()
    source['published'] = []
    with pytest.raises(ValueError, match='Approve'):
        build_trial_pack(source)
    source = event()
    source['published'][0]['start'] = 10
    with pytest.raises(ValueError):
        build_trial_pack(source)
