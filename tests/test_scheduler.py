import unittest
from unittest.mock import patch
from scheduler import schedule
from verifier import verify_schedule


class SchedulerTests(unittest.TestCase):
    def test_cross_discipline_prior_and_closure(self):
        problem = {
            'courts': ['one', 'two'], 'rest': 60, 'horizon': 250, 'notice': 0,
            'closures': [{'court': 'two', 'start': 0, 'end': 90},
                         {'court': 'two', 'start': 80, 'end': 110}],
            'prior': [{'players': ['alice', 'bob'], 'end': 20}],
            'matches': [
                {'id': 'singles', 'players': ['alice', 'carol'], 'duration': 40,
                 'fixed_start': 80, 'fixed_court': 'one'},
                {'id': 'mixed', 'players': ['alice', 'dave'], 'duration': 30,
                 'predecessors': ['singles']},
                {'id': 'other', 'players': ['emma', 'fred'], 'duration': 30},
            ],
        }
        result = schedule(problem)
        self.assertEqual(result['status'], 'OPTIMAL')
        self.assertEqual(verify_schedule(problem, result['matches']), [])
        by_id = {item['id']: item for item in result['matches']}
        self.assertGreaterEqual(by_id['mixed']['start'], 180)

    def test_infeasible_rest(self):
        problem = {'courts': ['one', 'two'], 'horizon': 100, 'rest': 60,
                   'matches': [
                       {'id': 'a', 'players': ['x'], 'duration': 30, 'fixed_start': 0},
                       {'id': 'b', 'players': ['x'], 'duration': 30, 'fixed_start': 40},
                   ]}
        result = schedule(problem)
        self.assertEqual(result['status'], 'INFEASIBLE')
        self.assertEqual(result['matches'], [])

    def test_bad_inputs_rejected(self):
        problem = {'courts': ['one'], 'horizon': 100, 'rest': 30,
                   'matches': [{'id': 'a', 'players': ['x', 'x'], 'duration': 10}]}
        with self.assertRaises(ValueError):
            schedule(problem)

    def test_independent_verifier_blocks_solver_output(self):
        problem = {'courts': ['one'], 'horizon': 100, 'rest': 30,
                   'matches': [{'id': 'a', 'players': ['x'], 'duration': 10}]}
        with patch('scheduler.verify_schedule', return_value=[{'code': 'bad'}]):
            with self.assertRaisesRegex(RuntimeError, 'verification failed'):
                schedule(problem)

    def test_empty(self):
        self.assertEqual(schedule({'courts': ['one'], 'horizon': 100,
                                   'rest': 30, 'matches': []})['makespan'], 0)


if __name__ == '__main__':
    unittest.main()
