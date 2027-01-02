"""Organizer interface for scheduling and rules assistance."""
from base64 import b64encode
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

from scheduler import schedule
from verifier import verify_schedule
from rules_agent import natural_agent
from event_store import list_snapshots, load_snapshot, parse_backup, save_snapshot, validate_result_entry, encode_backup

st.set_page_config(page_title="DrawLock AI", page_icon="🏸", layout="wide")

EXAMPLE = Path(__file__).with_name("example_schedule.json")


def clear_proposal():
    st.session_state.pending = None
    st.session_state.pop('deadline_preview', None)


def review_deadlines():
    option = st.session_state.get('deadline_preview')
    if not option:
        return
    if (st.session_state.pending or option['baseline'] != st.session_state.problem
            or option['published'] != st.session_state.published
            or option['started'] != st.session_state.started):
        st.session_state.pop('deadline_preview', None)
        return
    st.subheader('Later start deadlines')
    st.caption('The original request is infeasible. Previewing keeps the current schedule in place.')
    st.dataframe(pd.DataFrame(option['rows']), hide_index=True, width='stretch')
    if st.button('Dismiss deadline option'):
        clear_proposal()
        st.rerun()
    if st.button('Preview revised schedule'):
        clear_proposal()
        try:
            revised = option['problem']
            result = schedule(revised, published_schedule=option['published'], started_ids=option['started'])
            propose(revised, result)
            if st.session_state.pending:
                st.session_state.pending['deadline_rows'] = option['rows']
                st.rerun()
        except (ValueError, RuntimeError) as exc:
            st.error(str(exc))


def initialize():
    if "problem" not in st.session_state:
        st.session_state.problem = json.loads(EXAMPLE.read_text())
        st.session_state.published = []
        clear_proposal()
        st.session_state.started = []


def invalidate_forecast():
    st.session_state.pop("ml_forecast", None)
    st.session_state.pop("finals_preview", None)
    st.session_state.pop("recorded_entry", None)
    st.session_state.pop("restored_entry", None)


def invalidate_next_round_draft():
    """Widget callbacks run before approval can consume an outdated draft."""
    had_preview = st.session_state.pop('finals_preview', None)
    pending = st.session_state.get('pending')
    had_draft = bool(pending and pending.get('next_round'))
    if had_draft:
        clear_proposal()
    if had_preview or had_draft:
        st.session_state.next_round_notice = 'Next-round inputs changed. Create a fresh preview before approval.'


def recorded_entry():
    saved = st.session_state.get('recorded_entry')
    if (saved and st.session_state.get('table_results') and saved['problem'] == st.session_state.problem and saved['published'] == st.session_state.published
        and saved['fixture_text'] == st.session_state.get('fixture_input')):
        return deepcopy(saved['entry'])
    return None


def restore_result_entry(state):
    for key in list(st.session_state):
        if key.startswith('results_'):
            del st.session_state[key]
    entry = state.get('result_entry')
    if entry:
        st.session_state.fixture_input = json.dumps(entry['fixture'], indent=2)
        st.session_state.table_results = True
        st.session_state.restored_entry = deepcopy(entry)
        st.session_state.recorded_entry = {'entry':deepcopy(entry), 'fixture_text':st.session_state.fixture_input,
                                            'problem':deepcopy(state['problem']), 'published':deepcopy(state['published'])}


def replace_setup(updated):
    """Validate and archive before changing the active event."""
    schedule(updated, time_limit_seconds=1)
    current = st.session_state
    if current.published:
        save_snapshot("Before setup change", current.problem, current.published,
                      current.started, result_entry=recorded_entry())
    current.problem = updated
    current.published = []
    current.started = []
    clear_proposal()
    invalidate_forecast()
    st.rerun()


def restore_event(restored):
    """Preserve a different approved event before replacing session state."""
    current = st.session_state
    entry = recorded_entry()
    if current.published and (
        current.problem != restored["problem"]
        or current.published != restored["published"]
        or set(current.started) != set(restored["started"])
        or entry != restored.get("result_entry")
    ):
        try:
            save_snapshot("Before event restore", current.problem, current.published,
                          current.started, result_entry=entry)
        except (ValueError, OSError, sqlite3.Error) as exc:
            raise ValueError(f"Could not back up the active tournament. Restore cancelled. {exc}") from exc
    current.problem = restored["problem"]
    current.published = restored["published"]
    current.started = restored["started"]
    clear_proposal()
    invalidate_forecast()
    restore_result_entry(restored)


def propose(problem, result):
    clear_proposal()
    if not isinstance(result, dict) or result.get("status") not in ("OPTIMAL", "FEASIBLE"):
        if isinstance(result, dict) and result.get("status") == "INFEASIBLE" and result.get("conflicts"):
            edits = result.get('deadline_option')
            if edits:
                revised = deepcopy(problem)
                rows = []
                for match in revised['matches']:
                    key = match['id']
                    if key in edits:
                        old, new = edits[key]
                        if (old != match.get('latest') or type(new) is not int or new <= old
                                or key in st.session_state.started or match.get('fixed_start') is not None):
                            raise ValueError('Invalid deadline option')
                        match['latest'] = new
                        rows.append({'Match': key, 'Original latest start': old, 'Proposed latest start': new})
                if len(rows) != len(edits):
                    raise ValueError('Unknown match in deadline option')
                st.session_state.deadline_preview = dict(
                    problem=revised, rows=rows, baseline=deepcopy(st.session_state.problem),
                    published=deepcopy(st.session_state.published), started=list(st.session_state.started))
                return
            for reason in result["conflicts"]:
                st.error(reason)
            return
        st.error(f"Schedule unavailable: {result.get('status', 'unknown') if isinstance(result, dict) else 'invalid result'}")
        return
    if not isinstance(result.get('matches'), list):
        st.error('Schedule unavailable: invalid match list')
        return
    try:
        violations = verify_schedule(problem, result["matches"], started_ids=st.session_state.started,
                                     published_schedule=st.session_state.published or [])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        st.error(f'Schedule unavailable: invalid proposal: {exc}')
        return
    if violations:
        st.error("The independent verifier rejected this schedule.")
        st.json(violations)
        return
    st.session_state.pending = {"problem": deepcopy(problem), "matches": deepcopy(result["matches"]),
                                "baseline_problem": deepcopy(st.session_state.problem),
                                "started": list(st.session_state.started), "published": deepcopy(st.session_state.published)}


def invoke_assistant(message, context):
    try:
        response = natural_agent.invoke({'message':message, 'context':context})['response']
        if not isinstance(response, dict):
            raise ValueError('Invalid assistant response')
        return response
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        return {'error': f'Could not complete assistant request: {exc}'}


