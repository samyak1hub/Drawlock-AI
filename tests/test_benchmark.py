import sys
import unittest
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark import make_fixture, summarize, compare, run_benchmark


class BenchmarkTests(unittest.TestCase):
    def test_fixture_reproducible_and_has_distinct_final_slots(self):
        fixture = make_fixture(42)
        self.assertEqual(fixture, make_fixture(42))
        for sources in fixture['finals'].values():
            players = [player for source in sources for side in ('side_a', 'side_b') for player in fixture['feeders'][source][side]]
            self.assertEqual(len(players), len(set(players)))

    def test_each_policy_receives_identical_hidden_scenario(self):
        calls = []

        def fake_simulation(fixture, scenario, policy):
            calls.append((deepcopy(fixture), deepcopy(scenario), policy))
            return {'status': 'completed', 'publication': None, 'final_draft': None}

        with patch('workflow.simulate_event', side_effect=fake_simulation):
            rows = run_benchmark([42])
        self.assertEqual(len(rows), 5)
        self.assertEqual({call[2] for call in calls}, {'bracket', 'degree', 'uniform', 'weighted', 'risk_per_minute'})
        self.assertTrue(all(call[:2] == calls[0][:2] for call in calls))
        self.assertTrue(all('actual_winner' not in feeder and 'actual_duration' not in feeder
                            for feeder in calls[0][0]['feeders'].values()))

    def test_nonpublication_retained_in_summary(self):
        rows = [{'seed': 1, 'policy': 'a', 'publication_time': None, 'status': 'timeout'},
                {'seed': 1, 'policy': 'b', 'publication_time': 10, 'status': 'ok'},
                {'seed': 2, 'policy': 'a', 'publication_time': 5, 'status': 'ok'},
                {'seed': 2, 'policy': 'b', 'publication_time': 8, 'status': 'ok'}]
        self.assertEqual(summarize(rows)['a']['not_published'], 1)
        self.assertEqual(compare(rows, 'a', 'b')['jointly_published'], 1)
        self.assertEqual(compare(rows, 'a', 'b')['left_earlier'], 1)


if __name__ == '__main__':
    unittest.main()
