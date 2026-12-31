"""Organizer interface for scheduling and rules assistance."""
from base64 import b64encode
from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from scheduler import schedule
from verifier import verify_schedule
from rules_agent import natural_agent
from event_store import list_snapshots, load_snapshot, save_snapshot

st.set_page_config(page_title="DrawLock AI", page_icon="🏸", layout="wide")

EXAMPLE = Path(__file__).with_name("example_schedule.json")


def initialize():
    if "problem" not in st.session_state:
        st.session_state.problem = json.loads(EXAMPLE.read_text())
        st.session_state.published = []
        st.session_state.pending = None
        st.session_state.started = []


def propose(problem, result):
    if result.get("status") not in ("OPTIMAL", "FEASIBLE"):
        st.error(f"Schedule unavailable: {result.get('status', 'unknown')}")
        return
    violations = verify_schedule(problem, result["matches"], started_ids=st.session_state.started)
    if violations:
        st.error("The independent verifier rejected this schedule.")
        st.json(violations)
        return
    st.session_state.pending = {"problem": deepcopy(problem), "matches": deepcopy(result["matches"]),
                                "started": list(st.session_state.started), "published": deepcopy(st.session_state.published)}


def show_schedule(matches):
    if matches:
        st.dataframe(pd.DataFrame(matches).rename(columns={"id": "Match", "court": "Court", "start": "Start", "end": "End"}),
                     hide_index=True, width="stretch")
    else:
        st.caption("No approved schedule yet.")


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
                              st.session_state.published, st.session_state.started)
                st.success("Tournament saved.")
            except (ValueError, OSError) as exc:
                st.error(f"Could not save tournament: {exc}")
        snapshots = list_snapshots()
        if snapshots:
            choices = {f"{item['name']} · {item['created_at']}": item['id'] for item in snapshots}
            selected = st.selectbox("Saved tournaments", list(choices))
            if st.button("Open snapshot"):
                try:
                    restored = load_snapshot(choices[selected])
                    st.session_state.problem = restored["problem"]
                    st.session_state.published = restored["published"]
                    st.session_state.started = restored["started"]
                    st.session_state.pending = None
                    st.rerun()
                except (ValueError, OSError, KeyError) as exc:
                    st.error(f"Could not open tournament: {exc}")
        export = {"version": 1, "problem": st.session_state.problem,
                  "published": st.session_state.published, "started": st.session_state.started}
        st.download_button("Download current event JSON", json.dumps(export, indent=2),
                           file_name="drawlock-tournament.json", mime="application/json")
    with st.form("setup"):
        c1, c2, c3 = st.columns(3)
        courts = c1.text_input("Courts, comma-separated", value=", ".join(problem["courts"]))
        rest = c2.number_input("Minimum rest (minutes)", min_value=0, value=problem["rest"], step=5)
        horizon = c3.number_input("Event end (minutes)", min_value=1, value=problem["horizon"], step=15)
        rows = [{"id": m["id"], "players": ", ".join(m["players"]), "duration": m["duration"],
                 "earliest": m.get("earliest", 0), "fixed_court": m.get("fixed_court", "")} for m in problem["matches"]]
        edited = st.data_editor(pd.DataFrame(rows), num_rows="dynamic", hide_index=True, width="stretch",
                                column_config={"id": "Match ID", "players": "Players, comma-separated", "duration": "Duration (min)", "earliest": "Earliest start", "fixed_court": "Fixed court (optional)"})
        saved = st.form_submit_button("Save setup")
    if saved:
        try:
            court_list = [x.strip() for x in courts.split(",") if x.strip()]
            matches = []
            original = {m["id"]: m for m in problem["matches"]}
            for row in edited.to_dict("records"):
                match = deepcopy(original.get(str(row["id"]), {}))
                match.update(id=str(row["id"]).strip(), players=[p.strip() for p in str(row["players"]).split(",") if p.strip()],
                             duration=int(row["duration"]), earliest=int(row["earliest"]))
                fixed = str(row.get("fixed_court") or "").strip()
                if fixed:
                    match["fixed_court"] = fixed
                else:
                    match.pop("fixed_court", None)
                matches.append(match)
            updated = deepcopy(problem)
            updated.update(courts=court_list, rest=int(rest), horizon=int(horizon), matches=matches)
            # The scheduler validates the full input before state is changed.
            schedule(updated, time_limit_seconds=1)
            st.session_state.problem = updated
            st.session_state.published = []
            st.session_state.pending = None
            st.session_state.started = []
            st.success("Setup saved. Generate a new schedule.")
            st.rerun()
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            st.error(f"Could not save setup: {exc}")
    st.divider()
    a, b = st.columns([1, 2])
    with a:
        if st.button("Generate schedule", type="primary", width="stretch"):
            try:
                propose(problem, schedule(problem, published_schedule=st.session_state.published,
                                          started_ids=st.session_state.started))
            except (ValueError, RuntimeError) as exc:
                st.error(str(exc))
        started = st.multiselect("Matches already started", [m["id"] for m in st.session_state.published],
                                 default=st.session_state.started)
        if started != st.session_state.started:
            st.session_state.started = started
            st.session_state.pending = None
        request = st.text_area("Request a change", placeholder="Court 1 is closed from minute 90 to 120. Repair the schedule.")
        if st.button("Ask DrawLock", width="stretch", disabled=not request.strip()):
            context = {"problem": problem, "published_schedule": st.session_state.published,
                       "started_ids": st.session_state.started}
            with st.spinner("Checking your request…"):
                response = natural_agent.invoke({"message": request, "context": context})["response"]
            st.session_state.last_response = response
            if response.get("error"):
                st.error(response["error"])
            elif response.get("question"):
                st.info(response["question"])
            elif response.get("action") in ("schedule", "repair"):
                proposed_problem = deepcopy(problem)
                for change in response.get("changes", []):
                    if change["kind"] == "closure":
                        proposed_problem.setdefault("closures", []).append({k: change[k] for k in ("court", "start", "end")})
                    elif change["kind"] == "duration":
                        next(m for m in proposed_problem["matches"] if m["id"] == change["id"])["duration"] = change["duration"]
                propose(proposed_problem, response.get("result") or {})
            else:
                st.info(response.get("answer", "No scheduling change was proposed."))
    with b:
        st.subheader("Approved schedule")
        show_schedule(st.session_state.published)
        pending = st.session_state.pending
        if pending:
            st.subheader("Draft for review")
            show_schedule(pending["matches"])
            if st.button("Approve draft", type="primary"):
                if pending["started"] != st.session_state.started or pending["published"] != st.session_state.published:
                    st.session_state.pending = None
                    st.error("The event changed. Generate the draft again.")
                elif any(
                    (current["start"], current["court"]) != (previous["start"], previous["court"])
                    for match_id in pending["started"]
                    for current in pending["matches"] if current["id"] == match_id
                    for previous in pending["published"] if previous["id"] == match_id
                ) or verify_schedule(pending["problem"], pending["matches"], started_ids=pending["started"]):
                    st.session_state.pending = None
                    st.error("The draft no longer passes verification.")
                else:
                    st.session_state.problem = deepcopy(pending["problem"])
                    st.session_state.published = deepcopy(pending["matches"])
                    st.session_state.pending = None
                    st.success("Schedule approved.")
                    st.rerun()

