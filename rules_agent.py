"""Source-grounded rule lookup and verified schedule orchestration."""
from pathlib import Path
from typing import Any, TypedDict

import fitz
from langgraph.graph import END, START, StateGraph
from sklearn.feature_extraction.text import TfidfVectorizer

from scheduler import schedule
from verifier import verify_schedule

BOOK = Path(__file__).parent / "rulebook.pdf"
SOURCE = "https://extranet.bwf.sport/docs/document-system/81/1466/1470/Section%204.1%20-%20Laws%20of%20Badminton%20-%2026%20April%202025%20V5.0%20(2)%20.pdf"


def retrieve_rules(query, path=BOOK, limit=3):
    """Return cited page extracts. No matching terms results in abstention."""
    document = fitz.open(path)
    pages = [page.get_text().strip() for page in document]
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    matrix = vectorizer.fit_transform(pages)
    scores = (matrix @ vectorizer.transform([query]).T).toarray().ravel()
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])[:limit]
    return [{"title": "BWF Laws of Badminton, 26 April 2025 V5.0",
             "page": i + 1, "url": SOURCE, "text": pages[i], "score": float(scores[i])}
            for i in ranked if scores[i] > 0.08]


class State(TypedDict, total=False):
    action: str
    query: str
    problem: dict[str, Any]
    published_schedule: list[dict[str, Any]]
    started_ids: list[str]
    citations: list[dict[str, Any]]
    result: dict[str, Any]
    violations: list[dict[str, Any]]
    error: str


def retrieve(state):
    citations = retrieve_rules(state.get("query", ""))
    return {"citations": citations, "error": "" if citations else "No supporting passage found."}


def plan(state):
    if state["action"] == "repair" and not state.get("published_schedule"):
        return {"error": "A published schedule is required for repair."}
    try:
        result = schedule(state["problem"], published_schedule=state.get("published_schedule"),
                          started_ids=state.get("started_ids", []))
        return {"result": result, "error": ""}
    except (ValueError, KeyError, RuntimeError) as exc:
        return {"error": str(exc)}


def verify(state):
    result = state.get("result", {})
    if result.get("status") not in ("OPTIMAL", "FEASIBLE"):
        return {"violations": []}
    violations = verify_schedule(state["problem"], result["matches"],
                                 started_ids=state.get("started_ids", []))
    return {"violations": violations, "error": "Verification failed." if violations else ""}


def route(state):
    if state.get("action") == "rule":
        return "retrieve"
    if state.get("action") in ("schedule", "repair") and "problem" in state:
        return "plan"
    return "invalid"


def invalid(state):
    return {"error": "Provide action rule, schedule or repair with required inputs."}


graph = StateGraph(State)
graph.add_node("retrieve", retrieve)
graph.add_node("plan", plan)
graph.add_node("verify", verify)
graph.add_node("invalid", invalid)
graph.add_conditional_edges(START, route)
graph.add_edge("retrieve", END)
graph.add_edge("plan", "verify")
graph.add_edge("verify", END)
graph.add_edge("invalid", END)
agent = graph.compile()
