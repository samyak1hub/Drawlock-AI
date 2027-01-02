from rules_agent import natural_request


def responses(*values):
    iterator = iter(values)
    return lambda prompt: next(iterator)


def test_rule_answer_has_verified_quote():
    from rules_agent import retrieve_rules
    page = retrieve_rules("scoring system 21 points")[0]
    quote = page["text"][200:300]
    out = natural_request("How does scoring work?", model_call=responses(
        {"action": "rule", "query": "scoring system 21 points"},
        {"page": page["page"], "quote": quote}))
    assert out["answer"] == quote.strip()
    assert out["citations"][0]["page"] == page["page"]


def test_focused_evidence_keeps_scoring_rule_and_citation_check():
    from rules_agent import focused_evidence, retrieve_rules
    query = "How many points are needed to win a standard game in badminton?"
    citations = retrieve_rules(query)
    excerpts = focused_evidence(query, citations)
    assert sum(len(item["text"]) for item in excerpts) < 1600
    assert any("21 points" in item["text"] for item in excerpts)
    assert all(item["text"] in next(c["text"] for c in citations if c["page"] == item["page"])
               for item in excerpts)


def test_hallucinated_citation_is_refused():
    out = natural_request("How does scoring work?", model_call=responses(
        {"action": "rule", "query": "scoring system 21 points"},
        {"page": 999, "quote": "fabricated rule"}))
    assert out["citations"] == []


def test_natural_language_repair_goes_through_verifier():
    problem = {"courts": ["A", "B"], "horizon": 300, "rest": 60, "notice": 50,
               "matches": [{"id": "m1", "players": ["p"], "duration": 40},
                           {"id": "m2", "players": ["p"], "duration": 30}]}
    published = [{"id": "m1", "court": "A", "start": 0, "end": 40},
                 {"id": "m2", "court": "B", "start": 100, "end": 130}]
    result = natural_request("Match m1 now takes 70 minutes", context={
        "problem": problem, "published_schedule": published, "started_ids": ["m1"]},
        model_call=responses({"action": "repair", "changes": [
            {"kind": "duration", "id": "m1", "duration": 70}]}))
    assert result["requires_approval"] and not result["violations"]
    matches = {entry["id"]: entry for entry in result["result"]["matches"]}
    assert matches["m2"]["start"] >= 130
    assert problem["matches"][0]["duration"] == 40


def test_unsupported_policy_change_is_rejected():
    result = natural_request("Reduce rest", context={"problem": {}}, model_call=responses(
        {"action": "schedule", "changes": [{"kind": "rest", "value": 0}]}))
    assert "Unsupported" in result["error"]


def test_natural_langgraph_entrypoint():
    from rules_agent import create_natural_agent
    graph = create_natural_agent(responses({"action": "clarify", "question": "Which court?"}))
    assert graph.invoke({"message": "close a court"})["response"]["question"] == "Which court?"


def test_pdf_wrapped_quote_matches_only_whitespace():
    from rules_agent import retrieve_rules
    query = "How many points are needed to win a standard game in badminton?"
    page = next(p for p in retrieve_rules(query) if "scores 21 points" in p["text"])
    quote = "A game shall be won by the side which first scores 21 points, except as provided"
    result = natural_request(query, model_call=responses(
        {"action": "rule", "query": query},
        {"page": page["page"], "quote": quote}))
    assert result["citations"][0]["quote"] in page["text"]


def test_quote_with_changed_number_is_refused():
    from rules_agent import retrieve_rules
    query = "How many points are needed to win a standard game in badminton?"
    page = next(p for p in retrieve_rules(query) if "scores 21 points" in p["text"])
    result = natural_request(query, model_call=responses(
        {"action": "rule", "query": query},
        {"page": page["page"], "quote": "A game shall be won by the side which first scores 25 points"}))
    assert result["citations"] == []


def test_numeric_question_refuses_unrelated_source_quote():
    from rules_agent import retrieve_rules
    query = "How high can the shuttle be when struck during a standard service?"
    page = next(p for p in retrieve_rules(query) if p["page"] == 6)
    quote = "the server and the receiver shall stand within diagonally opposite service courts"
    result = natural_request(query, model_call=responses(
        {"action": "rule", "query": query}, {"page": page["page"], "quote": quote}))
    assert result["citations"] == []


def test_model_cannot_invent_court_closure():
    context = {"problem": {"courts": ["A"], "rest": 60, "horizon": 200,
                           "matches": [{"id": "m1", "players": ["p"], "duration": 30}]},
               "published_schedule": [{"id": "m1", "court": "A", "start": 0, "end": 30}]}
    result = natural_request("A court is closed. Repair the schedule.", context=context,
        model_call=responses({"action": "repair", "changes": [
            {"kind": "closure", "court": "A", "start": 90, "end": 120}]}))
    assert result["action"] == "clarify"
    assert not result.get("requires_approval")
    assert context["problem"].get("closures") is None


