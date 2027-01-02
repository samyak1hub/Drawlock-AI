"""First-pass repair evaluation on fresh prompts with fixed expected edits."""
import argparse
import json
from copy import deepcopy
from functools import partial
from pathlib import Path

from eval_live_extra import PROBLEM, PUBLISHED
from rules_agent import create_natural_agent, ollama_json
from verifier import verify_schedule

CASES = [
    ("Please redo the timetable with m1 taking 57 minutes in total.",
     {"kind": "duration", "id": "m1", "duration": 57}),
    ("Replan after a maintenance shutdown on court A from minute 0 until minute 48.",
     {"kind": "closure", "court": "A", "start": 0, "end": 48}),
    ("m2 will take longer. Can you fix the schedule?", None),
    ("Repair the draw. Court B is unavailable starting at minute 84.", None),
    ("Use a new duration of 46 minutes for m2 and repair the published times.",
     {"kind": "duration", "id": "m2", "duration": 46}),
    ("A match now takes 52 minutes. Repair the schedule please.", None),
]


COMBINED = [
    ("Repair the published schedule. m1 takes 53 minutes and m2 takes 38 minutes.",
     [dict(kind="duration", id="m1", duration=53), dict(kind="duration", id="m2", duration=38)]),
    ("Repair the timetable. Court B is closed from minute 95 to minute 153. "
     "Set m1 to a total duration of 59 minutes.",
     [dict(kind="closure", court="B", start=95, end=153), dict(kind="duration", id="m1", duration=59)]),
    ("Repair the schedule. Court A is closed from 0 to 42 and court B is closed from 85 to 145.",
     [dict(kind="closure", court="A", start=0, end=42), dict(kind="closure", court="B", start=85, end=145)]),
    ("Repair the timetable. m1 takes 48 minutes and m2 will also take longer.", None),
]


def canonical_edits(edits):
    return sorted(json.dumps(edit, sort_keys=True) for edit in edits)


def check(response, expected):
    if expected is None:
        return {"clarification": response.get("action") == "clarify" and
                bool((response.get("question") or "").strip()),
                "no_proposal": not any(response.get(k) for k in
                                       ("changes", "result", "requires_approval"))}
    problem = deepcopy(PROBLEM)
    edits = expected if isinstance(expected, list) else [expected]
    for edit in edits:
        if edit["kind"] == "closure":
            problem.setdefault("closures", []).append({k: v for k, v in edit.items() if k != "kind"})
        else:
            match = next(m for m in problem["matches"] if m["id"] == edit["id"])
            match["duration"] = edit["duration"]
    result = response.get("result") or {}
    return {"exact_edit": canonical_edits(response.get("changes") or []) == canonical_edits(edits),
            "approval": response.get("action") == "repair" and response.get("requires_approval") is True,
            "verified": result.get("status") in ("OPTIMAL", "FEASIBLE") and
            not verify_schedule(problem, result["matches"])}


def run(path, *, clarifications_only=False, combined=False):
    agent = create_natural_agent(partial(ollama_json, timeout=300))
    rows = []
    for message, expected in (COMBINED if combined else CASES):
        if clarifications_only and expected is not None:
            continue
        context = deepcopy({"problem": PROBLEM, "published_schedule": PUBLISHED})
        row = {"message": message, "expected": expected}
        try:
            row["response"] = agent.invoke({"message": message, "context": context})["response"]
            row["checks"] = check(row["response"], expected)
            if combined and expected is None:
                row["checks"]["focused_question"] = (
                    row["response"].get("question") == "What is the new total duration of m2 in minutes?")
            row["passed"] = all(row["checks"].values())
        except Exception as exc:
            row.update(error=str(exc), passed=False)
        rows.append(row)
        print(len(rows), row["passed"], flush=True)
        path.write_text(json.dumps({"passed": sum(r["passed"] for r in rows),
                                    "total": len(rows), "cases": rows}, indent=2) + "\n")
    return all(r["passed"] for r in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--clarifications-only", action="store_true")
    parser.add_argument("--combined", action="store_true")
    args = parser.parse_args()
    passed = run(Path("combined_rerun.json" if args.combined else "repair_rerun.json"),
                 clarifications_only=args.clarifications_only, combined=args.combined)
    raise SystemExit(0 if passed else 1)
