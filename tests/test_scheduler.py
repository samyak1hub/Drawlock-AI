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

    def test_repair_minimizes_changes_before_makespan(self):
        problem = {'courts': ['one', 'two'], 'horizon': 200, 'rest': 0,
                   'notice': 50, 'closures': [{'court': 'one', 'start': 90, 'end': 130}],
                   'matches': [
                       {'id': 'started', 'players': ['a'], 'duration': 40},
                       {'id': 'affected', 'players': ['b'], 'duration': 30},
                       {'id': 'stable', 'players': ['c'], 'duration': 20},
                   ]}
        published = [{'id': 'started', 'court': 'one', 'start': 10, 'end': 50},
                     {'id': 'affected', 'court': 'one', 'start': 100, 'end': 130},
                     {'id': 'stable', 'court': 'two', 'start': 150, 'end': 170}]
        result = schedule(problem, published_schedule=published, started_ids=['started'])
        self.assertEqual(result['status'], 'OPTIMAL')
        self.assertEqual(result['changed_matches'], 1)
        items = {item['id']: item for item in result['matches']}
        self.assertEqual(items['started'], published[0])
        self.assertEqual(items['stable'], published[2])

    def test_changed_duration_counts_as_published_change(self):
        problem = {'courts': ['one'], 'horizon': 100, 'rest': 0,
                   'matches': [{'id': 'a', 'players': ['a'], 'duration': 15}]}
        result = schedule(problem, published_schedule=[
            {'id': 'a', 'court': 'one', 'start': 0, 'end': 10}])
        self.assertEqual(result['changed_matches'], 1)

    def test_started_requires_published(self):
        problem = {'courts': ['one'], 'horizon': 100, 'rest': 0,
                   'matches': [{'id': 'a', 'players': ['a'], 'duration': 10}]}
        with self.assertRaises(ValueError):
            schedule(problem, started_ids=['a'])

    def test_started_match_overrun_moves_later_match(self):
        problem = {'courts': ['one'], 'horizon': 100, 'rest': 0, 'notice': 10,
                   'matches': [{'id': 'a', 'players': ['a'], 'duration': 20},
                               {'id': 'b', 'players': ['b'], 'duration': 10}]}
        published = [{'id': 'a', 'court': 'one', 'start': 0, 'end': 10},
                     {'id': 'b', 'court': 'one', 'start': 10, 'end': 20}]
        result = schedule(problem, started_ids=['a'], published_schedule=published)
        self.assertEqual(result['status'], 'OPTIMAL')
        self.assertEqual(result['changed_matches'], 2)
        items = {item['id']: item for item in result['matches']}
        self.assertEqual(items['a'], {'id': 'a', 'court': 'one', 'start': 0, 'end': 20})
        self.assertGreaterEqual(items['b']['start'], 20)

    def test_empty(self):
        self.assertEqual(schedule({'courts': ['one'], 'horizon': 100,
                                   'rest': 30, 'matches': []})['makespan'], 0)


if __name__ == '__main__':
    unittest.main()


def test_direct_repair_conflicts_use_updated_duration_and_notice():
    from scheduler import schedule

    original = [dict(id='m', court='A', start=0, end=20)]
    problem = dict(courts=['A'], rest=10, horizon=100, notice=25,
                   closures=[dict(court='A', start=35, end=60)],
                   matches=[dict(id='m', players=['a'], duration=40)])
    result = schedule(problem, published_schedule=original, started_ids=['m'])
    assert result['status'] == 'INFEASIBLE'
    assert '0–40' in result['conflicts'][0]
    problem['matches'][0]['duration'] = 35
    assert schedule(problem, published_schedule=original, started_ids=['m'])['status'] == 'OPTIMAL'
    problem['matches'][0].update(duration=80, latest=20)
    result = schedule(problem)
    assert result['status'] == 'INFEASIBLE'
    assert any('latest start of 20' in reason for reason in result['conflicts'])
    assert any('minute 105' in reason for reason in result['conflicts'])


def test_prior_rest_and_closures_explain_tight_windows():
    from scheduler import schedule

    match = dict(id='F', players=['Lee', 'Jo'], duration=30, latest=60)
    problem = dict(courts=['A', 'B'], horizon=120, rest=40, matches=[match],
                   prior=[dict(players=['Lee'], end=21), dict(players=['Kim'], end=90)])
    result = schedule(problem)
    assert result['status'] == 'INFEASIBLE'
    assert len(result['conflicts']) == 1
    assert all(x in result['conflicts'][0] for x in ('Lee', 'minute 61', 'minute 60'))
    problem['prior'][0]['end'] = 20
    problem['closures'] = [dict(court='A', start=0, end=45),
                           dict(court='A', start=40, end=61),
                           dict(court='B', start=90, end=110)]
    assert schedule(problem)['matches'][0]['court'] == 'B'
    match['fixed_court'] = 'A'
    assert 'court A' in schedule(problem)['conflicts'][0]
    del match['fixed_court']
    problem['closures'][-1]['start'] = 89
    assert 'any court' in schedule(problem)['conflicts'][0]
    problem['closures'][1]['end'] = 60
    assert schedule(problem)['matches'][0]['start'] == 60


