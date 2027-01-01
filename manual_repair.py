"""Deterministic schedule repairs for organizers without an available LLM."""
from copy import deepcopy

from scheduler import schedule
from verifier import verify_schedule


def propose_repair(problem, published, started, changes, *, now=None):
    if not isinstance(changes, list) or (not changes and now is None):
        raise ValueError('Provide a repair change or the current event minute')
    updated = deepcopy(problem)
    if now is not None:
        if type(now) is not int or now < updated.get('notice', 0):
            raise ValueError('Current event minute must be a whole number at least the existing notice time')
        updated['notice'] = now
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError('Each change must be an object')
        if change.get('kind') == 'closure' and set(change) == {'kind','court','start','end'}:
            updated.setdefault('closures', []).append({k: change[k] for k in ('court','start','end')})
        elif change.get('kind') == 'duration' and set(change) == {'kind','id','duration'}:
            match = next((m for m in updated['matches'] if m['id'] == change['id']), None)
            if match is None:
                raise ValueError('Choose an existing match ID')
            match['duration'] = change['duration']
        else:
            raise ValueError('Supported changes are court closure and match duration')
    result = schedule(updated, published_schedule=published, started_ids=started)
    if result['status'] in ('OPTIMAL','FEASIBLE'):
        errors = verify_schedule(updated, result['matches'], started_ids=started)
        if errors:
            raise RuntimeError(f'Repair failed independent verification: {errors}')
    return {'problem':updated, 'result':result}