with tabs[1]:
    st.subheader("Ask about the rules")
    st.caption("Answers cite the available BWF Laws. Check the applicable tournament policy for scheduling rules.")
    question = st.text_input("Your question", placeholder="How many points win a game?")
    if st.button("Find an answer", disabled=not question.strip()):
        with st.spinner("Searching the rulebook…"):
            response = natural_agent.invoke({"message": question, "context": {}})["response"]
        if response.get("error"):
            st.error(response["error"])
        else:
            st.write(response.get("answer") or response.get("question", "No answer available."))
            for citation in response.get("citations", []):
                st.markdown(f"[{citation['title']} · page {citation['page']}]({citation['url']})")

with tabs[2]:
    st.subheader("Evaluation results")
    st.caption("Historical results use four tournament editions and a simulated two-court schedule.")
    results = json.loads(Path(__file__).with_name("historical_results.json").read_text())
    columns = st.columns(3)
    columns[0].metric("Duration MAE", f"{results['duration']['model']['mae']:.1f} min")
    columns[1].metric("P80 coverage", f"{results['duration']['model']['p80_coverage']:.1%}")
    columns[2].metric("Winner log loss", f"{results['winner']['logistic_elo']['log_loss']:.3f}")
    st.caption("These are historical test results. P80 coverage is an observed proportion, not a guarantee.")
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
