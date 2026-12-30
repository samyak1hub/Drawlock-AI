import fitz

from rules_agent import SOURCE, agent, retrieve_rules


def test_rule_citation_matches_source_page():
    citations = retrieve_rules("scoring system 21 points game")
    assert citations
    assert any("21 points" in c["text"] for c in citations)
    with fitz.open("rulebook.pdf") as book:
        for citation in citations:
            assert citation["url"] == SOURCE
            assert citation["text"] == book[citation["page"] - 1].get_text().strip()


def test_no_evidence_abstains():
    result = agent.invoke({"action": "rule", "query": "xylophone quasar penguins"})
    assert result["citations"] == []
    assert result["error"]


def test_unrelated_generic_badminton_question_has_no_citation():
    assert retrieve_rules("badminton player hotel reservations") == []
    assert retrieve_rules("match court booking payment") == []


def test_repair_preserves_started_match_and_player_rest():
    problem = {"courts": ["A", "B"], "horizon": 300, "rest": 60, "notice": 50,
               "matches": [{"id": "m1", "players": ["p"], "duration": 70},
                           {"id": "m2", "players": ["p"], "duration": 30}]}
    published = [{"id": "m1", "court": "A", "start": 0, "end": 40},
                 {"id": "m2", "court": "B", "start": 100, "end": 130}]
    result = agent.invoke({"action": "repair", "problem": problem,
                           "published_schedule": published, "started_ids": ["m1"]})
    assert result["result"]["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["violations"] == []
    matches = {m["id"]: m for m in result["result"]["matches"]}
    assert matches["m1"]["start"] == 0
    assert matches["m2"]["start"] >= 130
