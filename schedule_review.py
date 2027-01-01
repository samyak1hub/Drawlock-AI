"""Compare approved and proposed match slots for organizer review."""
from copy import deepcopy


def compare_schedules(approved, proposed):
    def indexed(entries):
        result = {}
        for entry in entries:
            key = entry['id']
            if key in result:
                raise ValueError('Comparison requires unique match IDs')
            result[key] = entry
        return result
    before, after = indexed(approved), indexed(proposed)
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
    return dict(counts=counts, total_absolute_start_shift_minutes=absolute_shift, changes=rows,
                approved=deepcopy(approved), proposed=deepcopy(proposed),
                note='Compares announced slots only. Start shifts apply to IDs present in both schedules. This is a draft review, not an observed delay log or a proof that disruption is minimal.')