def show_schedule(matches):
    if matches:
        st.dataframe(pd.DataFrame(matches).rename(columns={"id": "Match", "court": "Court", "start": "Start", "end": "End"}),
                     hide_index=True, width="stretch")
    else:
        st.caption("No approved schedule yet.")




def download_event_backup(label, state, filename):
    try:
        data = encode_backup(state)
    except (ValueError, KeyError, TypeError) as exc:
        st.warning(f'{label} unavailable: {exc}')
    else:
        st.download_button(label, data, file_name=filename, mime='application/json')


def show_trial_report(report, download_label='Download trial report JSON', filename='drawlock-trial-report.json'):
    st.caption('Comparison source: ' + report.get('reference_source', 'current approved event'))
    t1,t2,t3 = st.columns(3)
    t1.metric('Observed late starts', report['late_starts'])
    t2.metric('Total lateness', f"{report['total_late_minutes']} min")
    t3.metric('Observed constraint violations', len(report['violations']))
    st.dataframe(pd.DataFrame(report['details']), hide_index=True, width='stretch')
    if report['violations']:
        st.json(report['violations'])
    st.caption(report['note'])
    st.download_button(download_label, json.dumps(report, indent=2), file_name=filename, mime='application/json')


initialize()
assets = Path(__file__).with_name("assets")
problem = st.session_state.problem
court_count = len(problem["courts"])
hero = (assets / "dashboard.html").read_text()
st.html(hero.replace("BIRD", "data:image/webp;base64," + b64encode((assets / "shuttle.webp").read_bytes()).decode())
        .replace("VENUE", "data:image/webp;base64," + b64encode((assets / "court.webp").read_bytes()).decode())
        .replace("REST", str(problem["rest"]))
        .replace("HORIZON", str(problem["horizon"]))
        .replace("COURTS", f"{court_count} court" + ("s" if court_count != 1 else ""))
        .replace("COUNT", str(len(problem["matches"])))
        .replace("APPROVED", str(len(st.session_state.published))), unsafe_allow_javascript=True)

tabs = st.tabs(["Schedule", "Rules assistant", "Model & evaluation"])

