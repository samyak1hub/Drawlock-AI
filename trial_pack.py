"""Export a frozen approved event and blank observations for a supervised trial."""
import csv
import io
import json
from zipfile import ZipFile, ZIP_DEFLATED

from event_store import parse_backup


INSTRUCTIONS = """DrawLock AI tournament trial

Download this pack before play and keep it unchanged as your reference.
approved-event.json contains the verified approved schedule at download time.
planned-schedule.csv is a readable reference timetable.
actual-timings.csv has the corresponding match IDs and planned courts, with
blank observation fields. Record the court actually used, actual_start and
actual_end. Times must be whole minutes since one agreed event start (minute 0).
Do not copy planned times into observation fields. Record every match once.
Keep these exact four CSV columns. Blank times deliberately fail evaluation.

After play, open Model & evaluation, upload the completed actual-timings.csv
and approved-event.json as the original approved event, then evaluate and
save the trial report. If the schedule was repaired during play, preserve this
original reference and save repaired events separately. Retain organizer notes
about disruptions, overrides and the timing method alongside this pack.

This pack contains player names and event details. Share it with the trial
organizer as appropriate. A single observed event does not establish that ML
or a scheduling policy outperforms alternatives.
"""


def build_trial_pack(event):
    """Return a ZIP without inventing observations or mutating the supplied event."""
    encoded = json.dumps(event, ensure_ascii=False, indent=2).encode('utf-8')
    frozen = parse_backup(encoded)
    if not frozen['published']:
        raise ValueError('Approve a schedule before exporting a trial pack')
    slots = sorted(frozen['published'], key=lambda m: (m['start'], m['court'], m['id']))
    actual = io.StringIO(newline='')
    writer = csv.writer(actual)
    writer.writerow(['id', 'court', 'actual_start', 'actual_end'])
    writer.writerows((m['id'], m['court'], '', '') for m in slots)
    planned = io.StringIO(newline='')
    writer = csv.writer(planned)
    writer.writerow(['id', 'court', 'planned_start', 'planned_end'])
    writer.writerows((m['id'], m['court'], m['start'], m['end']) for m in slots)
    output = io.BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('approved-event.json', encoded)
        archive.writestr('actual-timings.csv', actual.getvalue())
        archive.writestr('planned-schedule.csv', planned.getvalue())
        archive.writestr('READ-ME.txt', INSTRUCTIONS)
    return output.getvalue()
