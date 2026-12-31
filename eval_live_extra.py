"""Additional live Ollama cases with fixed, reviewable checks."""
from copy import deepcopy
import argparse
from functools import partial
import json
from pathlib import Path
from rules_agent import create_natural_agent, ollama_json, retrieve_rules
from verifier import verify_schedule

ROOT = Path(__file__).parent
PROBLEM = {'courts':['A','B'], 'horizon':300, 'rest':60, 'notice':0,
           'matches':[{'id':'m1','players':['Alice','Bob'],'duration':40},
                      {'id':'m2','players':['Alice','Carol'],'duration':30}]}
PUBLISHED = [{'id':'m1','court':'A','start':0,'end':40},
             {'id':'m2','court':'B','start':100,'end':130}]
CASES = [
 ('rule_interval', 'How long is the interval when the leading score reaches 11 points?', {}, '60'),
 ('rule_service', 'How high can the shuttle be when struck during a standard service?', {}, '1.15'),
 ('repair_closure', 'Court B is closed from minute 90 to minute 140. Repair the published schedule.',
  {'problem':PROBLEM,'published_schedule':PUBLISHED}, None),
 ('clarify_closure', 'A court is closed. Repair my published schedule.',
  {'problem':PROBLEM,'published_schedule':PUBLISHED}, None),
]


def run(only=None, output=ROOT/'live_extra_results.json'):
    graph = create_natural_agent(partial(ollama_json, timeout=300))
    cases = []
    for name, prompt, context, expected in CASES:
        if only and name not in only:
            continue
        try:
            response = graph.invoke({'message':prompt, 'context':deepcopy(context)})['response']
            checks = {}
            if name.startswith('rule'):
                citations = response.get('citations', [])
                checks['expected_answer'] = expected in response.get('answer','')
                checks['exact_source_quote'] = bool(citations) and all(
                    any(c.get('quote') in p['text'] and c.get('page') == p['page']
                        for p in retrieve_rules(prompt)) for c in citations)
            elif name == 'repair_closure':
                changes = response.get('changes', [])
                checks['explicit_closure'] = changes == [{'kind':'closure','court':'B','start':90,'end':140}]
                result = response.get('result') or {}
                changed = deepcopy(PROBLEM)
                changed['closures'] = [{'court':'B','start':90,'end':140}]
                checks['verified_proposal'] = (response.get('requires_approval') is True and
                    result.get('status') in ('OPTIMAL','FEASIBLE') and
                    not verify_schedule(changed,result['matches']))
            else:
                checks['clarifies_without_proposal'] = (response.get('action') == 'clarify' and
                    not response.get('requires_approval') and bool(response.get('question')))
            cases.append({'case':name,'prompt':prompt,'checks':checks,'passed':all(checks.values()),'response':response})
        except Exception as exc:
            cases.append({'case':name,'prompt':prompt,'checks':{},'passed':False,'error':str(exc)})
        print(name,cases[-1]['passed'],flush=True)
        output.write_text(json.dumps({'passed':sum(c['passed'] for c in cases),
            'total':len(cases),'cases':cases},indent=2)+'\n')
    return cases

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', nargs='*', choices=[case[0] for case in CASES])
    parser.add_argument('--output', type=Path, default=ROOT/'live_extra_results.json')
    args = parser.parse_args()
    raise SystemExit(0 if all(c['passed'] for c in run(args.only, args.output)) else 1)
