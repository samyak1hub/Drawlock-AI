"""Local SQLite snapshots for one organizer's tournament workspace."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from scheduler import schedule
from verifier import verify_schedule

DEFAULT_DB = Path(__file__).with_name('tournaments.sqlite3')
MAX_BACKUP_BYTES = 2 * 1024 * 1024


def database_path():
    return Path(os.environ.get('DRAWLOCK_DB_PATH', DEFAULT_DB))


def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute('CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, state TEXT NOT NULL)')
    return connection


def validate_state(problem, published, started):
    if not isinstance(problem, dict) or not isinstance(published, list) or not isinstance(started, list):
        raise ValueError('Invalid tournament state')
    schedule(problem, time_limit_seconds=1)
    ids = {m['id'] for m in published}
    if len(ids) != len(published) or len(set(started)) != len(started) or not set(started) <= ids:
        raise ValueError('Started matches must be unique and approved')
    if published:
        violations = verify_schedule(problem, published, started_ids=started)
        if violations:
            raise ValueError(f'Approved schedule failed verification: {violations}')
    elif started:
        raise ValueError('Started matches need an approved schedule')


def validate_result_entry(entry, problem, published):
    if not isinstance(entry, dict) or set(entry) != {'fixture', 'results'}:
        raise ValueError('Invalid saved result entry')
    fixture, results = entry['fixture'], entry['results']
    if not isinstance(fixture, dict) or not isinstance(results, dict):
        raise ValueError('Invalid saved fixture or results')
    feeders = fixture['feeders']
    definitions = {m['id']: m for m in problem['matches']}
    slots = {m['id']: m for m in published}
    if not isinstance(feeders, dict) or set(feeders) != set(slots) or set(slots) != set(definitions):
        raise ValueError('Saved results must match the approved event')
    if not set(results) <= set(feeders):
        raise ValueError('Unknown recorded match')
    for key, feeder in feeders.items():
        a, b = feeder['side_a'], feeder['side_b']
        if not isinstance(a, list) or not isinstance(b, list) or not a or not b:
            raise ValueError('Saved fixture needs two nonempty teams')
        players = a + b
        if any(not isinstance(p, str) or not p for p in players) or len(set(players)) != len(players) or set(players) != set(definitions[key]['players']):
            raise ValueError('Saved fixture participants do not match the event')
    for key, result in results.items():
        if (not isinstance(result, dict) or set(result) != {'winner','end'} or result['winner'] not in ('a','b')
            or type(result['end']) is not int or result['end'] <= slots[key]['start']):
            raise ValueError('Invalid saved match result')


def parse_backup(data):
    """Validate an exported event before allowing it into the current session."""
    if not isinstance(data, bytes) or len(data) > MAX_BACKUP_BYTES:
        raise ValueError('Backup must be a JSON file no larger than 2 MB')
    def reject_constant(value):
        raise ValueError('Backup JSON must not contain nonfinite numbers')
    try:
        state = json.loads(data.decode('utf-8'), parse_constant=reject_constant)
        required = {'version', 'problem', 'published', 'started'}
        if not isinstance(state, dict) or not required <= set(state) or set(state) - required - {'result_entry'}:
            raise ValueError('Backup must contain version, problem, published and started')
        if type(state['version']) is not int or state['version'] != 1:
            raise ValueError('Unsupported backup version')
        validate_state(state['problem'], state['published'], state['started'])
        if 'result_entry' in state:
            validate_result_entry(state['result_entry'], state['problem'], state['published'])
        _serialize_backup(state)
        return deepcopy(state)
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError) as exc:
        raise ValueError(f'Invalid backup: {exc}') from exc


def _serialize_backup(state):
    try:
        data = json.dumps(state, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError(f'Could not encode backup: {exc}') from exc
    if len(data) > MAX_BACKUP_BYTES:
        raise ValueError('Backup must be a JSON file no larger than 2 MB')
    return data


def encode_backup(state):
    """Return compact event JSON that passes the corresponding restore parser."""
    data = _serialize_backup(state)
    parse_backup(data)
    return data


def save_snapshot(name, problem, published, started, *, result_entry=None):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError('Name must contain 1 to 80 characters')
    validate_state(problem, published, started)
    identifier = uuid4().hex
    try:
        state = {'version': 1, 'problem': deepcopy(problem), 'published': deepcopy(published), 'started': list(started)}
        if result_entry is not None:
            validate_result_entry(result_entry, problem, published)
            state['result_entry'] = deepcopy(result_entry)
    except (RecursionError, OverflowError, TypeError) as exc:
        raise ValueError(f'Could not prepare snapshot: {exc}') from exc
    encoded = _serialize_backup(state).decode('utf-8')
    with connect() as connection:
        connection.execute('INSERT INTO snapshots VALUES (?, ?, ?, ?)',
                           (identifier, name.strip(), datetime.now(timezone.utc).isoformat(), encoded))
    return identifier


def list_snapshots():
    with connect() as connection:
        rows = connection.execute('SELECT id, name, created_at FROM snapshots ORDER BY created_at DESC, id DESC').fetchall()
    return [dict(id=row[0], name=row[1], created_at=row[2]) for row in rows]


def load_snapshot(identifier):
    with connect() as connection:
        row = connection.execute('SELECT state FROM snapshots WHERE id = ?', (identifier,)).fetchone()
    if row is None:
        raise ValueError('Saved tournament not found')
    return parse_backup(row[0].encode('utf-8'))
