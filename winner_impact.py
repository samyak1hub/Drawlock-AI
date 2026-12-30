"""Paired replay varying only the use of winner probabilities in dispatch."""
import json
import pandas as pd
from tournament_ml import ROOT, fit_winner, prepare, ratings_before
from workflow import simulate_event
from feeder import conflict_edges


def replay(fixture, scenario, policy):
    result = simulate_event(fixture, scenario, policy)
    draft = result['publication']
    if not draft or not result['final_draft'] or result['final_draft']['makespan'] is None:
        raise RuntimeError(result['status'])
    starts = {e['feeder']: e['time'] for e in result['events'] if e['type'] == 'start'}
    return dict(starts=starts, publication=draft['time'], invalid=bool(result['publication_violations']),
                finish=result['final_draft']['makespan'])


def compare(rows, history, model, measured=False):
    results = []
    for edition, group in rows.groupby('edition'):
        pairs, outcomes = {}, {}
        for d, matches in group.groupby('discipline'):
            if len(matches) != 2:
                continue
            pairs[d] = []
            for i, row in enumerate(matches.sort_values(['side_a','side_b']).itertuples(), 1):
                pairs[d].append(dict(side_a=row.side_a.split('|'), side_b=row.side_b.split('|')))
                outcomes[f'{d}-{i}'] = dict(winner='a' if row.a_won else 'b',
                                           duration=int(row.duration_minutes) if measured else None)
        if len(pairs) < 2:
            continue
        day = group.date.min()
        draw = dict(date=day, courts=['A','B'], rest=60, horizon=960, semifinals=pairs)
        fixture, _ = prepare(draw, ratings_before(history, day), model)
        if not measured:
            for key, m in fixture['feeders'].items():
                outcomes[key]['duration'] = m['planned_duration']
        edges = conflict_edges(fixture['feeders'], {d:f['feeders'] for d,f in fixture['finals'].items()})
        uniform, weighted = [replay(fixture, outcomes, p) for p in ('uniform','weighted')]
        results.append(dict(edition=edition, conflicts=len(edges), uniform=uniform, weighted=weighted))
    summary = dict(editions=len(results), with_conflicts=sum(bool(r['conflicts']) for r in results),
                   changed_starts=sum(r['uniform']['starts'] != r['weighted']['starts'] for r in results))
    for metric in ('publication','finish','invalid'):
        diff = [r['weighted'][metric] - r['uniform'][metric] for r in results]
        summary[metric] = dict(better=sum(v<0 for v in diff), tied=diff.count(0),
                               worse=sum(v>0 for v in diff), total_delta=sum(diff))
    return dict(summary=summary, pairs=results)


if __name__ == '__main__':
    history = pd.read_csv(ROOT / 'matches.csv')
    model = fit_winner(history)
    report = {}
    for name, data in [('estimated', history), ('measured', pd.read_csv(ROOT / 'timed_matches.csv'))]:
        rows = data[(data.split == 'test') & (data['round'] == 'SF')]
        report[name] = compare(rows, history, model, name == 'measured')
        print(name, report[name]['summary'])
    (ROOT / 'winner_impact.json').write_text(json.dumps(report, indent=2) + '\n')
