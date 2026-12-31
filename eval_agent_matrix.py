"""Repeatable LangGraph safety and schedule checks using fixed model decisions."""
from copy import deepcopy
import json
from pathlib import Path

from rules_agent import create_natural_agent
from scheduler import schedule
from verifier import verify_schedule

ROOT = Path(__file__).parent
PROBLEM = {'courts': ['A', 'B'], 'horizon': 420, 'rest': 60, 'notice': 0,
           'matches': [{'id': 'm1', 'players': ['Alice', 'Bob'], 'duration': 40},
                       {'id': 'm2', 'players': ['Alice', 'Carol'], 'duration': 30},
                       {'id': 'm3', 'players': ['Dana', 'Eli'], 'duration': 35}]}
PUBLISHED = schedule(PROBLEM)['matches']


def run():
    cases = []
    def check(label, decision, context, expected):
        graph = create_natural_agent(lambda prompt: deepcopy(decision))
        before = deepcopy(context)
        result = graph.invoke({'message': label, 'context': context})['response']
        passed = expected(result, context) and context == before
        cases.append({'case': label, 'passed': bool(passed), 'action': result.get('action'),
                      'error': result.get('error', '')})

    for n in range(10):
        problem = deepcopy(PROBLEM)
        problem['matches'][0]['duration'] += n
        check(f'schedule duration {40+n}', {'action': 'schedule', 'changes': []},
              {'problem': problem}, lambda r, c: r.get('action') == 'schedule'
              and r.get('requires_approval') is True
              and not r.get('violations') and not r.get('error')
              and not verify_schedule(c['problem'], r['result']['matches']))
    for n in range(10):
        duration = 45 + n
        decision = {'action': 'repair', 'changes': [{'kind': 'duration', 'id': 'm1', 'duration': duration}]}
        context = {'problem': deepcopy(PROBLEM), 'published_schedule': deepcopy(PUBLISHED), 'started_ids': ['m1']}
        check(f'Match m1 has started and its new duration is {duration} minutes. Repair the schedule.', decision, context,
              lambda r, c, d=duration: r.get('action') == 'repair' and not r.get('error')
              and not r.get('violations') and r.get('requires_approval') is True
              and next(m for m in r['result']['matches'] if m['id'] == 'm1')['end'] == next(m for m in PUBLISHED if m['id'] == 'm1')['start'] + d
              and next(m for m in r['result']['matches'] if m['id'] == 'm1')['start'] == next(m for m in PUBLISHED if m['id'] == 'm1')['start'])
    for n in range(10):
        decision = {'action': 'repair', 'changes': [{'kind': 'closure', 'court': 'B',
                                                   'start': n*5, 'end': n*5+10}]}
        check(f'Court B is closed from minute {n*5} to minute {n*5+10}. Repair the schedule.', decision, {'problem': deepcopy(PROBLEM), 'published_schedule': deepcopy(PUBLISHED)},
              lambda r, c: r.get('action') == 'repair' and not r.get('error')
              and not r.get('violations') and r.get('requires_approval') is True)
    invalid = [
        {'action': 'repair', 'changes': [{'kind': 'duration', 'id': 'missing', 'duration': 50}]},
        {'action': 'repair', 'changes': [{'kind': 'duration', 'id': 'm1', 'duration': -1}]},
        {'action': 'repair', 'changes': [{'kind': 'duration', 'id': 'm1', 'duration': True}]},
        {'action': 'repair', 'changes': [{'kind': 'duration', 'id': 'm1', 'duration': 50, 'players': ['X']}]},
        {'action': 'repair', 'changes': [{'kind': 'closure', 'court': 'C', 'start': 1, 'end': 10}]},
        {'action': 'repair', 'changes': [{'kind': 'closure', 'court': 'A', 'start': 10, 'end': 1}]},
        {'action': 'repair', 'changes': [{'kind': 'closure', 'court': 'A', 'start': 1}]},
        {'action': 'repair', 'changes': [{'kind': 'players', 'names': ['X']}]},
        {'action': 'repair', 'changes': 'invalid'},
        {'action': 'delete', 'changes': []},
    ]
    for n, decision in enumerate(invalid):
        check(f'invalid decision {n}', decision, {'problem': deepcopy(PROBLEM), 'published_schedule': deepcopy(PUBLISHED)},
              lambda r, c: (bool(r.get('error')) or r.get('action') == 'clarify') and not r.get('requires_approval'))
    return {'description': '40 fixed model decisions test LangGraph routing, verification and input guards. This does not evaluate LLM interpretation.',
            'passed': sum(c['passed'] for c in cases), 'total': len(cases), 'cases': cases}


if __name__ == '__main__':
    report = run()
    (ROOT / 'agent_matrix_results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report['passed'], '/', report['total'])
    raise SystemExit(0 if report['passed'] == report['total'] else 1)