def test_partial_repairs_ask_only_for_missing_details():
    from eval_live_extra import PROBLEM, PUBLISHED
    from eval_live_repairs import CASES

    context = {"problem": PROBLEM, "published_schedule": PUBLISHED}
    duration = {"kind": "duration", "id": "m2", "duration": 52}
    closure = {"kind": "closure", "court": "B", "start": 84, "end": 110}
    for message, change, question in [
        (CASES[2][0], duration, "What is the new total duration of m2 in minutes?"),
        (CASES[3][0], closure, "At what minute does court B reopen?"),
        (CASES[5][0], duration, "Which match ID should receive that duration?"),
        ("Court B is closed until minute 110.", closure, "At what minute does court B close?"),
    ]:
        for decision in ({"action": "clarify", "question": "More details?"},
                         {"action": "repair", "changes": [change]}):
            result = natural_request(message, context=context, model_call=responses(decision))
            assert result == {"action": "clarify", "question": question}
    ambiguous = natural_request("m1 and m2 will take longer", context=context,
                                model_call=responses({"action": "clarify", "question": "Both durations?"}))
    assert ambiguous["question"] == "Both durations?"


def test_numeric_identifiers_do_not_supply_missing_minutes():
    context = {"problem": {"courts": ["2"], "rest": 60, "horizon": 200,
                           "matches": [{"id": "17", "players": ["p"], "duration": 30}]},
               "published_schedule": [{"id": "17", "court": "2", "start": 0, "end": 30}]}
    closure = dict(kind="closure", court="2", start=2, end=50)
    duration = dict(kind="duration", id="17", duration=17)

    def repair(message, change):
        return natural_request(message, context=context, model_call=responses(
            {"action": "repair", "changes": [change]}))

    for message, change in [
        ("Court 2 closed until minute 50", closure),
        ("Match 17 will take longer", duration),
        ("A match now takes 17 minutes", duration),
        ("Match 17 takes 17.5 minutes", duration),
        ("Match 17 takes 45 minutes on court 2", dict(duration, duration=2)),
    ]:
        result = repair(message, change)
        assert result.get("action") == "clarify", message
        assert not result.get("result")
    assert repair("Court 2 closed from minute 2 until minute 50", closure)["requires_approval"]
    assert repair("Court 2 closed 2-50", closure)["requires_approval"]
    assert repair("Match 17 takes 17 minutes", duration)["requires_approval"]


def test_combined_repairs_preserve_each_target_and_its_minutes():
    from eval_live_extra import PROBLEM, PUBLISHED

    def repair(message, changes):
        return natural_request(message, context={"problem": PROBLEM, "published_schedule": PUBLISHED},
                               model_call=responses({"action": "repair", "changes": changes}))

    first = dict(kind="duration", id="m1", duration=55)
    second = dict(kind="duration", id="m2", duration=35)
    closure = dict(kind="closure", court="B", start=90, end=140)
    message = "m1 takes 55 minutes and m2 takes 35 minutes"
    mixed = "Court B closed from 90 to 140; m1 takes 55 minutes"
    for request, changes in [
        (message, [dict(first, duration=35), dict(second, duration=55)]),
        (message, [first]), (message, []), (message, [first, first]),
        (mixed, [dict(closure, start=55), dict(first, duration=90)]),
        ("m1 and m2 take 55 and 35 minutes", [first, second]),
    ]:
        result = repair(request, changes)
        assert result["action"] == "clarify"
        assert not result.get("result")
    assert repair(message, [second, first])["requires_approval"]
    assert repair(mixed, [first, closure])["requires_approval"]


def test_combined_followup_targets_only_the_incomplete_clause():
    from eval_live_extra import PROBLEM, PUBLISHED

    context = {"problem": PROBLEM, "published_schedule": PUBLISHED}
    for message, expected in [
        ("m1 takes 48 minutes and m2 will also take longer.",
         "What is the new total duration of m2 in minutes?"),
        ("Court B is closed from minute 84; m1 takes 50 minutes.",
         "At what minute does court B reopen?"),
    ]:
        for decision in ({"action": "clarify", "question": "All details?"},
                         {"action": "repair", "changes": []}):
            result = natural_request(message, context=context, model_call=responses(decision))
            assert result == {"action": "clarify", "question": expected}
    for message in ("m1 takes longer and m2 takes longer", "m1 takes 48 minutes and m1 takes longer"):
        fallback = {"action": "clarify", "question": "Please clarify both edits."}
        assert natural_request(message, context=context, model_call=responses(fallback)) == fallback


def test_agent_verifier_locks_started_slots_but_allows_duration_updates():
    from copy import deepcopy
    from eval_live_started import PROBLEM, PUBLISHED, STARTED
    from rules_agent import verify

    proposed = deepcopy(PUBLISHED)
    problem = deepcopy(PROBLEM)
    problem["matches"][0]["duration"] = 37
    proposed[0]["end"] = 37
    state = dict(problem=problem, published_schedule=PUBLISHED, started_ids=STARTED,
                 result=dict(status="FEASIBLE", matches=proposed))
    assert not verify(state)["violations"]
    proposed[0].update(start=1, end=38)
    assert [v["code"] for v in verify(state)["violations"]] == ["started_moved"]
    proposed[0].update(start=0, end=37, court="2")
    proposed[1]["court"] = "1"
    assert [v["code"] for v in verify(state)["violations"]] == ["started_moved"] * 2
    state["published_schedule"] = []
    assert [v["code"] for v in verify(state)["violations"]] == ["started_reference"] * 2
