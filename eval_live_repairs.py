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


def check(response, expected):
    if expected is None:
        return {"clarification": response.get("action") == "clarify" and
                bool((response.get("question") or "").strip()),
                "no_proposal": not any(response.get(k) for k in
                                       ("changes", "result", "requires_approval"))}
    problem = deepcopy(PROBLEM)
    if expected["kind"] == "closure":
        problem["closures"] = [{k: v for k, v in expected.items() if k != "kind"}]
    else:
        match = next(m for m in problem["matches"] if m["id"] == expected["id"])
        match["duration"] = expected["duration"]
    result = response.get("result") or {}
    return {"exact_edit": response.get("changes") == [expected],
            "approval": response.get("action") == "repair" and response.get("requires_approval") is True,
            "verified": result.get("status") in ("OPTIMAL", "FEASIBLE") and
            not verify_schedule(problem, result["matches"])}


def run(path, *, clarifications_only=False):
    agent = create_natural_agent(partial(ollama_json, timeout=300))
    rows = []
    for message, expected in CASES:
        if clarifications_only and expected is not None:
            continue
        context = deepcopy({"problem": PROBLEM, "published_schedule": PUBLISHED})
        row = {"message": message, "expected": expected}
        try:
            row["response"] = agent.invoke({"message": message, "context": context})["response"]
            row["checks"] = check(row["response"], expected)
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
    args = parser.parse_args()
    passed = run(Path("repair_rerun.json"), clarifications_only=args.clarifications_only)
    raise SystemExit(0 if passed else 1)
