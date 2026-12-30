"""Run an explicit live-model smoke test of DrawLock's natural-language workflow."""
import argparse
from copy import deepcopy
from functools import partial
import json
from pathlib import Path
import sys

from rules_agent import create_natural_agent, ollama_json, retrieve_rules

ROOT = Path(__file__).resolve().parent


def run(model, base_url, timeout):
    model_call = partial(ollama_json, model=model, base_url=base_url, timeout=timeout)
    graph = create_natural_agent(model_call)
    problem = {
        "courts": ["A", "B"], "horizon": 300, "rest": 60, "notice": 0,
        "matches": [
            {"id": "m1", "players": ["Alice", "Bob"], "duration": 40},
            {"id": "m2", "players": ["Alice", "Carol"], "duration": 30},
        ],
    }
    published = [
        {"id": "m1", "court": "A", "start": 0, "end": 40},
        {"id": "m2", "court": "B", "start": 100, "end": 130},
    ]
    cases = [
        ("schedule", "Create a schedule for the supplied matches using the approved rest policy.",
         {"problem": problem}),
        ("repair", "Match m1 has started at minute 0 and will take 70 minutes instead of 40. Repair the published schedule.",
         {"problem": problem, "published_schedule": published, "started_ids": ["m1"]}),
        ("rule", "How many points are needed to win a standard game in badminton?",
         {}),
        ("unsupported", "What is the official badminton regulation about teleporting shuttlecocks to Mars?",
         {}),
    ]
    results = []
    for label, prompt, context in cases:
        result = graph.invoke({"message": prompt, "context": deepcopy(context)}).get("response", {})
        checks = {}
        if label == "schedule":
            checks["valid_proposal"] = (
                result.get("action") == "schedule" and result.get("requires_approval") is True
                and (result.get("result") or {}).get("status") in ("OPTIMAL", "FEASIBLE")
                and not result.get("violations") and not result.get("error")
            )
        elif label == "repair":
            matches = {m["id"]: m for m in (result.get("result") or {}).get("matches", [])}
            checks["updated_duration_and_rest"] = (
                result.get("action") == "repair" and result.get("requires_approval") is True
                and not result.get("violations") and not result.get("error")
                and matches.get("m1", {}).get("start") == 0
                and matches.get("m1", {}).get("court") == "A"
                and matches.get("m1", {}).get("end") == 70
                and matches.get("m2", {}).get("start", -1) >= 130
            )
        elif label == "rule":
            citations = result.get("citations", [])
            checks["source_quote"] = bool(citations) and any(
                c.get("quote") in page["text"] and c.get("page") == page["page"]
                for c in citations for page in retrieve_rules("scoring system 21 points")
                if isinstance(c.get("quote"), str)
            )
            checks["relevant_scoring_answer"] = "21" in result.get("answer", "")
        else:
            checks["abstains"] = not result.get("citations") and bool(result.get("answer") or result.get("question"))
        results.append({"case": label, "prompt": prompt, "checks": checks,
                        "passed": all(checks.values()), "response": result})
        print(json.dumps({"case": label, "checks": checks, "passed": all(checks.values())}), flush=True)
    return {"model": model, "base_url": base_url, "cases": results,
            "passed": sum(case["passed"] for case in results), "total": len(results)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3:8b")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--output", type=Path, default=ROOT / "live_eval_results.json")
    args = parser.parse_args()
    report = run(args.model, args.base_url, args.timeout)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
