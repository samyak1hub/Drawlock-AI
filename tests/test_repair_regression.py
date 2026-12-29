"""Regression tests for repairing published matches after an overrun."""
import unittest
from scheduler import schedule
from verifier import verify_schedule


class RepairRegressionTests(unittest.TestCase):
    def test_actual_overrun_updates_end_and_preserves_start_and_court(self):
        problem = {
            "courts": ["one", "two"], "horizon": 240, "rest": 60, "notice": 60,
            "matches": [
                {"id": "started", "players": ["alice", "bob"], "duration": 70},
                {"id": "following", "players": ["alice", "carol"], "duration": 30},
                {"id": "unrelated", "players": ["dave"], "duration": 20},
            ],
        }
        published = [
            {"id": "started", "court": "one", "start": 10, "end": 50},
            {"id": "following", "court": "one", "start": 110, "end": 140},
            {"id": "unrelated", "court": "two", "start": 120, "end": 140},
        ]
        result = schedule(problem, published_schedule=published, started_ids=["started"])
        self.assertEqual(result["status"], "OPTIMAL")
        actual = {m["id"]: m for m in result["matches"]}
        self.assertEqual(actual["started"], {"id": "started", "court": "one", "start": 10, "end": 80})
        self.assertGreaterEqual(actual["following"]["start"], 140)
        self.assertEqual(actual["unrelated"], published[2])
        self.assertEqual(result["changed_matches"], 2)
        self.assertEqual(verify_schedule(problem, result["matches"], started_ids=["started"]), [])

    def test_overrun_may_make_hard_lock_infeasible(self):
        problem = {
            "courts": ["one"], "horizon": 200, "rest": 0, "notice": 60,
            "matches": [
                {"id": "started", "players": ["a"], "duration": 70},
                {"id": "fixed", "players": ["b"], "duration": 30, "fixed_start": 70},
            ],
        }
        published = [
            {"id": "started", "court": "one", "start": 10, "end": 50},
            {"id": "fixed", "court": "one", "start": 70, "end": 100},
        ]
        result = schedule(problem, published_schedule=published, started_ids=["started"])
        self.assertEqual(result["status"], "INFEASIBLE")
        self.assertEqual(result["matches"], [])


if __name__ == "__main__":
    unittest.main()
