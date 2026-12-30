"""Replay a fixed two-stage tournament and test a robust finals announcement.

Fixture contains courts, rest, horizon, optional notice, closures and prior;
feeders map IDs to side_a, side_b, probability_a and planned_duration; finals
map IDs to {feeders: [two IDs], duration: integer}. scenario maps feeder IDs to
{winner: 'a'/'b', duration: integer}. Durations, time and rest are minutes.
All participants in each feeder play, while only winners reach the finals.
"""
from copy import deepcopy
from feeder import conflict_edges, rank_feeders
from scheduler import schedule
from verifier import verify_schedule


def simulate_event(fixture, scenario, policy='weighted'):
    """Run feeder replay with hidden outcomes and conservative publication.

    A finals draft is checked after all feeders have started and at each later
    finish. Running end times use planned durations and elapsed time. A draft
    guarantees outcomes under these point estimates only. Actual overruns can
    invalidate it. Final matches are planned after all results are known; they
    are not played during this replay.
    """
    if policy not in ('weighted', 'uniform', 'degree', 'bracket', 'risk_per_minute'):
        raise ValueError('unknown policy')
    courts = fixture['courts']
    rest, horizon = fixture['rest'], fixture['horizon']
    if not courts or len(set(courts)) != len(courts):
        raise ValueError('courts must be unique and nonempty')
    if any(isinstance(x, bool) or not isinstance(x, int) for x in (rest, horizon)) or rest < 0 or horizon <= 0:
        raise ValueError('invalid rest or horizon')
    feeders = deepcopy(fixture['feeders'])
    finals = fixture['finals']
    sources = {k: v['feeders'] for k, v in finals.items()}
    if not feeders or not finals or set(scenario) != set(feeders):
        raise ValueError('feeders, finals and matching scenario are required')
    for key, feeder in feeders.items():
        if feeder.get('winner') is not None:
            raise ValueError('input feeder winners must be unresolved')
        for field in ('planned_duration',):
            if isinstance(feeder.get(field), bool) or not isinstance(feeder.get(field), int) or feeder[field] <= 0:
                raise ValueError('planned durations must be positive integers')
        outcome = scenario[key]
        if outcome.get('winner') not in ('a', 'b') or isinstance(outcome.get('duration'), bool) or not isinstance(outcome.get('duration'), int) or outcome['duration'] <= 0:
            raise ValueError('invalid scenario outcome')
    for final in finals.values():
        duration = final.get('duration')
        if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
            raise ValueError('final durations must be positive integers')
    conflict_edges(feeders, sources)
    source_list = [source for group in sources.values() for source in group]
    if len(source_list) != len(set(source_list)) or set(source_list) != set(feeders):
        raise ValueError('each feeder must belong to exactly one final')
    for final_id, group in sources.items():
        first, second = (feeders[source] for source in group)
        if set(first['side_a'] + first['side_b']) & set(second['side_a'] + second['side_b']):
            raise ValueError(f'player appears in both feeders for final {final_id}')
    closures = fixture.get('closures', [])
    for c in closures:
        if c['court'] not in courts or not all(isinstance(c[k], int) and not isinstance(c[k], bool) for k in ('start', 'end')) or not 0 <= c['start'] < c['end'] <= horizon:
            raise ValueError('invalid closure')
    prior = fixture.get('prior', [])
    availability = {}
    for f in feeders.values():
        for player in f['side_a'] + f['side_b']:
            availability[player] = 0
    for previous in prior:
        for player in previous['players']:
            availability[player] = max(availability.get(player, 0), previous['end'] + rest)
    running, completed, scheduled = {}, {}, {}
    events, publication = [], None
    now = max(0, fixture.get('notice', 0))
    final_status = 'completed'

    def publication_check():
        edges = conflict_edges(feeders, sources)
        possible = {}
        for key, f in feeders.items():
            choices = [f['winner']] if f.get('winner') else ['a', 'b']
            possible[key] = {p for choice in choices for p in f['side_' + choice]}
        expected_ends = {key: (completed[key]['end'] if key in completed else
                         max(now + 1, entry['start'] + feeders[key]['planned_duration']))
                         for key, entry in scheduled.items()}
        # Every candidate player in a final may have played any earlier feeder.
        definitions = []
        for final_id, final in finals.items():
            candidates = set().union(*(possible[k] for k in final['feeders']))
            latest_finish = max([expected_ends[k] for k in final['feeders']] +
                [expected_ends[k] for k, f in feeders.items()
                 if candidates & set(f['side_a'] + f['side_b'])] +
                [p['end'] for p in prior if candidates & set(p['players'])])
            tokens = ['edge:' + repr(edge) for edge in sorted(edges) if final_id in edge]
            definitions.append({'id': final_id, 'players': tokens or ['final:' + final_id],
                                'duration': final['duration'], 'earliest': max(now + fixture.get('notice', 0), latest_finish + rest)})
        predicted_busy = [
            {'court': entry['court'], 'start': now, 'end': expected_ends[key]}
            for key, entry in scheduled.items()
            if key not in completed and now < expected_ends[key] <= horizon
        ]
        if any(expected_ends[key] > horizon for key in scheduled if key not in completed):
            return {'status': 'INFEASIBLE', 'matches': [], 'makespan': None}
        instance = {'courts': courts, 'horizon': horizon, 'rest': rest,
                    'closures': closures + predicted_busy, 'matches': definitions}
        return schedule(instance)

    while len(completed) < len(feeders):
        # Outcomes are read only when simulated finish time is reached.
        for key, entry in list(running.items()):
            if entry['actual_end'] <= now:
                outcome = scenario[key]
                feeders[key]['winner'] = outcome['winner']
                completed[key] = {'end': entry['actual_end']}
                for player in feeders[key]['side_a'] + feeders[key]['side_b']:
                    availability[player] = entry['actual_end'] + rest
                events.append({'type': 'finish', 'time': entry['actual_end'], 'feeder': key, 'winner': outcome['winner']})
                del running[key]
        for entry in running.values():
            if any(c['court'] == entry['court'] and c['start'] <= now < c['end'] for c in closures):
                return {'status': 'court_closure_overrun', 'events': events, 'publication': publication}
        busy_courts = {r['court'] for r in running.values()}
        busy_players = {p for key in running for p in feeders[key]['side_a'] + feeders[key]['side_b']}
        candidates = [k for k in feeders if k not in scheduled]
        if policy == 'bracket':
            ranked = sorted(candidates)
        elif policy == 'degree':
            edges = conflict_edges(feeders, sources)
            ranked = sorted(candidates, key=lambda k: (-sum(1 for edge in edges if any(k in sources[f] for f in edge)), feeders[k]['planned_duration'], k))
        else:
            ranking_input = deepcopy(feeders)
            if policy == 'uniform':
                for f in ranking_input.values():
                    f['probability_a'] = .5
            ranked = [r['feeder_id'] for r in rank_feeders(ranking_input, sources,
                      duration_aware=policy == 'risk_per_minute') if r['feeder_id'] in candidates]
        for court in courts:
            if court in busy_courts:
                continue
            for key in ranked:
                if key in scheduled:
                    continue
                f = feeders[key]
                players = set(f['side_a'] + f['side_b'])
                if players & busy_players or any(availability[p] > now for p in players):
                    continue
                if any(c['court'] == court and now < c['end'] and c['start'] < now + f['planned_duration'] for c in closures):
                    continue
                actual_end = now + scenario[key]['duration']
                running[key] = {'court': court, 'start': now, 'actual_end': actual_end}
                scheduled[key] = {'court': court, 'start': now}
                busy_players.update(players)
                events.append({'type': 'start', 'time': now, 'feeder': key, 'court': court})
                break
        if len(scheduled) == len(feeders) and publication is None:
            draft = publication_check()
            if draft['status'] in ('OPTIMAL', 'FEASIBLE'):
                publication = {'time': now, 'observed_results': len(completed), 'draft': draft}
            elif draft['status'] not in ('INFEASIBLE', 'UNKNOWN'):
                raise RuntimeError('unexpected solver status: ' + draft['status'])
        if len(completed) == len(feeders):
            break
        future = [r['actual_end'] for r in running.values() if r['actual_end'] > now]
        future += [v for v in availability.values() if v > now]
        future += [c['start'] for c in closures if c['start'] > now]
        future += [c['end'] for c in closures if c['end'] > now]
        if not future or min(future) > horizon:
            final_status = 'incomplete'
            break
        now = min(future)

    final_draft = publication_check() if len(completed) == len(feeders) else None
    if final_draft and final_draft['status'] not in ('OPTIMAL', 'FEASIBLE'):
        final_status = 'final_schedule_' + final_draft['status'].lower()
    publication_violations = None
    if len(completed) == len(feeders) and publication:
        # Check the frozen published plan against realized feeder results and
        # actual court occupancy. This is a retrospective check, performed
        # only once every result and actual feeder duration is available.
        actual_matches = []
        for final_id, final in finals.items():
            final_players = [
                player for key in final['feeders']
                for player in feeders[key]['side_' + feeders[key]['winner']]
            ]
            actual_matches.append({
                'id': final_id, 'players': final_players,
                'duration': final['duration'],
                'earliest': max(completed[key]['end'] for key in final['feeders']) + rest,
            })
        feeder_closures = [
            {'court': item['court'], 'start': item['start'], 'end': completed[key]['end']}
            for key, item in scheduled.items()
        ]
        actual_prior = prior + [
            {'players': feeders[key]['side_a'] + feeders[key]['side_b'],
             'end': completed[key]['end']}
            for key in feeders
        ]
        observed_problem = {
            'courts': courts, 'horizon': horizon, 'rest': rest,
            'notice': publication['time'] + fixture.get('notice', 0),
            'closures': closures + feeder_closures, 'prior': actual_prior,
            'matches': actual_matches,
        }
        publication_violations = verify_schedule(observed_problem, publication['draft']['matches'])
    return {'status': final_status, 'events': events, 'publication': publication,
            'publication_violations': publication_violations, 'final_draft': final_draft}
