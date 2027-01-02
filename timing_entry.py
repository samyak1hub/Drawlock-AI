"""Validate organizer observations and export a partial or complete timing CSV."""
import csv
import io
import math
from numbers import Real


def timing_csv(rows, event):
    expected = {slot['id'] for slot in event['published']}
    if not expected:
        raise ValueError('An approved reference schedule is required')
    seen, normalized, completed = set(), [], 0
    for row in rows:
        key = row.get('id')
        if not isinstance(key, str) or key not in expected or key in seen:
            raise ValueError('Timing rows must have unique approved match IDs')
        seen.add(key)
        court = row.get('court')
        if not isinstance(court, str) or court not in event['problem']['courts']:
            raise ValueError(f'Choose a configured actual court for {key}')
        values = []
        for field in ('actual_start','actual_end'):
            value = row.get(field)
            if value is None or isinstance(value, Real) and math.isnan(value):
                values.append(None)
            elif isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value != int(value) or value < 0:
                raise ValueError(f'{key} {field} must be a non-negative whole event minute or blank')
            else:
                values.append(int(value))
        start, end = values
        if end is not None and (start is None or end <= start):
            raise ValueError(f'{key} needs an actual start and a later actual end')
        completed += start is not None and end is not None
        normalized.append(dict(id=key,court=court,actual_start=start,actual_end=end))
    if seen != expected:
        raise ValueError('Timing rows must cover the frozen reference schedule')
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output,fieldnames=['id','court','actual_start','actual_end'])
    writer.writeheader()
    writer.writerows(normalized)
    return dict(csv=output.getvalue(), completed=completed, total=len(expected), rows=normalized)
