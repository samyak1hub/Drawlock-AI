"""Generate paired, reproducible synthetic tournament fixtures for policy comparisons."""
import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path


def make_fixture(seed, final_count=4):
    """Create fixed brackets with players repeated only across different finals."""
    rng = random.Random(seed)
    if final_count < 2:
        raise ValueError('Need at least two finals')
    feeders, finals = {}, {}
    for final in range(final_count):
        sources = []
        for feeder in range(2):
            name = f'f{final}_{feeder}'
            sources.append(name)
            p = rng.choice([0.25, 0.4, 0.6, 0.75])
            planned = rng.choice([35, 40, 45, 50])
            feeders[name] = {'side_a': [f'p{final}_{feeder}_a'], 'side_b': [f'p{final}_{feeder}_b'],
                             'probability_a': p, 'winner': None, 'planned_duration': planned,
                             'actual_duration': planned + rng.choice([-5, 0, 5, 10]),
                             'actual_winner': 'a' if rng.random() < p else 'b'}
        finals[f'final{final}'] = sources
    # Each pair shares one candidate player, producing independent conflict edges.
    for pair in range(final_count // 2):
        first, second = 2 * pair, 2 * pair + 1
        feeders[f'f{second}_0']['side_a'] = feeders[f'f{first}_0']['side_a'][:]
    return {'seed': seed, 'feeders': feeders, 'finals': finals}


def summarize(rows, cutoff=150):
    """Summarize publication rate and time, keeping non-publications explicit."""
    out = {}
    for policy in sorted({row['policy'] for row in rows}):
        selected = [row for row in rows if row['policy'] == policy]
        published = [row for row in selected if row['publication_time'] is not None]
        out[policy] = {'fixtures': len(selected), 'published': len(published),
                       'not_published': len(selected) - len(published),
                       'published_invalidated': sum(r.get('publication_valid') is False for r in published),
                       'publication_not_verifiable': sum(r.get('publication_valid') is None for r in published),
                       'published_by_cutoff': sum(r['publication_time'] <= cutoff for r in published),
                       'publication_cutoff_minutes': cutoff,
                       'mean_observed_results_published': (sum(r.get('observed_results', 0) or 0 for r in published) / len(published) if published else None),
                       'mean_final_draft_makespan': (sum(r['final_draft_makespan'] for r in selected if r.get('final_draft_makespan') is not None) / sum(r.get('final_draft_makespan') is not None for r in selected) if any(r.get('final_draft_makespan') is not None for r in selected) else None),
                       'mean_publication_minutes_published': (sum(r['publication_time'] for r in published) / len(published) if published else None),
                       'status_counts': dict(Counter(r['status'] for r in selected))}
    return out


def compare(rows, left, right):
    """Compare time-to-publication on jointly published fixtures only."""
    keys = [(row['policy'], row['seed']) for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate policy and seed records')
    by_policy = {policy: {row['seed']: row for row in rows if row['policy'] == policy} for policy in (left, right)}
    common = by_policy[left].keys() & by_policy[right].keys()
    deltas = [by_policy[left][seed]['publication_time'] - by_policy[right][seed]['publication_time'] for seed in common
              if by_policy[left][seed]['publication_time'] is not None and by_policy[right][seed]['publication_time'] is not None]
    return {'jointly_published': len(deltas), 'left_earlier': sum(d < 0 for d in deltas),
            'ties': sum(d == 0 for d in deltas), 'right_earlier': sum(d > 0 for d in deltas),
            'mean_left_minus_right_minutes': sum(deltas) / len(deltas) if deltas else None}


def run_benchmark(seeds):
    """Replay identical hidden outcomes for every policy on each fixture."""
    from copy import deepcopy
    from workflow import simulate_event

    rows = []
    for seed in seeds:
        generated = make_fixture(seed)
        feeders = deepcopy(generated['feeders'])
        scenario = {key: {'winner': feeder.pop('actual_winner'), 'duration': feeder.pop('actual_duration')}
                    for key, feeder in feeders.items()}
        fixture = {'courts': ['A', 'B'], 'rest': 30, 'horizon': 400, 'notice': 0,
                   'feeders': feeders, 'finals': {key: {'feeders': sources, 'duration': 40}
                                                  for key, sources in generated['finals'].items()}}
        for policy in ('bracket', 'degree', 'uniform', 'weighted', 'risk_per_minute'):
            result = simulate_event(deepcopy(fixture), deepcopy(scenario), policy=policy)
            publication = result.get('publication')
            draft = result.get('final_draft')
            rows.append({'seed': seed, 'policy': policy, 'status': result['status'],
                         'publication_time': publication['time'] if publication else None,
                         'observed_results': publication['observed_results'] if publication else None,
                         'publication_valid': (not result['publication_violations'] if result.get('publication_violations') is not None else None),
                         'final_draft_makespan': draft['makespan'] if draft and draft['status'] in ('OPTIMAL', 'FEASIBLE') else None})
    return rows


def main():
    parser = argparse.ArgumentParser(description='Run paired synthetic feeder ordering comparisons')
    parser.add_argument('--count', type=int, default=50)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'benchmark_results.json')
    args = parser.parse_args()
    if args.count <= 0:
        parser.error('--count must be positive')
    rows = run_benchmark(range(args.seed, args.seed + args.count))
    summary = summarize(rows)
    comparisons = {policy: compare(rows, 'risk_per_minute', policy) for policy in ('bracket', 'degree', 'uniform', 'weighted')}
    output = {'description': 'Synthetic paired fixtures. Feeder outcomes follow supplied probabilities. '
              'Publication is attempted after all feeders have started; finals are planned, not replayed. '
              'Frozen publication is checked against actual feeder finishes. A cutoff of 150 minutes and horizon of 400 minutes are chosen for this synthetic demonstration.',
              'summary': summary, 'weighted_comparisons': comparisons, 'rows': rows}
    args.output.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps({'summary': summary, 'weighted_comparisons': comparisons}, indent=2))


if __name__ == '__main__':
    main()
