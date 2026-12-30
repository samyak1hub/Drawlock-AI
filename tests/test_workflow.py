import unittest
from workflow import simulate_event


def problem():
    return {
        'courts': ['one', 'two'], 'rest': 10, 'horizon': 200,
        'feeders': {
            'a': {'side_a': ['alice'], 'side_b': ['amy'], 'probability_a': .8, 'planned_duration': 20},
            'b': {'side_a': ['bob'], 'side_b': ['ben'], 'probability_a': .5, 'planned_duration': 20},
            'c': {'side_a': ['alice'], 'side_b': ['carl'], 'probability_a': .7, 'planned_duration': 20},
            'd': {'side_a': ['dana'], 'side_b': ['dave'], 'probability_a': .5, 'planned_duration': 20},
        },
        'finals': {
            'first': {'feeders': ['a', 'b'], 'duration': 20},
            'second': {'feeders': ['c', 'd'], 'duration': 20},
        },
    }


def scenario():
    return {key: {'winner': 'a', 'duration': 20} for key in ('a', 'b', 'c', 'd')}


class WorkflowTests(unittest.TestCase):
    def test_schedule_preserves_shared_players_and_reveals_on_finish(self):
        result = simulate_event(problem(), scenario())
        self.assertEqual(result['status'], 'completed')
        self.assertIsNotNone(result['publication'])
        events = result['events']
        starts = {e['feeder']: e['time'] for e in events if e['type'] == 'start'}
        finishes = {e['feeder']: e['time'] for e in events if e['type'] == 'finish'}
        self.assertTrue(starts['a'] >= finishes['c'] + 10 or starts['c'] >= finishes['a'] + 10)
        self.assertEqual(result['final_draft']['status'], 'OPTIMAL')
        self.assertTrue(all(e['time'] >= starts[e['feeder']] + 20 for e in events if e['type'] == 'finish'))

    def test_publication_does_not_peek_at_winner_or_actual_duration(self):
        first = scenario()
        second = scenario()
        second['d'] = {'winner': 'b', 'duration': 30}
        a = simulate_event(problem(), first, 'bracket')
        b = simulate_event(problem(), second, 'bracket')
        # Before d finishes, both decisions see the same history.
        self.assertEqual(a['publication'], b['publication'])

    def test_deadline_reports_final_infeasible(self):
        p = problem()
        p['horizon'] = 70
        for final in p['finals'].values():
            final['duration'] = 40
        result = simulate_event(p, scenario())
        self.assertIn(result['status'], ('final_schedule_infeasible', 'incomplete'))
        self.assertIsNone(result['publication'])

    def test_court_closure_overrun_stops(self):
        p = problem()
        p['closures'] = [{'court': 'one', 'start': 21, 'end': 50}]
        sc = scenario()
        sc['a']['duration'] = 25
        result = simulate_event(p, sc, 'bracket')
        self.assertEqual(result['status'], 'court_closure_overrun')


if __name__ == '__main__':
    unittest.main()


def test_frozen_publication_is_rechecked_after_overrun():
    fixture = problem()
    fixture['courts'] = ['one', 'two', 'three', 'four']
    # Remove cross-event overlap so all four feeders start immediately.
    fixture['feeders']['c']['side_a'] = ['carla']
    original = scenario()
    on_time = simulate_event(fixture, original, 'bracket')
    assert on_time['publication_violations'] == []
    delayed = scenario()
    delayed['a']['duration'] = 35
    result = simulate_event(fixture, delayed, 'bracket')
    assert result['publication'] == on_time['publication']
    assert result['publication_violations']
    assert any(v['code'] in ('court_closed', 'prior_rest', 'earliest')
               for v in result['publication_violations'])


def test_rejects_inconsistent_final_bracket():
    fixture = problem()
    fixture['feeders']['b']['side_a'] = ['alice']
    with unittest.TestCase().assertRaises(ValueError):
        simulate_event(fixture, scenario())