with tabs[0]:
    problem = st.session_state.problem
    left, right = st.columns([2, 1])
    with left:
        st.subheader("Build your schedule")
        st.caption("An example event is loaded. Update the matches and save the setup before generating a draft.")
    with right:
        st.metric("Approved matches", len(st.session_state.published))
    with st.expander("Save or reopen a tournament"):
        st.caption("Snapshots are stored on this Cloud computer. Save after approving changes.")
        snapshot_name = st.text_input("Snapshot name", value="My tournament")
        if st.button("Save snapshot"):
            try:
                save_snapshot(snapshot_name, st.session_state.problem,
                              st.session_state.published, st.session_state.started, result_entry=recorded_entry())
                st.success("Tournament saved.")
            except (ValueError, OSError, sqlite3.Error) as exc:
                st.error(f"Could not save tournament: {exc}")
        try:
            snapshots = list_snapshots()
        except (ValueError, OSError, sqlite3.Error) as exc:
            snapshots = []
            st.warning(f'Local snapshots unavailable. Download the current event JSON for backup: {exc}')
        if st.session_state.published:
            st.caption('Opening a different event saves your approved tournament locally as '
                       '“Before event restore”. Pending drafts are discarded.')
        if snapshots:
            choices = {f"{item['name']} · {item['created_at']}": item['id'] for item in snapshots}
            selected = st.selectbox("Saved tournaments", list(choices))
            if st.button("Open snapshot"):
                try:
                    restored = load_snapshot(choices[selected])
                    restore_event(restored)
                    st.rerun()
                except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
                    st.error(f"Could not open tournament: {exc}")
            if st.button('Prepare saved-snapshot backup'):
                try:
                    from snapshot_bundle import build_bundle
                    st.session_state.snapshot_backup = {'signature': deepcopy(snapshots), 'data': build_bundle()}
                except (ValueError, OSError, TypeError, sqlite3.Error) as exc:
                    st.session_state.pop('snapshot_backup', None)
                    st.error(f'Could not prepare snapshot backup: {exc}')
            prepared_backup = st.session_state.get('snapshot_backup')
            if prepared_backup and prepared_backup['signature'] == snapshots:
                st.download_button('Download saved snapshots ZIP', prepared_backup['data'],
                                   file_name='drawlock-snapshots.zip', mime='application/zip')
                st.caption('Saved snapshots only. Extract a listed event JSON and use Restore event JSON to reopen it. Keep this ZIP outside the Cloud workspace.')
            elif prepared_backup:
                st.info('Saved snapshots changed. Prepare a fresh backup to include them.')
        export = {"version": 1, "problem": st.session_state.problem,
                  "published": st.session_state.published, "started": st.session_state.started}
        if recorded_entry() is not None:
            export['result_entry'] = recorded_entry()
        download_event_backup("Download current event JSON", export, "drawlock-tournament.json")
        uploaded = st.file_uploader("Restore event JSON", type=["json"], help="Choose a previously downloaded DrawLock event.")
        if uploaded is not None:
            st.caption("Restoring replaces the current event. Download any unsaved setup first.")
            if st.button("Restore uploaded event"):
                try:
                    restored = parse_backup(uploaded.getvalue())
                    restore_event(restored)
                    st.rerun()
                except (ValueError, RuntimeError, OverflowError) as exc:
                    st.error(f"Could not restore event: {exc}")
    with st.form("setup"):
        c1, c2, c3 = st.columns(3)
        courts = c1.text_input("Courts, comma-separated", value=", ".join(problem["courts"]))
        rest = c2.number_input("Minimum rest (minutes)", min_value=0, value=problem["rest"], step=5)
        horizon = c3.number_input("Event end (minutes)", min_value=1, value=problem["horizon"], step=15)
        rows = [{"id": m["id"], "players": ", ".join(m["players"]), "duration": m["duration"],
                 "earliest": m.get("earliest", 0), "fixed_court": m.get("fixed_court", "")} for m in problem["matches"]]
        edited = st.data_editor(pd.DataFrame(rows), num_rows="dynamic", hide_index=True, width="stretch",
                                column_config={"id": "Match ID", "players": "Players, comma-separated", "duration": "Duration (min)", "earliest": "Earliest start", "fixed_court": "Fixed court (optional)"})
        if st.session_state.published:
            st.caption('Changing the setup saves “Before setup change” locally and clears the '
                       'approved schedule. Generate a new schedule after saving.')
        saved = st.form_submit_button("Save setup")
    if saved:
        try:
            if st.session_state.started:
                raise ValueError("Cannot replace the setup while matches are marked started.")
            from setup_entry import updated_problem
            updated = updated_problem(problem, edited.to_dict('records'), courts, rest, horizon)
            original = updated_problem(problem, rows, ", ".join(problem["courts"]),
                                       problem["rest"], problem["horizon"])
            if updated == original:
                st.info("Setup unchanged. The current schedule and draft are preserved.")
            else:
                replace_setup(updated)

        except (ValueError, TypeError, KeyError, OverflowError, RuntimeError, OSError, sqlite3.Error) as exc:
            st.error(f"Could not save setup: {exc}")
    st.divider()
    a, b = st.columns([1, 2])
    with a:
        if st.button("Generate schedule", type="primary", width="stretch"):
            clear_proposal()
            try:
                propose(problem, schedule(problem, published_schedule=st.session_state.published,
                                          started_ids=st.session_state.started))
            except (ValueError, RuntimeError) as exc:
                st.error(str(exc))
        started = st.multiselect("Matches already started", [m["id"] for m in st.session_state.published],
                                 default=st.session_state.started)
        if started != st.session_state.started:
            st.session_state.started = started
            clear_proposal()
        with st.expander('Repair without the AI assistant'):
            repair_kind = st.selectbox('Manual repair type', ['Court closure', 'Match duration', 'Current event time'])
            with st.form('manual_repair'):
                manual_changes, manual_now = [], None
                if repair_kind == 'Court closure':
                    repair_court = st.selectbox('Closed court', problem['courts'])
                    closure_start = st.number_input('Closure starts at minute', min_value=0, value=0)
                    closure_end = st.number_input('Closure ends at minute', min_value=1, value=15)
                    manual_changes = [{'kind':'closure', 'court':repair_court, 'start':closure_start, 'end':closure_end}]
                elif repair_kind == 'Match duration':
                    repair_id = st.selectbox('Match to update', [m['id'] for m in problem['matches']])
                    repair_duration = st.number_input('Updated match duration (minutes)', min_value=1, value=30)
                    manual_changes = [{'kind':'duration', 'id':repair_id, 'duration':repair_duration}]
                else:
                    manual_now = st.number_input('Current event minute for repair', min_value=problem.get('notice',0),
                                                 value=problem.get('notice',0))
                manual_submit = st.form_submit_button('Propose manual repair')
            st.caption('Running matches keep their approved start and court. Current time moves only unstarted matches forward. Infeasible repairs are refused. Review and approve every draft.')
            if manual_submit:
                try:
                    from manual_repair import propose_repair
                    repair = propose_repair(problem, st.session_state.published, st.session_state.started,
                                             manual_changes, now=manual_now)
                    propose(repair['problem'], repair['result'])
                except (ValueError, KeyError, TypeError, RuntimeError) as exc:
                    clear_proposal()
                    st.error(f'Could not repair schedule: {exc}')
        request = st.text_area("Request a change", placeholder="Court 1 is closed from minute 90 to 120. Repair the schedule.")
        if st.button("Ask DrawLock", width="stretch", disabled=not request.strip()):
            clear_proposal()
            context = {"problem": problem, "published_schedule": st.session_state.published,
                       "started_ids": st.session_state.started}
            with st.spinner("Checking your request…"):
                response = invoke_assistant(request, context)
            st.session_state.last_response = response
            if response.get("error"):
                st.error(response["error"])
            elif response.get("question"):
                st.info(response["question"])
            elif response.get("action") in ("schedule", "repair"):
                try:
                    proposed_problem = deepcopy(problem)
                    for change in response.get("changes", []):
                        if change["kind"] == "closure":
                            proposed_problem.setdefault("closures", []).append({k: change[k] for k in ("court", "start", "end")})
                        elif change["kind"] == "duration":
                            match = next((m for m in proposed_problem['matches'] if m['id'] == change['id']), None)
                            if match is None:
                                raise ValueError('Assistant referenced an unknown match ID')
                            match['duration'] = change['duration']
                        else:
                            raise ValueError('Unsupported assistant change')
                    propose(proposed_problem, response.get("result") or {})
                except (ValueError, KeyError, TypeError) as exc:
                    st.error(f'Could not apply assistant proposal: {exc}')
            else:
                st.info(response.get("answer", "No scheduling change was proposed."))
    with b:
        st.subheader("Approved schedule")
        show_schedule(st.session_state.published)
        review_deadlines()
        pending = st.session_state.pending
        if pending:
            st.subheader("Draft for review")
            if pending.get('deadline_rows'):
                st.warning('Approval will extend the following start deadlines and apply the draft.')
                st.dataframe(pd.DataFrame(pending['deadline_rows']), hide_index=True, width='stretch')
            if pending.get('next_round'):
                st.caption('Next-round draft. Approval saves a local snapshot of the completed round and results, then replaces the active schedule.')
            backup_name = None
            show_schedule(pending["matches"])
            if pending['published'] and not pending.get('next_round'):
                from schedule_review import compare_schedules
                review = compare_schedules(pending['published'], pending['matches'],
                                           approved_problem=pending.get('baseline_problem', st.session_state.problem),
                                           proposed_problem=pending['problem'])
                review['started_ids'] = list(pending['started'])
                if pending.get('deadline_rows'):
                    backup_name = 'Before deadline change'
                elif review['changes'] or pending['problem'] != st.session_state.problem:
                    backup_name = 'Before schedule repair'
                if backup_name:
                    st.caption(f'Approval first saves the current schedule locally as “{backup_name}”. '
                               'Use Open snapshot to recover it.')
                counts = review['counts']
                st.caption(f"Compared with the approved schedule: {counts['changed']} changed, {counts['unchanged']} unchanged, {counts['added']} added and {counts['removed']} removed matches.")
                st.caption(f"{counts['start_changes']} start changes, {counts['court_changes']} court changes and {counts['duration_changes']} duration changes. Total absolute start shift: {review['total_absolute_start_shift_minutes']} minutes.")
                if review['changes']:
                    st.dataframe(pd.DataFrame(review['changes']), hide_index=True, width='stretch')
                if review['problem_changes']:
                    st.write('Proposed input changes')
                    st.dataframe(pd.DataFrame([dict(row, previous=json.dumps(row['previous'], ensure_ascii=False),
                                                      proposed=json.dumps(row['proposed'], ensure_ascii=False))
                                               for row in review['problem_changes']]), hide_index=True, width='stretch')
                st.caption(review['note'])
                st.download_button('Download draft comparison JSON', json.dumps(review, indent=2),
                                   file_name='drawlock-draft-comparison.json', mime='application/json')
            if st.button('Discard draft'):
                clear_proposal()
                st.rerun()
            approve_label = 'Approve revised deadlines and schedule' if pending.get('deadline_rows') else 'Approve draft'
            if st.button(approve_label, type="primary"):
                transition = pending.get('next_round', False)
                if (pending["started"] != st.session_state.started or pending["published"] != st.session_state.published
                    or pending.get('baseline_problem', st.session_state.problem) != st.session_state.problem):
                    clear_proposal()
                    st.error("The event changed. Generate the draft again.")
                elif verify_schedule(
                    pending["problem"], pending["matches"],
                    started_ids=[] if transition else pending["started"],
                    published_schedule=pending["published"] or [],
                ):
                    clear_proposal()
                    st.error("The draft no longer passes verification.")
                else:
                    if backup_name:
                        try:
                            save_snapshot(backup_name, st.session_state.problem,
                                          st.session_state.published, st.session_state.started,
                                          result_entry=recorded_entry())
                        except (ValueError, OSError, sqlite3.Error) as exc:
                            st.error(f'Could not save the previous schedule. Approval was not applied: {exc}')
                            st.stop()
                    if transition:
                        try:
                            save_snapshot('Completed round before advancement', st.session_state.problem,
                                          st.session_state.published, st.session_state.started,
                                          result_entry=pending['completed_entry'])
                        except (ValueError, OSError, sqlite3.Error) as exc:
                            st.error(f'Could not archive completed round. Approval was not applied: {exc}')
                            st.stop()
                        st.session_state.started = []
                    st.session_state.problem = deepcopy(pending["problem"])
                    st.session_state.published = deepcopy(pending["matches"])
                    clear_proposal()
                    invalidate_forecast()
                    st.success("Schedule approved.")
                    st.rerun()

