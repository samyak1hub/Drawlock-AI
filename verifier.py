"""Independently check a proposed schedule against the supplied problem.

All times and durations are integer minutes. Court intervals are half-open.
The input problem uses the schema documented in scheduler.py.
"""
from itertools import combinations


def verify_schedule(problem, scheduled_matches, *, started_ids=(), published_schedule=None):
    """Return a list of violations; an empty list means all checks passed."""
    violations = []

    def add(code, message, *match_ids):
        violations.append({"code": code, "message": message, "match_ids": list(match_ids)})

    definitions = problem["matches"]
    by_id = {match["id"]: match for match in definitions}
    if len(by_id) != len(definitions):
        add("duplicate_problem_id", "Problem contains duplicate match IDs.")
        return violations

    scheduled = {}
    for entry in scheduled_matches:
        match_id = entry.get("id")
        if match_id not in by_id:
            add("unknown_match", "Scheduled match is absent from the problem.", match_id)
            continue
        if match_id in scheduled:
            add("duplicate_match", "Match is scheduled more than once.", match_id)
            continue
        scheduled[match_id] = entry

    for match_id in by_id.keys() - scheduled.keys():
        add("missing_match", "Match has no scheduled entry.", match_id)

    if published_schedule is not None and started_ids:
        originals = {}
        for slot in published_schedule:
            originals.setdefault(slot["id"], []).append(slot)
        for match_id in started_ids:
            previous = originals.get(match_id, [])
            current = scheduled.get(match_id)
            if len(previous) != 1 or current is None:
                add("started_reference", "Started match needs one original and one proposed slot.", match_id)
            elif any(current.get(key) != previous[0].get(key) for key in ("start", "court")):
                add("started_moved", "Started match changed start time or court.", match_id)

    valid = {}
    for match_id, entry in scheduled.items():
        definition = by_id[match_id]
        start, end, court = entry.get("start"), entry.get("end"), entry.get("court")
        if (not isinstance(start, int) or isinstance(start, bool) or
                not isinstance(end, int) or isinstance(end, bool)):
            add("invalid_time", "Start and end must be integer minutes.", match_id)
            continue
        valid[match_id] = entry
        if court not in problem["courts"]:
            add("unknown_court", "Match is assigned to an unknown court.", match_id)
        if end - start != definition["duration"] or end <= start:
            add("duration", "Scheduled duration does not match the problem.", match_id)
        if start < max(0, definition.get("earliest", 0),
                       0 if match_id in started_ids else problem.get("notice", 0)):
            add("earliest", "Match starts before its allowed time.", match_id)
        if "latest" in definition and start > definition["latest"]:
            add("latest", "Match starts after its latest allowed start.", match_id)
        if end > problem["horizon"]:
            add("horizon", "Match ends after the scheduling horizon.", match_id)
        if definition.get("fixed_start") is not None and start != definition["fixed_start"]:
            add("fixed_start", "Match does not start at its fixed time.", match_id)
        if definition.get("fixed_court") is not None and court != definition["fixed_court"]:
            add("fixed_court", "Match is not assigned to its fixed court.", match_id)
        for closure in problem.get("closures", []):
            if court == closure["court"] and start < closure["end"] and closure["start"] < end:
                add("court_closed", "Match overlaps a court closure.", match_id)
        for prior in problem.get("prior", []):
            if set(definition["players"]) & set(prior["players"]):
                if start < prior["end"] + problem["rest"]:
                    add("prior_rest", "Player has insufficient rest after a prior match.", match_id)

    for match_id, entry in valid.items():
        for predecessor in by_id[match_id].get("predecessors", []):
            if predecessor not in by_id:
                add("unknown_predecessor", "A predecessor is absent from the problem.", match_id, predecessor)
            elif predecessor in valid and entry["start"] < valid[predecessor]["end"]:
                add("precedence", "Match starts before its predecessor finishes.", match_id, predecessor)

    for (a_id, a), (b_id, b) in combinations(valid.items(), 2):
        if a["court"] == b["court"] and a["start"] < b["end"] and b["start"] < a["end"]:
            add("court_overlap", "Two matches overlap on the same court.", a_id, b_id)
        if set(by_id[a_id]["players"]) & set(by_id[b_id]["players"]):
            if not (a["end"] + problem["rest"] <= b["start"] or
                    b["end"] + problem["rest"] <= a["start"]):
                add("player_rest", "A shared player has insufficient rest.", a_id, b_id)
    return violations
