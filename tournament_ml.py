"""Forecast a new semifinal draw without results or manual probability inputs."""
import argparse
from collections import defaultdict
from datetime import date
import json

import pandas as pd
from sklearn.linear_model import LogisticRegression

from feeder import rank_feeders
from historical_replay import ROOT, forecast_fixture
from scheduler import schedule


def ratings_before(history, day):
    # The stored gap was frozen before that day's play in build.py.
    ratings = defaultdict(lambda: 1500.)
    for row in history[history.date < day].itertuples():
        delta = 24 * (row.a_won - 1 / (1 + 10 ** (-row.elo_gap / 400)))
        for team, change in ((row.side_a, delta), (row.side_b, -delta)):
            for player in team.split('|'):
                ratings[row.discipline, player] += change
    return dict(ratings)


def fit_winner(history):
    train = history[history.split == 'train']
    return LogisticRegression().fit(train[['elo_gap']], train.a_won)


def plan_known(draw, history):
    """Forecast and schedule matches whose participants are already known."""
    if set(draw) != {'date', 'courts', 'rest', 'horizon', 'matches'}:
        raise ValueError('Expected date, courts, rest, horizon and matches')
    day = date.fromisoformat(draw['date']).isoformat()
    if day < '2025-01-01':
        raise ValueError('Use a date after model calibration in 2024')
    if not isinstance(draw['matches'], list) or not draw['matches']:
        raise ValueError('Provide at least one match')
    ratings, feeders, features, cold = ratings_before(history, day), {}, {}, set()
    for match in draw['matches']:
        key = match['id']
        discipline, round_name = match['discipline'], match['round']
        if not isinstance(key, str) or not key.strip() or key in feeders:
            raise ValueError('Match IDs must be unique nonempty strings')
        if discipline not in ('MS', 'WS', 'MD', 'WD', 'XD') or round_name not in ('R32', 'R16', 'QF', 'SF', 'Final'):
            raise ValueError('Unsupported discipline or round')
        size = 1 if discipline.endswith('S') else 2
        teams, strengths = {}, []
        for side in ('side_a', 'side_b'):
            names = match[side]
            if not isinstance(names, list) or len(names) != size:
                raise ValueError(f'Incorrect team size for {key}')
            if any(not isinstance(n, str) or not n.strip() or '|' in n for n in names):
                raise ValueError('Use nonempty individual player names')
            team = [' '.join(n.lower().split()) for n in names]
            teams[side] = team
            for player in team:
                if (discipline, player) not in ratings:
                    cold.add((discipline, player))
            strengths.append(sum(ratings.get((discipline, p), 1500.) for p in team) / size)
        if len(set(teams['side_a'] + teams['side_b'])) != 2 * size:
            raise ValueError(f'Duplicate player in {key}')
        feeders[key] = teams
        features[key] = dict(discipline=discipline, round=round_name, elo_gap=strengths[0] - strengths[1])
    fixture = forecast_fixture({'feeders': feeders}, features, fit_winner(history), include_details=True)
    problem = {key: draw[key] for key in ('courts', 'rest', 'horizon')}
    problem['matches'] = [dict(id=key, players=m['side_a'] + m['side_b'], duration=m['planned_duration'])
                          for key, m in fixture['feeders'].items()]
    draft = schedule(problem)
    return dict(policy='known participants', fixture=fixture, cold_starts=sorted(cold),
                semifinal_problem=problem, semifinal_draft=draft,
                history_through=history.loc[history.date < day, 'date'].max())


def prepare(draw, ratings, model):
    feeders, features, cold = {}, {}, set()
    finals = {}
    for discipline, pairs in draw['semifinals'].items():
        if discipline not in ('MS', 'WS', 'MD', 'WD', 'XD') or len(pairs) != 2:
            raise ValueError('Expected two semifinals per supported discipline')
        size = 1 if discipline.endswith('S') else 2
        seen, ids = set(), []
        for n, match in enumerate(pairs, 1):
            key = f'{discipline}-{n}'
            ids.append(key)
            teams, strength = {}, []
            for side in ('side_a', 'side_b'):
                players = match[side]
                if not isinstance(players, list) or len(players) != size:
                    raise ValueError(f'Incorrect team size for {key}')
                team = []
                for name in players:
                    if not isinstance(name, str) or not name.strip() or '|' in name:
                        raise ValueError('Use nonempty individual player names')
                    player = " ".join(name.lower().split())
                    if player in seen:
                        raise ValueError(f'Duplicate player in {discipline}')
                    seen.add(player)
                    team.append(player)
                    if (discipline, player) not in ratings:
                        cold.add((discipline, player))
                teams[side] = team
                strength.append(sum(ratings.get((discipline, p), 1500.) for p in team) / size)
            feeders[key] = teams
            features[key] = dict(discipline=discipline, round='SF', elo_gap=strength[0]-strength[1])
        finals[discipline] = dict(feeders=ids)
    if not feeders:
        raise ValueError('Empty draw')
    fixture = {k: draw[k] for k in ('courts', 'rest', 'horizon')}
    fixture.update(feeders=feeders, finals=finals)
    fixture = forecast_fixture(fixture, features, model, include_details=True)
    for final in finals.values():
        # Finalists are unknown. Use the larger of their two feeder allowances.
        final['duration'] = max(fixture['feeders'][k]['planned_duration'] for k in final['feeders'])
    return fixture, sorted(cold)


