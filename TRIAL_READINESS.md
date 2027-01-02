# DrawLock AI trial readiness

The project is ready for a supervised demonstration using sample tournaments.
The latest full local suite passed 209 tests, and the current GitHub workflow
runs 140 core and 43 UI checks without the excluded datasets or local LLM. These checks establish
software regression coverage, not tournament forecast reliability.

## Supported demonstration

- Forecast known participants across R32, R16, QF, SF and Final, or rank a
  two-semifinal feeder draw. Review median and P80 duration, probabilities,
  Elo differences and missing-history warnings before approving a schedule.
- Schedule and repair known matches using supplied rest, prior finishes and
  court closures. Keep running match starts and courts fixed. Direct repair
  controls also work without an available LLM and still require draft approval.
- Record completed results in a table. Save and reopen snapshots containing
  the fixture and recorded results, or export and restore a JSON backup.
  A portable saved-snapshot ZIP also contains automatic completed-round archives;
  retain it outside the Cloud workspace and restore individual indexed events.
- Advance one completed bracket stage at a time, including singles or doubles
  byes paired with one completed feeder or another bye team. Use the verified
  preview as a draft; approval archives the completed round locally before
  activating the next schedule. Corrected inputs invalidate pending advancement.
- Explore a partial round using projected finishes. Optional future-match
  repairs remain previews with no publication path.
- Ask the local rule assistant for cited passages and inspect the original PDF.

## Before a supervised tournament trial

1. An organizer supplies the event's actual rest rules, court availability,
   match list and bracket mappings. The BWF Laws PDF alone does not establish
   tournament-specific scheduling policy.
2. Check player identities and aliases, especially when one player appears in
   several disciplines. Confirm unfamiliar names and the historical cutoff.
3. Keep a human-operated reference timetable during the trial. Record delays,
   actual start and end times, rejected proposals and manual overrides.
4. Inspect every schedule proposal and rule answer before acting. Start with
   a small practice event and record the reason for each change.
5. Save snapshots and download backups. Current SQLite storage is local to
   one organizer and does not provide managed backup or shared accounts.

## Evidence still needed

Independent natural-language questions with semantic review would provide a
stronger evaluation of the rule assistant. More measured brackets with shared
players are needed to assess the feeder heuristic. Current historical results
do not demonstrate a scheduling advantage from winner weighting. Real trial
logs would measure usability and performance under venue conditions.

No live tournament trial has been recorded in this repository. The current
results should be presented as historical and simulated experiments plus
software and small live-model checks.

## Download a trial pack

After approving a schedule, open Model & evaluation and expand Compare an actual
timing log with this event. Download the trial pack before play. Its ZIP contains
`approved-event.json`, `planned-schedule.csv`, `actual-timings.csv` and recording
instructions. The timing template already has the approved match IDs and courts,
but actual times are intentionally blank. Record the court actually used and
whole minutes since one agreed event start. Keep the original pack unchanged
when repairing schedules. After play, upload the completed CSV and the original
approved event JSON into the evaluator. This preserves the reference timetable
without treating planned times as observations.

Alternatively, start a session timing log in Model & evaluation before play.
Enter observed times in the table, download partial progress during play, and
retain both the completed CSV and its frozen reference JSON for evaluation.
This timing log is separate from saved event snapshots.

Download the resumable timing-log JSON to continue partial observation entry
after closing the browser. Resume it through its dedicated uploader; the
embedded frozen reference stays separate from the active tournament setup.

When all session timing rows are complete, Evaluate recorded timings produces
a report directly against that log's frozen reference. Download the report and
retain the raw observations and reference for independent review.

Event downloads are validated against the same restore rules before export,
and saved snapshots must fit the event backup limit. Resolve any export warning
before relying on that event as a portable backup.