with tabs[1]:
    st.subheader("Ask about the rules")
    st.caption("Answers cite the available BWF Laws. Check the applicable tournament policy for scheduling rules.")
    question = st.text_input("Your question", placeholder="How many points win a game?")
    if st.button("Find an answer", disabled=not question.strip()):
        with st.spinner("Searching the rulebook…"):
            response = invoke_assistant(question, {})
        st.session_state.rule_answer = {'question':question, 'response':response}
    saved_answer = st.session_state.get('rule_answer')
    if saved_answer and saved_answer['question'] == question:
        response = saved_answer['response']
        if response.get('error'):
            st.error(response['error'])
        else:
            try:
                from rule_answer import prepare_answer
                answer_record = prepare_answer(response)
            except (ValueError, KeyError, TypeError) as exc:
                st.error(f'Could not display rule answer: {exc}')
            else:
                st.write(answer_record['answer'])
                for index, citation in enumerate(answer_record['citations'], 1):
                    st.text(f"{citation['title']} · page {citation['page']}")
                    if citation.get('quote'):
                        st.text(citation['quote'])
                    st.link_button(f'Open rule source {index}', citation['url'])
                st.caption(answer_record['note'])
                st.download_button('Download rule answer JSON',
                                   json.dumps(dict(question=question, **answer_record), indent=2),
                                   file_name='drawlock-rule-answer.json', mime='application/json')
    elif saved_answer:
        st.info('Question changed. Find an answer again for the current question.')

