"""Synthetic doubles scheduling stress test with shared players and court restrictions."""
import json
from random import Random

from scheduler import schedule, _direct_conflicts


def evaluate(seed, count=300):
    rng = Random(seed)
    roster = [f'P{i}' for i in range(24)]
    stats = dict(seed=seed, total=count, feasible=0, false_warnings=0,
                 explained=0, verified_options=0, unexplained=0, unknown=0)
    for _ in range(count):
        matches = [dict(id=f'D{i}', players=rng.sample(roster, 4), duration=rng.randrange(25, 46),
                        earliest=rng.randrange(30), latest=rng.randrange(95, 201),
                        fixed_court=rng.choice(['A', 'B', None, None])) for i in range(6)]
        problem = dict(courts=['A', 'B'], matches=matches, rest=30, horizon=250,
                       closures=[dict(court='A', start=75, end=105)])
        result = schedule(problem)
        reasons = _direct_conflicts(problem, {}, [], {'A': [(75, 105)], 'B': []})
        if result['status'] == 'INFEASIBLE':
            if result.get('deadline_option'):
                edits = result['deadline_option']
                revised = [dict(m, latest=edits[m['id']][1]) if m['id'] in edits else m for m in matches]
                replay = schedule(dict(problem, matches=revised))
                if replay['status'] not in ('OPTIMAL', 'FEASIBLE'):
                    raise RuntimeError('Deadline option failed replay')
                stats['verified_options'] += 1
            else:
                stats['explained' if reasons else 'unexplained'] += 1
        elif result['status'] in ('FEASIBLE', 'OPTIMAL'):
            stats['feasible'] += 1
            stats['false_warnings'] += int(bool(reasons))
        else:
            stats['unknown'] += 1
    return stats


if __name__ == '__main__':
    print(json.dumps([evaluate(101), evaluate(202), evaluate(303)], indent=2))
