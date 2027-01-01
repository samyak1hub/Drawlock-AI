"""Compare complete observed match timings with an exported approved event."""
import argparse
from copy import deepcopy
import csv
import json
import io
from pathlib import Path
import re

from event_store import parse_backup
from verifier import verify_schedule


def evaluate(event, rows):
    approved = event['published']
    if not approved:
        raise ValueError('An approved schedule is required')
    expected={m['id']:m for m in approved}
    actual=[]
    seen=set()
    for row in rows:
        key=row['id']
        if key not in expected or key in seen:
            raise ValueError('Actual log must have unique approved match IDs')
        seen.add(key)
        start,end=row['actual_start'],row['actual_end']
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            raise ValueError('Actual start and end must be valid whole event minutes')
        court=row['court']
        if not isinstance(court,str) or court not in event['problem']['courts']:
            raise ValueError('Actual court must be a configured court')
        actual.append(dict(id=key,start=start,end=end,court=court))
    if seen != set(expected):
        raise ValueError('A complete log with one row per approved match is required')
    actual_by_id={m['id']:m for m in actual}
    problem=deepcopy(event['problem'])
    for match in problem['matches']:
        slot=actual_by_id[match['id']]
        match['duration']=slot['end']-slot['start']
    details=[]
    for key,old in expected.items():
        new=actual_by_id[key]
        details.append(dict(id=key,planned_start=old['start'],actual_start=new['start'],
            start_difference_minutes=new['start']-old['start'],
            planned_duration=old['end']-old['start'],actual_duration=new['end']-new['start'],
            court_changed=new['court'] != old['court']))
    # A notice is a planning constraint, not a new rest policy imposed after play.
    violations=verify_schedule(problem,actual,started_ids=event.get('started',[]))
    return {'matches':len(actual),
            'late_starts':sum(r['start_difference_minutes']>0 for r in details),
            'early_starts':sum(r['start_difference_minutes']<0 for r in details),
            'total_late_minutes':sum(max(0,r['start_difference_minutes']) for r in details),
            'duration_allowance_mae_minutes':sum(abs(r['actual_duration']-r['planned_duration']) for r in details)/len(details),
            'court_changes':sum(r['court_changed'] for r in details),
            'violations':violations,'details':details,
            'reference_event':{'problem':deepcopy(event['problem']), 'published':deepcopy(approved),
                               'started':list(event.get('started',[]))},
            'note':'Describes the supplied observed log against one approved schedule. Does not establish forecast superiority or a causal scheduling benefit. Check how and when the schedule was frozen.'}


def parse_actual_csv(text):
    with io.StringIO(text, newline='') as handle:
        reader=csv.DictReader(handle)
        if reader.fieldnames != ['id','court','actual_start','actual_end']:
            raise ValueError('CSV columns must be id,court,actual_start,actual_end')
        rows=[]
        for row in reader:
            for field in ('actual_start','actual_end'):
                text=row.get(field,'')
                if not isinstance(text,str) or not re.fullmatch(r'[0-9]+',text.strip()):
                    raise ValueError('CSV times must be non-negative whole event minutes')
                row[field]=int(text)
            rows.append(row)
        return rows


def read_actual(path):
    return parse_actual_csv(path.read_text(encoding='utf-8-sig'))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('event',type=Path,help='Exported approved event JSON')
    parser.add_argument('actual',type=Path,help='CSV with actual timings')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    event=parse_backup(args.event.read_bytes())
    report=evaluate(event,read_actual(args.actual))
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(f"Evaluated {report['matches']} matches with {report['late_starts']} late starts and {len(report['violations'])} violations")
