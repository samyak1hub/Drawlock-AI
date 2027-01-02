"""Compare approved and proposed slots and input definitions for organizer review."""
from copy import deepcopy


def _indexed(entries):
    result = {}
    for entry in entries:
        key = entry['id']
        if key in result:
            raise ValueError('Comparison requires unique match IDs')
        result[key] = entry
    return result


def compare_problems(before, after):
    """List supplied input changes, treating common omitted defaults equally."""
    changes = []
    defaults = {'notice':0, 'closures':[], 'prior':[]}
    for field in sorted((before.keys() | after.keys()) - {'matches'}):
        old, new = before.get(field, defaults.get(field)), after.get(field, defaults.get(field))
        if old != new:
            changes.append(dict(scope='event', id=None, field=field, previous=deepcopy(old), proposed=deepcopy(new)))
    old_matches, new_matches = _indexed(before.get('matches', [])), _indexed(after.get('matches', []))
    defaults = {'earliest':0, 'predecessors':[]}
    for key in sorted(old_matches.keys() | new_matches.keys()):
        old, new = old_matches.get(key), new_matches.get(key)
        if old is None or new is None:
            changes.append(dict(scope='match', id=key, field='definition', previous=deepcopy(old), proposed=deepcopy(new)))
            continue
        for field in sorted((old.keys() | new.keys()) - {'id'}):
            previous, proposed = old.get(field, defaults.get(field)), new.get(field, defaults.get(field))
            if previous != proposed:
                changes.append(dict(scope='match', id=key, field=field, previous=deepcopy(previous), proposed=deepcopy(proposed)))
    return changes


def compare_schedules(approved, proposed, *, approved_problem=None, proposed_problem=None):
    if (approved_problem is None) != (proposed_problem is None):
        raise ValueError('Supply both problems to compare input definitions')
    before, after = _indexed(approved), _indexed(proposed)
    rows = []
    counts = dict(added=0, removed=0, changed=0, unchanged=0, start_changes=0,
                  court_changes=0, duration_changes=0, later_starts=0, earlier_starts=0)
    absolute_shift = 0
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old is None:
            state = 'added'
        elif new is None:
            state = 'removed'
        elif any(old[field] != new[field] for field in ('start','end','court')):
            state = 'changed'
        else:
            state = 'unchanged'
        counts[state] += 1
        shift = None
        if old is not None and new is not None:
            shift = new['start'] - old['start']
            counts['start_changes'] += shift != 0
            counts['later_starts'] += shift > 0
            counts['earlier_starts'] += shift < 0
            counts['court_changes'] += old['court'] != new['court']
            counts['duration_changes'] += old['end']-old['start'] != new['end']-new['start']
            absolute_shift += abs(shift)
        if state != 'unchanged':
            rows.append(dict(id=key, change=state, previous_court=old['court'] if old else None,
                             proposed_court=new['court'] if new else None,
                             previous_start=old['start'] if old else None, proposed_start=new['start'] if new else None,
                             previous_end=old['end'] if old else None, proposed_end=new['end'] if new else None,
                             start_shift_minutes=shift))
    report = dict(counts=counts, total_absolute_start_shift_minutes=absolute_shift, changes=rows,
                approved=deepcopy(approved), proposed=deepcopy(proposed),
                note='Slot counts compare announced times and courts; supplied input changes are listed separately. Start shifts apply to IDs present in both schedules. This is a draft review, not an observed delay log or a proof that disruption is minimal.')
    if approved_problem is not None:
        report['problem_changes'] = compare_problems(approved_problem, proposed_problem)
        report['approved_problem'] = deepcopy(approved_problem)
        report['proposed_problem'] = deepcopy(proposed_problem)
    return report
