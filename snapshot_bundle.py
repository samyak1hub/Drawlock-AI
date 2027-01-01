"""Portable exports of local snapshots using the existing event backup format."""
from datetime import datetime, timezone
import io
import json
from zipfile import ZIP_DEFLATED, ZipFile

from event_store import connect, parse_backup

MAX_SNAPSHOTS = 100
MAX_TOTAL_BYTES = 20 * 1024 * 1024


def build_bundle():
    # One SELECT captures a consistent set of immutable snapshot records.
    with connect() as connection:
        rows = connection.execute(
            'SELECT id, name, created_at, state FROM snapshots ORDER BY created_at, id LIMIT ?',
            (MAX_SNAPSHOTS + 1,)).fetchall()
    if not rows:
        raise ValueError('Save at least one snapshot before exporting')
    if len(rows) > MAX_SNAPSHOTS:
        raise ValueError(f'Bundle supports at most {MAX_SNAPSHOTS} snapshots')
    total, files, entries = 0, [], []
    for index, (identifier, name, created_at, state) in enumerate(rows, 1):
        if not all(isinstance(value, str) for value in (identifier, name, created_at, state)):
            raise ValueError('Invalid snapshot record')
        encoded = state.encode('utf-8')
        total += len(encoded)
        if total > MAX_TOTAL_BYTES:
            raise ValueError('Snapshot content exceeds the 20 MB bundle limit')
        parse_backup(encoded)
        filename = f'events/{index:04d}.json'
        files.append((filename, encoded))
        entries.append(dict(id=identifier, name=name, created_at=created_at, file=filename))
    manifest = dict(version=1, generated_at=datetime.now(timezone.utc).isoformat(), snapshots=entries)
    output = io.BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('index.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr('READ-ME.txt',
            'DrawLock snapshot backup\n\nKeep this ZIP outside the Cloud workspace. It contains saved snapshots only, not unsaved session changes.\n'
            'Find the desired snapshot name and time in index.json, extract its events/*.json file, and upload it under Restore event JSON in DrawLock.\n'
            'Restoring replaces the current session. Save or download that session first if needed. Imported events are revalidated.\n'
            'This bundle does not contain datasets, trained models, the rulebook, Ollama files or application code. It is not a full installation backup.\n'
            'Event files may include participant names and recorded results. Store the bundle appropriately.\n')
        for filename, content in files:
            archive.writestr(filename, content)
    return output.getvalue()
