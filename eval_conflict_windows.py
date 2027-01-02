"""Reproduce the scheduling diagnostics benchmark on two synthetic samples."""
from collections import Counter
import json
from random import Random

from scheduler import _direct_conflicts, schedule


def evaluate(seed, count=600):
    rng = Random(seed)
    totals = Counter()
    for _ in range(count):
        matches = [dict(id=str(j), duration=rng.randint(5, 20), players=[str(rng.randrange(4))],
                        earliest=rng.randrange(30), latest=rng.randrange(30, 85)) for j in range(5)]
        problem = dict(matches=matches, courts=['A', 'B'], rest=rng.randrange(12), horizon=110)
        result = schedule(problem)
        # Exercise diagnostics even on feasible events to detect false warnings.
        reasons = _direct_conflicts(problem, {}, [], {'A': [], 'B': []})
        if result['status'] == 'INFEASIBLE':
            totals['explained' if reasons else 'unexplained'] += 1
        elif result['status'] in ('OPTIMAL', 'FEASIBLE'):
            totals['feasible'] += 1
            totals['false_warnings'] += int(bool(reasons))
        else:
            totals['unknown'] += 1
    return dict(seed=seed, total=count, **totals)


if __name__ == '__main__':
    print(json.dumps(dict(development=evaluate(55), additional=evaluate(87)), indent=2))
