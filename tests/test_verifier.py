import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verifier import verify_schedule


class VerifierTests(unittest.TestCase):
    def setUp(self):
        self.problem = {
            "courts": ["A", "B"], "horizon": 300, "rest": 60,
            "matches": [
                {"id": "mixed", "players": ["P", "Q"], "duration": 40},
                {"id": "singles", "players": ["P", "R"], "duration": 30},
            ],
        }
        self.schedule = [
            {"id": "mixed", "court": "A", "start": 100, "end": 140},
            {"id": "singles", "court": "B", "start": 200, "end": 230},
        ]

    def codes(self):
        return {entry["code"] for entry in verify_schedule(self.problem, self.schedule)}

    def test_exact_rest_is_valid(self):
        self.assertEqual(self.codes(), set())

    def test_shared_player_across_disciplines_requires_rest(self):
        self.schedule[1].update(start=199, end=229)
        self.assertIn("player_rest", self.codes())

    def test_actual_prior_finish_is_checked(self):
        self.problem["prior"] = [{"players": ["P", "Z"], "end": 150}]
        self.assertIn("prior_rest", self.codes())

    def test_court_conflict_and_closure(self):
        self.schedule[1].update(court="A", start=120, end=150)
        self.problem["closures"] = [{"court": "A", "start": 145, "end": 155}]
        self.assertTrue({"court_overlap", "court_closed"} <= self.codes())

    def test_precedence_even_without_shared_players(self):
        self.problem["matches"][1]["players"] = ["R", "S"]
        self.problem["matches"][1]["predecessors"] = ["mixed"]
        self.schedule[1].update(start=120, end=150)
        self.assertIn("precedence", self.codes())

    def test_missing_duplicate_and_unknown_matches_fail(self):
        self.schedule = [self.schedule[0], self.schedule[0],
                         {"id": "fake", "court": "A", "start": 0, "end": 1}]
        self.assertTrue({"missing_match", "duplicate_match", "unknown_match"} <= self.codes())

    def test_limits_duration_and_fixed_commitments(self):
        self.problem["matches"][1].update(latest=180, fixed_start=180, fixed_court="A")
        self.schedule[1]["end"] = 250
        self.assertTrue({"latest", "fixed_start", "fixed_court", "duration"} <= self.codes())

    def test_null_fixed_constraints_are_optional(self):
        self.problem["matches"][0].update(fixed_start=None, fixed_court=None)
        self.assertEqual(self.codes(), set())

    def test_notice_exempts_only_started_matches(self):
        self.problem["notice"] = 150
        self.assertIn("earliest", self.codes())
        self.assertEqual(verify_schedule(self.problem, self.schedule, started_ids=["mixed"]), [])

    def test_closure_touching_boundary_is_allowed(self):
        self.problem["closures"] = [{"court": "A", "start": 140, "end": 160}]
        self.assertEqual(self.codes(), set())


if __name__ == "__main__":
    unittest.main()
