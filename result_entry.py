"""Convert organizer result-table rows into confirmed feeder outcomes."""
import math
from numbers import Real


def confirmed_results(rows, valid_ids):
    allowed = set(valid_ids)
    seen, results = set(), {}
    for row in rows:
        key = row['id']
        if not isinstance(key, str) or key not in allowed or key in seen:
            raise ValueError('Result rows must have unique known match IDs')
        seen.add(key)
        winner = row.get('winner')
        if winner == 'Unrecorded':
            continue
        if winner not in ('a', 'b'):
            raise ValueError(f'Select a winning side for {key}')
        end = row.get('end')
        if isinstance(end, bool) or not isinstance(end, Real) or not math.isfinite(end) or end != int(end) or end < 0:
            raise ValueError(f'Finish time for {key} must be a non-negative whole minute')
        results[key] = {'winner':winner, 'end':int(end)}
    if seen != allowed:
        raise ValueError('Result table does not match the current fixture')
    return results