def test_collective_capacity_includes_rest_and_merged_closures():
    from scheduler import schedule

    matches = [dict(id=f'M{i}', duration=20, players=['Sam']) for i in range(3)]
    problem = dict(matches=matches, courts=['A', 'B'], horizon=79, rest=10)
    assert 'Sam needs 80 minutes' in schedule(problem)['conflicts'][0]
    problem['horizon'] = 80
    assert schedule(problem)['status'] == 'OPTIMAL'
    for i, match in enumerate(matches):
        match.update(players=[str(i)], fixed_court='A')
    problem['closures'] = [dict(court='A', start=0, end=15), dict(court='A', start=10, end=21)]
    assert 'only 59' in schedule(problem)['conflicts'][0]
    problem['closures'][1]['end'] = 20
    assert schedule(problem)['status'] == 'OPTIMAL'
    for match in matches:
        del match['fixed_court']
    problem['horizon'] = 39
    assert 'across all courts, but only 58' in schedule(problem)['conflicts'][0]
    problem['horizon'] = 40
    assert schedule(problem)['status'] == 'OPTIMAL'


def test_fragmented_court_time_identifies_long_matches_only():
    from scheduler import schedule

    matches = [dict(id=name, duration=duration, players=[name])
               for name, duration in [('L1', 30), ('L2', 30), ('S', 10)]]
    problem = dict(matches=matches, courts=['A'], rest=0, horizon=90,
                   closures=[dict(court='A', start=45, end=55),
                             dict(court='A', start=50, end=65)])
    result = schedule(problem)
    assert result['status'] == 'INFEASIBLE'
    reason, = result['conflicts']
    assert 'L1, L2 each need at least 30' in reason
    assert 'at most 1 of these 2 matches fit on court A' in reason
    problem['horizon'] = 95
    assert schedule(problem)['status'] == 'OPTIMAL'
    problem.update(horizon=45, courts=['A', 'B'], closures=[])
    matches[-1]['duration'] = 30
    assert 'at most 2 of these 3 matches fit across all courts' in schedule(problem)['conflicts'][0]


def test_flexible_match_does_not_hide_a_deadline_conflict():
    from scheduler import schedule

    jobs = [dict(id='early', duration=12, players=['x']),
            dict(id='semi1', duration=30, players=['a'], earliest=40, latest=60),
            dict(id='semi2', duration=25, players=['b'], earliest=40, latest=60),
            dict(id='late', duration=15, players=['z'], earliest=160)]
    problem = dict(matches=jobs, courts=['A'], rest=10, horizon=200)
    reason, = schedule(problem)['conflicts']
    assert '55 court minutes' in reason and 'between minutes 40 and 90' in reason
    assert 'early' not in reason and 'late' not in reason
    jobs[1]['latest'] = 65
    assert schedule(problem)['status'] == 'OPTIMAL'
    problem['courts'].append('B')
    for job in jobs:
        job['players'] = ['Sam']
    reason, = schedule(problem)['conflicts']
    assert 'Sam needs 65 minutes' in reason and 'only 55' in reason
    jobs[1]['latest'] = 75
    assert schedule(problem)['status'] == 'OPTIMAL'


def test_player_order_conflict_even_when_total_time_fits():
    from scheduler import schedule

    matches = [dict(id='A1', players=['Lee'], earliest=28, latest=37, duration=15),
               dict(id='A2', players=['Lee'], earliest=9, latest=45, duration=18)]
    problem = dict(courts=['A', 'B'], matches=matches, rest=11, horizon=110)
    result = schedule(problem)
    assert result['status'] == 'INFEASIBLE'
    reason, = result['conflicts']
    assert 'Player Lee' in reason and 'any order' in reason and '11 minutes' in reason
    assert 'A1 (28–37)' in reason and 'A2 (9–45)' in reason
    matches[0]['latest'] = 38
    assert schedule(problem)['status'] == 'OPTIMAL'


def test_doubles_pairwise_rest_without_one_common_player():
    from scheduler import schedule

    matches = [dict(id=str(i), duration=20, players=list(team))
               for i, team in enumerate(['ABCD', 'AEFG', 'BEHI'])]
    problem = dict(courts=['A', 'B'], matches=matches, horizon=79, rest=10)
    assert 'Every pair' in schedule(problem)['conflicts'][0]
    problem['horizon'] = 80
    assert schedule(problem)['status'] == 'OPTIMAL'
    problem['horizon'] = 79
    matches[2]['players'] = list('BJHI')
    assert schedule(problem)['status'] == 'OPTIMAL'


def test_rest_order_accounts_for_assigned_court_closure():
    from scheduler import schedule

    matches = [dict(id=str(i), players=['Lee'], duration=25, fixed_court=c)
               for i, c in enumerate(['A', 'B'])]
    problem = dict(courts=['A', 'B'], matches=matches, horizon=80, rest=20,
                   closures=[dict(court=c, start=0, end=11) for c in ['A', 'B']])
    assert 'Lee cannot fit' in schedule(problem)['conflicts'][0]
    problem['closures'][0]['end'] = 10
    assert schedule(problem)['status'] == 'OPTIMAL'


def test_deadline_option_keeps_rejected_schedule_and_started_slot_intact():
    from scheduler import schedule

    problem = dict(courts=['A', 'B'], horizon=100, rest=10, matches=[
        dict(id='semi', duration=45, players=['A']),
        dict(id='final', duration=20, players=['B'], latest=40, predecessors=['semi'])])
    published = [dict(id='semi', court='B', start=5, end=50)]
    result = schedule(problem, published_schedule=published, started_ids=['semi'])
    assert result['status'] == 'INFEASIBLE' and result['matches'] == []
    assert result['deadline_option'] == {'final': [40, 50]}
    assert problem['matches'][1]['latest'] == 40
    assert published[0]['start'] == 5
    problem['matches'][1]['fixed_start'] = 40
    assert 'deadline_option' not in schedule(problem, published_schedule=published, started_ids=['semi'])
