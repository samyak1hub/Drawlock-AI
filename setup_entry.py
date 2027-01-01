"""Convert setup-table values without rounding or inventing identifiers."""
from copy import deepcopy
import math
from numbers import Real


def whole_minutes(value, label, minimum=0):
    if (isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value)
        or value != int(value) or value < minimum):
        raise ValueError(f'{label} must be a whole number >= {minimum}')
    return int(value)


def updated_problem(problem, rows, courts, rest, horizon):
    if not isinstance(courts, str):
        raise ValueError('Enter comma-separated court names')
    original = {m['id']: m for m in problem['matches']}
    matches = []
    for row in rows:
        key, players = row.get('id'), row.get('players')
        if not isinstance(key, str) or not key.strip():
            raise ValueError('Enter a nonempty match ID for every row')
        if not isinstance(players, str) or not players.strip():
            raise ValueError(f'Enter comma-separated players for {key}')
        key = key.strip()
        match = deepcopy(original.get(key, {}))
        match.update(id=key, players=[p.strip() for p in players.split(',') if p.strip()],
                     duration=whole_minutes(row.get('duration'), f'{key} duration', 1),
                     earliest=whole_minutes(row.get('earliest'), f'{key} earliest start'))
        fixed = row.get('fixed_court')
        if fixed is None or isinstance(fixed, Real) and math.isnan(fixed):
            fixed = ''
        if not isinstance(fixed, str):
            raise ValueError(f'{key} fixed court must be text or blank')
        if fixed.strip():
            match['fixed_court'] = fixed.strip()
        else:
            match.pop('fixed_court', None)
        matches.append(match)
    updated = deepcopy(problem)
    updated.update(courts=[c.strip() for c in courts.split(',') if c.strip()],
                   rest=whole_minutes(rest, 'Minimum rest'),
                   horizon=whole_minutes(horizon, 'Event end', 1), matches=matches)
    return updated