def plan(draw, history, *, weighted=False):
    if set(draw) != {'date', 'semifinals', 'courts', 'rest', 'horizon'}:
        raise ValueError('Expected only date, semifinals, courts, rest and horizon')
    day = date.fromisoformat(draw['date']).isoformat()
    if day < '2025-01-01':
        raise ValueError('Use a date after model calibration in 2024')
    fixture, cold = prepare(draw, ratings_before(history, day), fit_winner(history))
    ranking_input = fixture['feeders']
    if not weighted:
        ranking_input = {k: dict(m, probability_a=.5) for k, m in ranking_input.items()}
    order = rank_feeders(ranking_input, {d: f['feeders'] for d, f in fixture['finals'].items()})
    problem = {k: fixture[k] for k in ('courts', 'rest', 'horizon')}
    problem['matches'] = []
    for row in order:
        key = row['feeder_id']
        m = fixture['feeders'][key]
        problem['matches'].append(dict(id=key, players=m['side_a'] + m['side_b'],
                                       duration=m['planned_duration']))
    # Pin the first compatible wave, retry without those pins if infeasible.
    busy, wave = set(), []
    for m in problem['matches']:
        if len(wave) < len(problem['courts']) and not busy.intersection(m['players']):
            busy.update(m['players'])
            wave.append(m['id'])
    pinned = [dict(m, fixed_start=0) if m['id'] in wave else m for m in problem['matches']]
    draft = schedule(dict(problem, matches=pinned))
    fallback = draft['status'] not in ('OPTIMAL', 'FEASIBLE')
    if fallback:
        draft = schedule(problem)
    return dict(policy="weighted" if weighted else "uniform", fixture=fixture, cold_starts=cold, ranking=order, unpinned_retry=fallback,
                semifinal_problem=problem, semifinal_draft=draft,
                history_through=history.loc[history.date < day, 'date'].max())


def plan_next_stage(problem, published, fixture, results, now, day, history):
    """Forecast confirmed next-round teams while retaining advancement constraints."""
    from copy import deepcopy
    from advance_finals import advance_stage, next_match_teams
    from verifier import verify_schedule

    prepared = deepcopy(fixture)
    targets = prepared.get('next_matches', prepared.get('finals', {}))
    for target in targets.values():
        if target.get('discipline') not in ('MS', 'WS', 'MD', 'WD', 'XD') or target.get('round') not in ('R32', 'R16', 'QF', 'SF', 'Final'):
            raise ValueError('ML next matches require a supported discipline and round')
        # The learned allowance replaces this temporary value below.
        target['duration'] = 1
    advanced = advance_stage(problem, published, prepared, results, now)
    matches = []
    for key, target in targets.items():
        teams = next_match_teams(target, prepared['feeders'], results)
        matches.append(dict(id=key, discipline=target['discipline'], round=target['round'],
                            side_a=teams[0], side_b=teams[1]))
    draw = dict(date=day, courts=problem['courts'], rest=problem['rest'],
                horizon=problem['horizon'], matches=matches)
    forecast = plan_known(draw, history)
    estimates = forecast['fixture']['feeders']
    next_problem = advanced['problem']
    for match in next_problem['matches']:
        match['duration'] = estimates[match['id']]['planned_duration']
    draft = schedule(next_problem)
    if draft['status'] in ('OPTIMAL', 'FEASIBLE') and verify_schedule(next_problem, draft['matches']):
        raise RuntimeError('ML next-round draft failed verification')
    return dict(problem=next_problem, draft=draft, forecasts=estimates,
                cold_starts=forecast['cold_starts'], history_through=forecast['history_through'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('draw', type=argparse.FileType('r'))
    parser.add_argument('--weighted', action='store_true')
    args = parser.parse_args()
    draw = json.load(args.draw)
    history = pd.read_csv(ROOT / 'matches.csv')
    if 'matches' in draw:
        if args.weighted:
            parser.error('--weighted is only available for semifinal feeders')
        result = plan_known(draw, history)
    else:
        result = plan(draw, history, weighted=args.weighted)
    print(json.dumps(result, indent=2))
