"""Rank unresolved feeder matches by expected reduction of possible final conflicts.

Each feeder has two possible winning teams, their probability, and an optional
observed winner. Each final names exactly two distinct feeder matches. This
module evaluates hypothetical outcomes only; it does not schedule courts or
advance winners. The caller must supply admissible, fixed-bracket outcomes.
"""
from itertools import combinations, product
import math


def _validate(feeders, finals):
    for name, match in feeders.items():
        probability = match['probability_a']
        if not isinstance(probability, (int, float)) or not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError(f'Invalid probability for {name}')
        teams = [match['side_a'], match['side_b']]
        if any(not team or len(set(team)) != len(team) for team in teams):
            raise ValueError(f'Empty or duplicate player in feeder {name}')
        if set(teams[0]) & set(teams[1]):
            raise ValueError(f'Player on both sides of feeder {name}')
        if match.get('winner') not in (None, 'a', 'b'):
            raise ValueError(f'Invalid winner for {name}')
    for name, sources in finals.items():
        if len(sources) != 2 or len(set(sources)) != 2 or any(source not in feeders for source in sources):
            raise ValueError(f'Invalid feeders for final {name}')


def conflict_edges(feeders, finals):
    """Return pairs of finals that could share a player under one outcome vector."""
    _validate(feeders, finals)
    edges = set()
    for left, right in combinations(finals, 2):
        relevant = list(dict.fromkeys(finals[left] + finals[right]))
        options = [(feeders[key].get('winner'),) if feeders[key].get('winner') else ('a', 'b') for key in relevant]
        for choices in product(*options):
            outcomes = dict(zip(relevant, choices))
            participants = []
            for final in (left, right):
                players = set()
                for source in finals[final]:
                    players.update(feeders[source]['side_' + outcomes[source]])
                participants.append(players)
            if participants[0] & participants[1]:
                edges.add((left, right))
                break
    return edges


def rank_feeders(feeders, finals, *, duration_aware=False):
    """Return unresolved feeders ranked by expected immediate edge removal.

    Ties use shorter planned_duration, then feeder ID. Missing planned duration
    sorts after known durations. Probabilities are assumed available at the
    decision time and conditional on the current observations.
    """
    baseline = conflict_edges(feeders, finals)
    results = []
    for name, match in feeders.items():
        if match.get('winner') is not None:
            continue
        removed = {}
        for outcome in ('a', 'b'):
            updated = dict(feeders)
            updated[name] = dict(match, winner=outcome)
            removed[outcome] = len(baseline - conflict_edges(updated, finals))
        probability = match['probability_a']
        score = probability * removed['a'] + (1 - probability) * removed['b']
        duration = match.get('planned_duration')
        if duration is not None and (not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0):
            raise ValueError(f'Invalid planned duration for {name}')
        results.append({'feeder_id': name, 'expected_removed': score, 'removed_if_a': removed['a'], 'removed_if_b': removed['b'],
                        'conflict_per_minute': score / duration if duration_aware and duration is not None else None})
    if duration_aware and any(feeders[row['feeder_id']].get('planned_duration') is None for row in results):
        raise ValueError('Duration-aware ranking requires every planned duration')
    return sorted(results, key=lambda row: (-(row['conflict_per_minute'] if duration_aware else row['expected_removed']),
                                             -row['expected_removed'], feeders[row['feeder_id']].get('planned_duration') or math.inf,
                                             str(row['feeder_id'])))


def select_wave(feeders, finals, court_capacity, start_time, available_at, occupied_players=()):
    """Select compatible unresolved feeders for courts available at start_time.

    Each entry in available_at maps a player ID to their earliest eligible start
    in the same time units as start_time. All feeder players must have entries.
    occupied_players lists players already assigned to a concurrent match.
    This chooses matches only; the caller assigns courts and validates the full
    timetable against current event state.
    """
    if isinstance(court_capacity, bool) or not isinstance(court_capacity, int) or court_capacity < 0:
        raise ValueError('court_capacity must be a non-negative integer')
    if not isinstance(start_time, (int, float)) or not math.isfinite(start_time):
        raise ValueError('start_time must be finite')
    ranked = rank_feeders(feeders, finals)
    busy = set(occupied_players)
    selection = []
    for item in ranked:
        if len(selection) >= court_capacity:
            break
        match = feeders[item['feeder_id']]
        players = set(match['side_a']) | set(match['side_b'])
        for player in players:
            eligible_time = available_at.get(player)
            if not isinstance(eligible_time, (int, float)) or not math.isfinite(eligible_time):
                raise ValueError(f'Missing or invalid available_at for {player}')
        if players & busy or any(available_at[player] > start_time for player in players):
            continue
        selection.append(item)
        busy.update(players)
    return selection
