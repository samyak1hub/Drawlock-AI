import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from feeder import conflict_edges, rank_feeders, select_wave


def match(a, b, p=0.5, duration=30, winner=None):
    return {'side_a': a, 'side_b': b, 'probability_a': p, 'planned_duration': duration, 'winner': winner}


class FeederTests(unittest.TestCase):
    def test_duration_aware_rank_can_prefer_faster_conflict_resolution(self):
        feeders = {'a': match(['P'], ['Q'], p=.8, duration=80),
                   'b': match(['X'], ['Y']), 'c': match(['P'], ['Z'], p=.5, duration=20),
                   'd': match(['V'], ['W'])}
        finals = {'one': ['a', 'b'], 'two': ['c', 'd']}
        self.assertEqual(rank_feeders(feeders, finals)[0]['feeder_id'], 'c')
        self.assertEqual(rank_feeders(feeders, finals, duration_aware=True)[0]['feeder_id'], 'c')
        feeders['a']['planned_duration'] = 5
        self.assertEqual(rank_feeders(feeders, finals, duration_aware=True)[0]['feeder_id'], 'a')

    def test_expected_removal_and_observed_result(self):
        feeders = {'f1': match(['P'], ['Q'], 0.3), 'f2': match(['X'], ['Y']),
                   'f3': match(['P'], ['Z'], 1), 'f4': match(['V'], ['W'])}
        finals = {'singles': ['f1', 'f2'], 'mixed': ['f3', 'f4']}
        self.assertEqual(conflict_edges(feeders, finals), {('singles', 'mixed')})
        ranked = {x['feeder_id']: x for x in rank_feeders(feeders, finals)}
        self.assertAlmostEqual(ranked['f1']['expected_removed'], 0.7)
        feeders['f1']['winner'] = 'b'
        self.assertEqual(conflict_edges(feeders, finals), set())
        self.assertNotIn('f1', [x['feeder_id'] for x in rank_feeders(feeders, finals)])

    def test_consistent_shared_feeder_outcomes(self):
        feeders = {'shared': match(['P'], ['Q']), 'left': match(['L'], ['M']), 'right': match(['N'], ['O'])}
        finals = {'one': ['shared', 'left'], 'two': ['shared', 'right']}
        self.assertEqual(conflict_edges(feeders, finals), {('one', 'two')})
        self.assertTrue(all(x['expected_removed'] == 0 for x in rank_feeders(feeders, finals)))

    def test_ties_duration_and_id(self):
        feeders = {'b': match(['B'], ['C'], duration=20), 'a': match(['D'], ['E'], duration=20),
                   'c': match(['F'], ['G'], duration=40), 'd': match(['H'], ['I'], duration=40)}
        self.assertEqual([x['feeder_id'] for x in rank_feeders(feeders, {'one': ['a', 'b'], 'two': ['c', 'd']})], ['a', 'b', 'c', 'd'])

    def test_wave_checks_rest_occupancy_and_shared_players(self):
        feeders = {'a': match(['p'], ['q'], duration=10), 'b': match(['p'], ['r'], duration=20),
                   'c': match(['s'], ['t'], duration=30), 'd': match(['u'], ['v'], duration=40)}
        finals = {'one': ['a', 'b'], 'two': ['c', 'd']}
        available = {player: 0 for player in 'pqrstuv'}
        available['s'] = 61
        selected = select_wave(feeders, finals, 4, 60, available, occupied_players=['u'])
        self.assertEqual([item['feeder_id'] for item in selected], ['a'])
        available['s'] = 60
        selected = select_wave(feeders, finals, 2, 60, available)
        self.assertEqual([item['feeder_id'] for item in selected], ['a', 'c'])
        feeders['a']['winner'] = 'a'
        selected = select_wave(feeders, finals, 1, 60, available)
        self.assertEqual([item['feeder_id'] for item in selected], ['b'])

    def test_wave_rejects_missing_availability_and_invalid_capacity(self):
        feeders = {'a': match(['p'], ['q']), 'b': match(['r'], ['s'])}
        finals = {'one': ['a', 'b']}
        with self.assertRaises(ValueError):
            select_wave(feeders, finals, 1, 60, {})
        with self.assertRaises(ValueError):
            select_wave(feeders, finals, -1, 60, {})
        self.assertEqual(select_wave(feeders, finals, 0, 60, {}), [])

    def test_invalid_inputs(self):
        feeders = {'a': match(['x'], ['y'], p=1.2), 'b': match(['z'], ['w'])}
        with self.assertRaises(ValueError):
            conflict_edges(feeders, {'one': ['a', 'b']})


if __name__ == '__main__':
    unittest.main()