with tabs[2]:
    st.subheader("Evaluation results")
    st.caption("Historical results use four tournament editions and a simulated two-court schedule.")
    results = json.loads(Path(__file__).with_name("historical_results.json").read_text())
    columns = st.columns(3)
    columns[0].metric("Duration MAE", f"{results['duration']['model']['mae']:.1f} min")
    columns[1].metric("P80 coverage", f"{results['duration']['model']['p80_coverage']:.1%}")
    columns[2].metric("Winner log loss", f"{results['winner']['logistic_elo']['log_loss']:.3f}")
    st.caption("These are historical test results. P80 coverage is an observed proportion, not a guarantee.")
    with st.expander('Doubles scheduling benchmark'):
        from evaluation_evidence import load_doubles
        try:
            runs, totals = load_doubles()
        except (OSError, ValueError) as exc:
            st.warning(f'Doubles benchmark unavailable. {exc}')
        else:
            infeasible = totals['explained'] + totals['verified_options'] + totals['unexplained']
            st.write(f"Of {totals['total']} simulated draws, {totals['feasible']} were feasible, "
                     f"{infeasible} were infeasible and {totals['unknown']} had no solver decision.")
            direct, revised, unresolved = st.columns(3)
            direct.metric('Direct explanations', totals['explained'])
            revised.metric('Verified deadline options', totals['verified_options'])
            unresolved.metric('Unresolved conflicts', totals['unexplained'])
            st.caption('Each option required later start deadlines. The original draw remained infeasible. '
                       'These simulations use six doubles matches and two courts per draw.')
            st.dataframe(pd.DataFrame(runs), hide_index=True, width='stretch')
            st.download_button('Download doubles benchmark JSON', json.dumps(runs, indent=2),
                               file_name='deadline_results.json', mime='application/json')
    with st.expander('Rule retrieval and agent evaluation evidence'):
        from evaluation_evidence import load_evidence
        evidence, evidence_errors = load_evidence()
        for name, error in evidence_errors.items():
            st.warning(f'Stored evaluation unavailable — {name}: {error}')
        if evidence:
            st.caption('Stored development evidence. These sets measure different things and are not pooled into one accuracy score. Latest extra live responses include targeted retests.')
            st.dataframe(pd.DataFrame([dict(Evaluation=name, **item['counts'])
                                      for name, item in evidence.items()]), hide_index=True, width='stretch',
                         column_config={'total':'Cases', 'passed':'Passed cases',
                                        'hit_at_1':'Top-1 page hits', 'hit_at_3':'Top-3 page hits'})
            evidence_name = st.selectbox('Evaluation evidence set', list(evidence))
            selected_evidence = evidence[evidence_name]
            st.caption(selected_evidence['scope'])
            if selected_evidence['report'].get('note') or selected_evidence['report'].get('description'):
                st.caption(selected_evidence['report'].get('note') or selected_evidence['report']['description'])
            with st.expander('Inspect stored evaluation cases'):
                st.json(selected_evidence['report']['cases'])
            st.download_button('Download selected evaluation evidence JSON',
                               json.dumps(selected_evidence['report'], indent=2),
                               file_name=selected_evidence['filename'], mime='application/json')
    with st.expander('Duration model versus stronger baselines'):
        comparison = json.loads(Path(__file__).with_name('duration_comparison.json').read_text())
        st.caption(f"{comparison['test_matches']} holdout matches across {len(comparison['editions'])} editions. Baseline quantiles use training data only.")
        st.dataframe(pd.DataFrame([dict(Method=name, **metrics) for name, metrics in comparison['overall'].items()]),
                     hide_index=True, width='stretch')
        st.caption('Lower MAE and pinball loss are better. Compare coverage alongside average allowance; larger allowances can raise coverage.')
        omissions = comparison.get('leave_one_edition_out')
        if omissions:
            st.write('Does one tournament drive the result?')
            st.caption('Each row excludes one edition from scoring. Forecasts stay fixed. '
                       'Negative error differences favor the model. Positive allowance differences reserve more time.')
            baselines = {
                'Discipline and round': 'discipline_round',
                'Discipline': 'discipline',
                'Discipline and round plus two minutes': 'discipline_round_plus_two',
            }
            baseline = st.selectbox('Compare duration forecasts with', list(baselines))
            method = baselines[baseline]
            rows = []
            for edition, item in omissions.items():
                delta = item['model_minus_baseline'][method]
                rows.append({'Excluded edition': edition, 'Matches scored': item['retained_matches'],
                             'MAE difference (min)': delta['mae_minutes'],
                             'P80 loss difference': delta['p80_pinball'],
                             'Allowance difference (min)': delta['mean_allowance_minutes']})
            st.dataframe(pd.DataFrame(rows).round(3), hide_index=True, width='stretch')
        st.caption(comparison['limitations'])
        st.download_button('Download duration baseline comparison', json.dumps(comparison, indent=2),
                           file_name='duration-comparison.json', mime='application/json')
    with st.expander('Duration policies in simulated scheduling'):
        replay = json.loads(Path(__file__).with_name('delay_results.json').read_text())
        st.caption(f"{replay['session_count']} simulated sessions. Compare late starts and delay together with reserved minutes.")
        st.dataframe(pd.DataFrame([dict(Policy=name, **{key: values[key] for key in
                        ('matches', 'late_starts', 'delay_minutes', 'reserved_minutes')})
                        for name, values in replay['totals'].items()]), hide_index=True, width='stretch')
        st.dataframe(pd.DataFrame([dict(Baseline=name, **values)
                                  for name, values in replay['paired_model_p80'].items()]),
                     hide_index=True, width='stretch')
        st.caption(replay['limitations'])
        st.download_button('Download scheduling replay comparison', json.dumps(replay, indent=2),
                           file_name='scheduling-replay.json', mime='application/json')
    with st.expander('Record actual match timings'):
        st.caption('Freeze the approved schedule before play. Enter observed whole minutes since the agreed event start. Entries stay in this session; download progress before closing it.')
        timing_upload = st.file_uploader('Resume timing log JSON', type=['json'])
        if timing_upload is not None:
            st.caption('Resuming loads only the timing log. Download and discard an existing session log before replacing it.')
            if st.button('Resume uploaded timing log', disabled=bool(st.session_state.get('timing_log'))) and not st.session_state.get('timing_log'):
                try:
                    from timing_log_backup import parse_timing_log
                    resumed = parse_timing_log(timing_upload.getvalue())
                    serial = st.session_state.get('timing_log_serial', 0) + 1
                    st.session_state.timing_log_serial = serial
                    st.session_state.timing_log = dict(resumed, editor_key=f'observed_timing_{serial}')
                except (ValueError, KeyError, TypeError) as exc:
                    st.error(f'Could not resume timing log: {exc}')
        if st.button('Start timing log from approved schedule', disabled=not st.session_state.published or bool(st.session_state.get('timing_log'))):
            try:
                frozen = json.loads(encode_backup({'version':1, 'problem':st.session_state.problem,
                                      'published':st.session_state.published, 'started':st.session_state.started}))
                serial = st.session_state.get('timing_log_serial', 0) + 1
                st.session_state.timing_log_serial = serial
                st.session_state.timing_log = {'event':frozen, 'editor_key':f'observed_timing_{serial}'}
            except (ValueError, KeyError, TypeError) as exc:
                st.error(f'Could not start timing log: {exc}')
        recording = st.session_state.get('timing_log')
        if recording:
            reference = recording['event']
            if reference['problem'] != st.session_state.problem or reference['published'] != st.session_state.published:
                st.info('The active event differs from this timing log. This log keeps its original frozen reference.')
            timing_rows = recording.get('rows') or [{'id':slot['id'], 'court':slot['court'], 'actual_start':None, 'actual_end':None}
                                                   for slot in reference['published']]
            entered_timings = st.data_editor(pd.DataFrame(timing_rows), hide_index=True, width='stretch',
                disabled=['id'], key=recording['editor_key'],
                column_config={'court':st.column_config.SelectboxColumn('Actual court', options=reference['problem']['courts'], required=True),
                               'actual_start':st.column_config.NumberColumn('Actual start minute', min_value=0, step=1),
                               'actual_end':st.column_config.NumberColumn('Actual end minute', min_value=0, step=1)})
            try:
                from timing_entry import timing_csv
                observed = timing_csv(entered_timings.to_dict('records'), reference)
            except (ValueError, KeyError, TypeError) as exc:
                st.session_state.pop('recorded_timing_report', None)
                st.error(f'Check timing entries: {exc}')
            else:
                st.caption(f"Recorded {observed['completed']} of {observed['total']} complete match timings. Blank times are retained in partial CSVs; evaluation requires every match to be complete.")
                st.download_button('Download recorded timings CSV', observed['csv'],
                                   file_name='drawlock-actual-timings.csv', mime='text/csv')
                try:
                    from timing_log_backup import encode_timing_log
                    log_backup = encode_timing_log(reference, observed['rows'])
                except (ValueError, KeyError, TypeError) as exc:
                    st.warning(f'Timing log backup unavailable: {exc}')
                else:
                    st.download_button('Download resumable timing log JSON', log_backup,
                                       file_name='drawlock-timing-log.json', mime='application/json')
                cached = st.session_state.get('recorded_timing_report')
                if cached and (cached['editor_key'] != recording['editor_key'] or cached['event'] != reference or cached['rows'] != observed['rows']):
                    st.session_state.pop('recorded_timing_report', None)
                if st.button('Evaluate recorded timings', disabled=observed['completed'] != observed['total']):
                    try:
                        from evaluate_trial import evaluate
                        report = evaluate(reference, observed['rows'])
                        report['reference_source'] = 'frozen recording reference'
                        st.session_state.recorded_timing_report = {'editor_key':recording['editor_key'],
                            'event':deepcopy(reference), 'rows':deepcopy(observed['rows']), 'report':report}
                    except (ValueError, KeyError, TypeError) as exc:
                        st.session_state.pop('recorded_timing_report', None)
                        st.error(f'Could not evaluate recorded timings: {exc}')
                cached = st.session_state.get('recorded_timing_report')
                if cached:
                    show_trial_report(cached['report'], 'Download recorded timing report JSON',
                                      'drawlock-recorded-timing-report.json')
            download_event_backup('Download timing reference JSON', reference, 'drawlock-timing-reference.json')
            st.caption('Evaluate completed entries here, or upload the CSV and reference in the comparison panel below. Download progress before discarding the session log.')
            if st.button('Discard session timing log'):
                st.session_state.pop('timing_log', None)
                st.session_state.pop('recorded_timing_report', None)
                st.rerun()
    with st.expander("Compare an actual timing log with this event"):
        st.caption("Use the approved schedule frozen before play. Upload one row per match with id, court, actual_start and actual_end in whole event minutes.")
        if st.session_state.published:
            from trial_pack import build_trial_pack
            trial_event = {'version': 1, 'problem': st.session_state.problem,
                           'published': st.session_state.published, 'started': st.session_state.started}
            try:
                trial_pack = build_trial_pack(trial_event)
            except (ValueError, KeyError, TypeError) as exc:
                st.warning(f'Trial pack unavailable until the approved event verifies: {exc}')
            else:
                st.download_button('Download trial pack before play', trial_pack,
                                   file_name='drawlock-trial-pack.zip', mime='application/zip')
            st.caption('Includes this approved event, its planned timetable and a matching CSV with blank actual times. Keep the original pack when repairing the schedule.')
        else:
            st.caption('Approve a schedule to download its trial pack.')
        trial_upload = st.file_uploader("Actual timing log CSV", type=['csv'])
        baseline_upload = st.file_uploader("Original approved event JSON (optional)", type=['json'],
                                          help="Upload the export saved before play to compare against that schedule instead of the current event.")
        baseline_bytes = baseline_upload.getvalue() if baseline_upload is not None else None
        if st.button("Evaluate actual timings", disabled=trial_upload is None or (baseline_upload is None and not st.session_state.published)):
            try:
                from evaluate_trial import evaluate, parse_actual_csv
                event = {'problem':deepcopy(st.session_state.problem),
                         'published':deepcopy(st.session_state.published), 'started':list(st.session_state.started)}
                if baseline_bytes is not None:
                    event = parse_backup(baseline_bytes)
                raw = trial_upload.getvalue()
                if len(raw) > 2 * 1024 * 1024:
                    raise ValueError("Timing log must be no larger than 2 MB")
                report = evaluate(event, parse_actual_csv(raw.decode('utf-8-sig')))
                report['reference_source'] = 'uploaded approved event' if baseline_bytes is not None else 'current approved event'
                st.session_state.trial_report = {'event':event, 'raw':raw, 'baseline':baseline_bytes, 'report':report}
            except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
                st.session_state.pop('trial_report', None)
                st.error(f"Could not evaluate timing log: {exc}")
        trial = st.session_state.get('trial_report')
        if (trial and trial_upload is not None and trial['raw'] == trial_upload.getvalue()
            and trial.get('baseline') == baseline_bytes
            and (baseline_bytes is not None or (trial['event']['problem'] == st.session_state.problem
            and trial['event']['published'] == st.session_state.published
            and trial['event']['started'] == st.session_state.started))):
            report = trial['report']
            show_trial_report(report)
    st.divider()
    st.subheader("Forecast a tournament draw")
    mode = st.radio("Draw type", ["Semifinal feeders", "Known participants"], horizontal=True)
    st.caption("Known participants supports R32, R16, QF, SF and Final. All entered matches are scheduled on one shared timeline without bracket advancement. Semifinal feeders require two matches per discipline and support feeder ordering.")
    draw_file = "example_draw.json" if mode == "Semifinal feeders" else "example_known_draw.json"
    table_draw = st.checkbox("Build the known-participant draw in a table") if mode == "Known participants" else False
    draw_error = None
    if table_draw:
        sample = json.loads(Path(__file__).with_name(draw_file).read_text())
        d1,d2,d3 = st.columns(3)
        forecast_date = d1.text_input("Forecast event date (YYYY-MM-DD)", value=sample['date'])
        forecast_rest = d2.number_input("Forecast minimum rest (minutes)", min_value=0, value=sample['rest'])
        forecast_horizon = d3.number_input("Forecast event end (minutes)", min_value=1, value=sample['horizon'])
        forecast_courts = st.text_input("Forecast courts, comma-separated", value=', '.join(sample['courts']))
        st.caption("Enter one player per side for singles. For doubles, separate the two names with |. The sample includes fictional participants.")
        sample_rows = [dict(m, side_a=' | '.join(m['side_a']), side_b=' | '.join(m['side_b'])) for m in sample['matches']]
        match_rows = st.data_editor(pd.DataFrame(sample_rows), hide_index=True, num_rows='dynamic', width='stretch', key='known_draw_editor',
                                   column_config={'discipline':st.column_config.SelectboxColumn('Discipline',options=['MS','WS','MD','WD','XD'],required=True),
                                                  'round':st.column_config.SelectboxColumn('Round',options=['R32','R16','QF','SF','Final'],required=True)})
        try:
            from draw_entry import known_draw
            draw_text = json.dumps(known_draw(match_rows.to_dict('records'), forecast_date,
                                             [c.strip() for c in forecast_courts.split(',') if c.strip()],
                                             forecast_rest, forecast_horizon), sort_keys=True)
        except (ValueError, TypeError) as exc:
            draw_error = str(exc)
            draw_text = ''
            st.info(draw_error)
    else:
        draw_text = st.text_area("Tournament draw JSON", value=Path(__file__).with_name(draw_file).read_text(), height=260, key="draw_" + mode)
    use_weighting = st.checkbox("Experiment with winner-weighted feeder ordering") if mode == "Semifinal feeders" else False
    if st.button("Forecast and verify semifinals", disabled=draw_error is not None):
        try:
            import tournament_ml
            draw = json.loads(draw_text)
            history = pd.read_csv(Path(__file__).with_name("matches.csv"))
            forecast = (tournament_ml.plan(draw, history, weighted=use_weighting)
                        if mode == "Semifinal feeders" else tournament_ml.plan_known(draw, history))
            if forecast["semifinal_draft"]["status"] not in ("OPTIMAL", "FEASIBLE"):
                raise ValueError(f"No feasible semifinal draft: {forecast['semifinal_draft']['status']}")
            violations = verify_schedule(forecast["semifinal_problem"], forecast["semifinal_draft"]["matches"])
            if violations:
                raise ValueError(f"Draft failed verification: {violations}")
            st.session_state.ml_forecast = {"draw_text": draw_text, "weighting": use_weighting, "mode": mode,
                                            "published": deepcopy(st.session_state.published),
                                            "problem": deepcopy(st.session_state.problem), "data": forecast}
        except (ValueError, KeyError, FileNotFoundError, OSError, TypeError) as exc:
            st.session_state.pop("ml_forecast", None)
            st.error(f"Forecast unavailable: {exc}")
    forecast_record = st.session_state.get("ml_forecast")
    if forecast_record and forecast_record["draw_text"] == draw_text and forecast_record["weighting"] == use_weighting and forecast_record.get("mode") == mode:
        forecast = forecast_record["data"]
        st.caption(f"Historical results available through {forecast['history_through']}. Unseen players use 1500 Elo. These are estimates for the entered matches.")
        if forecast["cold_starts"]:
            st.warning("No prior rating for " + ", ".join(f"{discipline}: {player}" for discipline, player in forecast["cold_starts"]))
        rows = [{"Match": key, "First team win probability": round(match["probability_a"], 3),
                 "Elo difference (first − second)": round(match["elo_gap"]),
                 "Median duration (min)": round(match["median_duration"], 1),
                 "P80 duration (min)": match["planned_duration"]}
                for key, match in forecast["fixture"]["feeders"].items()]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Median is the model's halfway duration estimate. P80 is the planning allowance, rounded up; it is not a guaranteed upper limit. Elo compares the first team with the second and is discipline-specific. Missing player history uses 1500 Elo.")
        show_schedule(forecast["semifinal_draft"]["matches"])
        if st.session_state.published:
            st.warning("Approving this new draw will replace the current approved schedule. Save a snapshot first if needed.")
        if st.session_state.started:
            st.warning("A match is marked started. Finish or reopen the current tournament before replacing its draw.")
        if st.button("Use forecast as draft", disabled=(forecast_record["published"] != st.session_state.published
                                                    or forecast_record["problem"] != st.session_state.problem
                                                    or bool(st.session_state.started))):
            st.session_state.started = []
            propose(forecast["semifinal_problem"], forecast["semifinal_draft"])
            if st.session_state.pending:
                st.rerun()
    elif forecast_record:
        st.info("Draw inputs changed. Forecast again before using the draft.")
    st.divider()
    st.subheader("Plan the next round from confirmed results")
    if st.session_state.get("next_round_notice"):
        st.info(st.session_state.pop("next_round_notice"))
    st.caption("Enter the fixture and confirmed results. A next match between two bye teams uses an empty feeders list and bye_teams containing two teams. For a partial preview, provide projected finish times for running matches.")
    final_example = json.loads(Path(__file__).with_name("example_finals_input.json").read_text())
    fixture_text = st.text_area("Completed-round fixture JSON", value=json.dumps(final_example["fixture"], indent=2), height=220, key='fixture_input', on_change=invalidate_next_round_draft)
    table_entry = st.checkbox("Enter results in a table", key='table_results', on_change=invalidate_next_round_draft)
    result_rows = None
    if table_entry:
        try:
            import hashlib
            parsed_fixture = json.loads(fixture_text)
            result_ids = list(parsed_fixture['feeders'])
            base_rows = [{'id': key, 'Side A': ', '.join(parsed_fixture['feeders'][key]['side_a']),
                          'Side B': ', '.join(parsed_fixture['feeders'][key]['side_b']),
                          'winner': 'Unrecorded', 'end': None} for key in result_ids]
            restored_entry = st.session_state.get('restored_entry')
            if restored_entry and restored_entry['fixture'] == parsed_fixture:
                for row in base_rows:
                    result = restored_entry['results'].get(row['id'])
                    if result:
                        row.update(winner=result['winner'], end=result['end'])
            editor_key = hashlib.sha256((fixture_text + json.dumps(st.session_state.published)).encode()).hexdigest()
            st.caption("Choose a winning side only for completed matches and enter the actual finish minute. Unrecorded matches are omitted.")
            entered = st.data_editor(pd.DataFrame(base_rows), hide_index=True, width="stretch",
                                     disabled=['id', 'Side A', 'Side B'], key='results_' + editor_key, on_change=invalidate_next_round_draft,
                                     column_config={'winner': st.column_config.SelectboxColumn('Winning side', options=['Unrecorded','a','b'], required=True),
                                                    'end': st.column_config.NumberColumn('Actual finish minute', min_value=0, step=1)})
            result_rows = entered.to_dict('records')
            results_text = json.dumps(result_rows)
            from result_entry import confirmed_results
            entry = {'fixture': parsed_fixture, 'results': confirmed_results(result_rows, result_ids)}
            try:
                validate_result_entry(entry, st.session_state.problem, st.session_state.published)
                st.session_state.recorded_entry = {'entry': entry, 'fixture_text':fixture_text,
                                                    'problem':deepcopy(st.session_state.problem),
                                                    'published':deepcopy(st.session_state.published)}
            except (ValueError, KeyError, TypeError):
                st.session_state.pop('recorded_entry', None)
        except (ValueError, KeyError, TypeError) as exc:
            st.session_state.pop('recorded_entry', None)
            results_text = ''
            st.error(f"Check the fixture and result entries: {exc}")
    else:
        results_text = st.text_area("Confirmed winners and finish times JSON", value=json.dumps(final_example["results"], indent=2), height=150, on_change=invalidate_next_round_draft)
    finals_now = st.number_input("Current time in event minutes", min_value=0, value=50, on_change=invalidate_next_round_draft)
    partial_mode = st.checkbox("Preview while the round is incomplete", on_change=invalidate_next_round_draft)
    running_text = st.text_area("Running feeder projected end times JSON", value="{}", height=100, on_change=invalidate_next_round_draft,
                                help='For example {"SF1": 75}. Use event minutes and include every marked started match without a result.') if partial_mode else "{}"
    repair_future = st.checkbox("Repair future feeder times if needed", on_change=invalidate_next_round_draft) if partial_mode else False
    next_ml = st.checkbox('Use ML forecasts for confirmed next-round matches', on_change=invalidate_next_round_draft) if not partial_mode else False
    next_day = st.text_input('Next-round event date (YYYY-MM-DD)', value='2026-07-12', on_change=invalidate_next_round_draft) if next_ml else ''
    if next_ml:
        st.caption('Each next-match definition needs discipline and round. ML replaces its duration with a P80 allowance. Ratings use history before the event date, without updating from this round.')
    if st.button("Create next-round preview"):
        try:
            from advance_finals import advance_stage, preview_partial_stage
            planner = preview_partial_stage if partial_mode else advance_stage
            if table_entry:
                from result_entry import confirmed_results
                if result_rows is None:
                    raise ValueError("Provide a valid fixture first")
                parsed_results = confirmed_results(result_rows, json.loads(fixture_text)['feeders'])
            else:
                parsed_results = json.loads(results_text)
            running = json.loads(running_text)
            if partial_mode:
                if not set(st.session_state.started) - set(parsed_results) <= set(running):
                    raise ValueError("Provide projected end times for all marked started matches without results.")
                output = planner(st.session_state.problem, st.session_state.published,
                                 json.loads(fixture_text), parsed_results, finals_now, running=running,
                                 repair_future=repair_future)
            elif next_ml:
                from tournament_ml import plan_next_stage
                output = plan_next_stage(st.session_state.problem, st.session_state.published,
                                         json.loads(fixture_text), parsed_results, finals_now, next_day,
                                         pd.read_csv(Path(__file__).with_name('matches.csv')))
            else:
                output = planner(st.session_state.problem, st.session_state.published,
                                 json.loads(fixture_text), parsed_results, finals_now)
            if output['draft']['status'] not in ('OPTIMAL', 'FEASIBLE'):
                raise ValueError(f"No feasible next-round draft: {output['draft']['status']}")
            st.session_state.finals_preview = {'output': output, 'fixture': fixture_text, 'results': results_text,
                                               'confirmed_results': deepcopy(parsed_results),
                                               'now': finals_now, 'partial': partial_mode, 'running': running_text, 'repair_future': repair_future,
                                               'next_ml': next_ml, 'next_day': next_day,
                                               'started': deepcopy(st.session_state.started), 'problem': deepcopy(st.session_state.problem),
                                               'published': deepcopy(st.session_state.published)}
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
            st.session_state.pop('finals_preview', None)
            st.error(f"Could not plan next round: {exc}")
    preview = st.session_state.get('finals_preview')
    if (preview and preview['fixture'] == fixture_text and preview['results'] == results_text
        and preview['now'] == finals_now and preview['partial'] == partial_mode and preview['running'] == running_text
        and preview['repair_future'] == repair_future
        and preview.get('next_ml', False) == next_ml and preview.get('next_day', '') == next_day
        and preview['started'] == st.session_state.started and preview['problem'] == st.session_state.problem
        and preview['published'] == st.session_state.published):
        finals = preview['output']
        if 'forecasts' in finals:
            st.caption('ML forecasts use historical results through ' + str(finals['history_through']) + '. P80 allowances are estimates, not upper bounds.')
            st.dataframe(pd.DataFrame([dict(Match=key, probability_a=value['probability_a'],
                                          median_minutes=value['median_duration'], p80_minutes=value['planned_duration'])
                                       for key, value in finals['forecasts'].items()]), hide_index=True, width='stretch')
            if finals['cold_starts']:
                st.warning('No historical rating for: ' + ', '.join(f'{d}: {p}' for d,p in finals['cold_starts']))
        if partial_mode:
            st.warning("Exploratory preview only. Running matches use projected finish times. Future matches may change if repair is enabled. An overrun can invalidate this preview. Record results and rerun when the round is complete.")
            st.write("Awaiting results for: " + ", ".join(finals['deferred']))
            if finals['changed_future']:
                st.write("Proposed changes to future matches")
                st.dataframe(pd.DataFrame([{'Match': item['id'], 'Previous court': item['before']['court'],
                                            'Previous start': item['before']['start'], 'Proposed court': item['after']['court'],
                                            'Proposed start': item['after']['start']} for item in finals['changed_future']]),
                             hide_index=True, width="stretch")
        else:
            st.caption("Use this preview as a draft, then approve it in Schedule. Approval first archives the completed round and results. JSON export is also available.")
        show_schedule(finals['draft']['matches'])
        if not partial_mode:
            if st.button('Use next-round preview as draft'):
                if verify_schedule(finals['problem'], finals['draft']['matches']):
                    st.error('The independent verifier rejected this next-round draft.')
                else:
                    st.session_state.pending = {'problem': deepcopy(finals['problem']),
                        'matches': deepcopy(finals['draft']['matches']), 'next_round': True,
                        'baseline_problem': deepcopy(st.session_state.problem),
                        'started': list(st.session_state.started), 'published': deepcopy(st.session_state.published),
                        'completed_entry': {'fixture': json.loads(fixture_text),
                                            'results': deepcopy(preview['confirmed_results'])}}
                    st.rerun()
            backup = {'version': 1, 'problem': finals['problem'], 'published': [], 'started': []}
            download_event_backup("Download next-round event JSON", backup, "drawlock-next-round.json")
    st.divider()
    st.subheader("Estimate a match duration")
    st.caption("Use ratings available before the match. Enter the first team's Elo minus the second team's Elo.")
    with st.form("forecast"):
        x, y, z = st.columns(3)
        discipline = x.selectbox("Discipline", ["MS", "WS", "MD", "WD", "XD"])
        round_name = y.selectbox("Round", ["R32", "R16", "QF", "SF", "Final"])
        gap = z.number_input("Pre-match Elo difference", value=0.0, step=10.0)
        run_forecast = st.form_submit_button("Estimate duration")
    if run_forecast:
        try:
            from predict_duration import predict_duration
            estimate = predict_duration(pd.DataFrame([{"discipline": discipline, "round": round_name, "elo_gap": gap}])).iloc[0]
            st.write(f"Median estimate: **{estimate.p50_minutes:.0f} minutes** · P80 allowance: **{estimate.p80_minutes:.0f} minutes**")
        except (FileNotFoundError, ValueError, OSError) as exc:
            st.error(f"Forecast unavailable: {exc}. Train the model using the local dataset first.")
    st.divider()
    st.subheader("Prioritize feeder matches")
    st.caption("Enter the bracket and pre-match probabilities to rank unresolved feeders. The ranking estimates conflict reduction.")
    example_bracket = {
        "feeders": {
            "SF1": {"side_a": ["Alice"], "side_b": ["Beth"], "probability_a": 0.5, "planned_duration": 40},
            "SF2": {"side_a": ["Cara"], "side_b": ["Dina"], "probability_a": 0.5, "planned_duration": 40},
            "SF3": {"side_a": ["Alice"], "side_b": ["Eva"], "probability_a": 0.5, "planned_duration": 40},
            "SF4": {"side_a": ["Faye"], "side_b": ["Gina"], "probability_a": 0.5, "planned_duration": 40},
        },
        "finals": {"Singles": ["SF1", "SF2"], "Doubles": ["SF3", "SF4"]},
    }
    bracket_text = st.text_area("Bracket JSON", value=json.dumps(example_bracket, indent=2), height=300)
    if st.button("Rank feeders"):
        try:
            from feeder import rank_feeders
            bracket = json.loads(bracket_text)
            ranking = rank_feeders(bracket["feeders"], bracket["finals"])
            st.dataframe(pd.DataFrame(ranking), hide_index=True, width="stretch")
        except (ValueError, TypeError, KeyError) as exc:
            st.error(f"Could not rank feeders: {exc}")
