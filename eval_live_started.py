"""Live repair checks with two simultaneous starts and shared players."""
from copy import deepcopy
import json
from pathlib import Path

from rules_agent import create_natural_agent
from verifier import verify_schedule

PROBLEM = dict(courts=["1", "2"], horizon=300, rest=45, notice=15, matches=[
    dict(id="Q1", players=["Ada", "Bo"], duration=40),
    dict(id="Q2", players=["Chen", "Dev"], duration=35),
    dict(id="Q3", players=["Ada", "Eve"], duration=30),
    dict(id="Q4", players=["Dev", "Flo"], duration=40),
])
PUBLISHED = [
    dict(id="Q1", court="1", start=0, end=40),
    dict(id="Q2", court="2", start=0, end=35),
    dict(id="Q3", court="1", start=85, end=115),
    dict(id="Q4", court="2", start=80, end=120),
]
STARTED = ["Q1", "Q2"]
CASES = [
    ("Repair the timetable. Q1 now takes 67 minutes in total.",
     dict(kind="duration", id="Q1", duration=67), True),
    ("Court 2 is closed from minute 70 until minute 125. Repair the schedule.",
     dict(kind="closure", court="2", start=70, end=125), True),
    ("Repair the schedule. Court 1 is closed from minute 20 to minute 60.",
     dict(kind="closure", court="1", start=20, end=60), False),
]


def check(response, edit, feasible):
    result = response.get("result") or {}
    checks = {"exact_repair": response.get("action") == "repair" and response.get("changes") == [edit]}
    if not feasible:
        checks["blocked"] = (result.get("status") == "INFEASIBLE" and
                             not result.get("matches") and not response.get("requires_approval"))
        return checks
    problem = deepcopy(PROBLEM)
    if edit["kind"] == "duration":
        next(m for m in problem["matches"] if m["id"] == edit["id"])["duration"] = edit["duration"]
    else:
        problem["closures"] = [{k: v for k, v in edit.items() if k != "kind"}]
    slots = result.get("matches") or []
    checks["locked"] = all(any(all(slot[k] == old[k] for k in ("id", "court", "start"))
                               for slot in slots) for old in PUBLISHED if old["id"] in STARTED)
    checks["verified"] = not verify_schedule(problem, slots, started_ids=STARTED)
    checks["approval"] = (response.get("requires_approval") is True and
                          result.get("status") in ("OPTIMAL", "FEASIBLE"))
    return checks


def run():
    agent = create_natural_agent()
    context = dict(problem=PROBLEM, published_schedule=PUBLISHED, started_ids=STARTED)
    rows = []
    for message, edit, feasible in CASES:
        row = dict(message=message, expected=edit, feasible=feasible)
        try:
            row["response"] = agent.invoke(dict(message=message, context=deepcopy(context)))["response"]
            row["checks"] = check(row["response"], edit, feasible)
            row["passed"] = all(row["checks"].values())
        except Exception as exc:
            row.update(error=str(exc), passed=False)
        rows.append(row)
        print(row.get("checks", row.get("error")), flush=True)
        report = dict(context=context, cases=rows, passed=sum(r["passed"] for r in rows), total=len(rows))
        Path("started_rerun.json").write_text(json.dumps(report, indent=2) + "\n")
    return all(row["passed"] for row in rows)


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
