"""Portable partial-observation logs with a validated frozen event reference."""
import json

from event_store import parse_backup
from timing_entry import timing_csv

MAX_LOG_BYTES = 5 * 1024 * 1024


def validate_log(reference, rows):
    reference = parse_backup(json.dumps(reference, allow_nan=False).encode('utf-8'))
    if not isinstance(rows, list) or any(not isinstance(row, dict) or set(row) != {'id','court','actual_start','actual_end'} for row in rows):
        raise ValueError('Timing log needs rows with id, court, actual_start and actual_end')
    normalized = timing_csv(rows, reference)['rows']
    return {'event':reference, 'rows':normalized}


def encode_timing_log(reference, rows):
    log = validate_log(reference, rows)
    encoded = json.dumps({'version':1, 'reference':log['event'], 'rows':log['rows']}, allow_nan=False).encode('utf-8')
    if len(encoded) > MAX_LOG_BYTES:
        raise ValueError('Timing log backup must be no larger than 5 MB')
    return encoded


def parse_timing_log(data):
    if not isinstance(data, bytes) or len(data) > MAX_LOG_BYTES:
        raise ValueError('Timing log backup must be a JSON file no larger than 5 MB')
    def reject_constant(value):
        raise ValueError('Timing log JSON must not contain nonfinite numbers')
    try:
        source = json.loads(data.decode('utf-8'), parse_constant=reject_constant)
        if (not isinstance(source, dict) or set(source) != {'version','reference','rows'}
            or type(source['version']) is not int or source['version'] != 1):
            raise ValueError('Unsupported timing log format')
        return validate_log(source['reference'], source['rows'])
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError(f'Invalid timing log: {exc}') from exc
