"""Build the next bracket stage from completed matches and actual finish times."""
from copy import deepcopy
from scheduler import schedule
from verifier import verify_schedule


def advance_stage(problem, published, fixture, results, now):
    if type(now) is not int or now < 0:
        raise ValueError('Current time must be a non-negative integer')
    feeders = fixture['feeders']
    if ('finals' in fixture) == ('next_matches' in fixture):
        raise ValueError('Provide exactly one of next_matches or finals')
    finals = fixture.get('next_matches', fixture.get('finals'))
    if not isinstance(feeders, dict) or not feeders or not isinstance(finals, dict) or not finals:
        raise ValueError('Completed feeders and next matches are required')
    if not isinstance(results, dict) or set(results) != set(feeders):
        raise ValueError('Record a result for every feeder before planning the next stage')
    definitions = {m['id']: m for m in problem['matches']}
    slots = {m['id']: m for m in published}
    if set(feeders) != set(definitions) or set(feeders) != set(slots) or len(slots) != len(published):
        raise ValueError('Approved schedule must contain exactly the forecast feeders')
    actual_problem = deepcopy(problem)
    actual_schedule, prior, blocked = [], [], []
    for match in actual_problem['matches']:
        key = match['id']
        feeder, slot, result = feeders[key], slots[key], results[key]
        if set(match['players']) != set(feeder['side_a'] + feeder['side_b']):
            raise ValueError(f'Participants changed for {key}')
        if set(result) != {'winner', 'end'} or result['winner'] not in ('a', 'b') or type(result['end']) is not int:
            raise ValueError(f'Invalid result for {key}')
        if result['end'] <= slot['start'] or result['end'] > now:
            raise ValueError(f'Invalid or future finish time for {key}')
        match['duration'] = result['end'] - slot['start']
        actual_schedule.append(dict(slot, end=result['end']))
        prior.append({'players': match['players'], 'end': result['end']})
        blocked.append({'court': slot['court'], 'start': slot['start'], 'end': result['end']})
    # Actual intervals must satisfy the same courts, player rest and closures.
    violations = verify_schedule(actual_problem, actual_schedule, started_ids=list(feeders))
    if violations:
        raise ValueError(f'Recorded matches conflict: {violations}')
    final_matches, used = [], []
    for final_id, final in finals.items():
        sources = final['feeders']
        bye_team = final.get('bye_team')
        if not isinstance(sources, list) or len(sources) not in (1, 2) or any(k not in feeders for k in sources):
            raise ValueError('Each next match needs two feeders or one feeder and a bye team')
        if len(sources) == 1:
            if (not isinstance(bye_team, list) or not 1 <= len(bye_team) <= 2
                or any(not isinstance(player, str) or not player.strip() for player in bye_team)
                or len(set(bye_team)) != len(bye_team)):
                raise ValueError('A bye team must have one or two unique players')
        elif bye_team is not None:
            raise ValueError('A bye team requires exactly one feeder')
        used.extend(sources)
        players = [p for key in sources for p in feeders[key]['side_' + results[key]['winner']]]
        if bye_team is not None:
            if len(bye_team) != len(players):
                raise ValueError('A bye team must match the feeder team size')
            players.extend(bye_team)
        if len(players) != len(set(players)):
            raise ValueError(f'Duplicate finalist in {final_id}')
        final_matches.append({'id':final_id, 'players':players, 'duration':final['duration']})
    if len(used) != len(set(used)) or set(used) != set(feeders):
        raise ValueError('Each feeder must belong to exactly one next match')
    final_problem = {'courts':deepcopy(problem['courts']), 'rest':problem['rest'],
                     'horizon':problem['horizon'], 'notice':now,
                     'closures':deepcopy(problem.get('closures', [])) + blocked,
                     'prior':deepcopy(problem.get('prior', [])) + prior, 'matches':final_matches}
    draft = schedule(final_problem)
    if draft['status'] in ('OPTIMAL','FEASIBLE') and verify_schedule(final_problem, draft['matches']):
        raise RuntimeError('Final draft failed verification')
    return {'problem':final_problem, 'draft':draft}


def preview_partial_stage(problem, published, fixture, results, now, *, running=None, repair_future=False):
    """Preview known next matches while preserving future scheduled feeders.

    Running maps feeder IDs to projected end minutes. Other unfinished feeders
    must not have started and use approved planned end times. No approval is implied.
    """
    if type(now) is not int or now < 0:
        raise ValueError('Current time must be a non-negative integer')
    if type(repair_future) is not bool:
        raise ValueError('repair_future must be a boolean')
    feeders = fixture['feeders']
    if ('finals' in fixture) == ('next_matches' in fixture):
        raise ValueError('Provide exactly one of next_matches or finals')
    next_matches = fixture.get('next_matches', fixture.get('finals'))
    if not isinstance(feeders, dict) or not feeders or not isinstance(next_matches, dict) or not next_matches:
        raise ValueError('Feeders and next matches are required')
    if not isinstance(results, dict) or not results or not set(results) < set(feeders):
        raise ValueError('Provide some, but not all, feeder results')
    if running is None:
        running = {}
    if not isinstance(running, dict) or not set(running) <= (set(feeders) - set(results)):
        raise ValueError('Running matches must be unfinished feeder IDs')
    definitions = {m['id']: m for m in problem['matches']}
    slots = {m['id']: m for m in published}
    if set(feeders) != set(definitions) or set(feeders) != set(slots) or len(slots) != len(published):
        raise ValueError('Approved schedule must contain exactly the feeders')
    actual_problem = deepcopy(problem)
    actual_schedule, prior, blocked, unfinished, running_slots, future_slots = [], [], [], [], [], []
    for match in actual_problem['matches']:
        key = match['id']
        feeder, slot = feeders[key], slots[key]
        if set(match['players']) != set(feeder['side_a'] + feeder['side_b']):
            raise ValueError(f'Participants changed for {key}')
        if key in results:
            result = results[key]
            if not isinstance(result, dict) or set(result) != {'winner','end'} or result['winner'] not in ('a','b') or type(result['end']) is not int:
                raise ValueError(f'Invalid result for {key}')
            if result['end'] <= slot['start'] or result['end'] > now:
                raise ValueError(f'Invalid or future finish time for {key}')
            match['duration'] = result['end'] - slot['start']
            actual_schedule.append(dict(slot, end=result['end']))
            prior.append({'players':match['players'], 'end':result['end']})
            blocked.append({'court':slot['court'], 'start':slot['start'], 'end':result['end']})
        else:
            if key in running:
                projected_end = running[key]
                if type(projected_end) is not int or slot['start'] > now or projected_end <= now:
                    raise ValueError(f'Invalid projected end for running feeder {key}')
                match['duration'] = projected_end - slot['start']
                adjusted_slot = dict(slot, end=projected_end)
                running_slots.append(adjusted_slot)
            elif slot['start'] < now:
                raise ValueError(f'Unfinished feeder {key} has started or is overdue; record or repair it first')
            else:
                adjusted_slot = slot
                future_slots.append(slot)
            actual_schedule.append(adjusted_slot)
            fixed = deepcopy(match)
            if key in running or not repair_future:
                fixed['fixed_start'], fixed['fixed_court'] = slot['start'], slot['court']
            completed_predecessors = [p for p in fixed.get('predecessors', []) if p in results]
            if completed_predecessors:
                fixed['earliest'] = max(fixed.get('earliest', 0), *(results[p]['end'] for p in completed_predecessors))
            fixed['predecessors'] = [p for p in fixed.get('predecessors', []) if p not in results]
            unfinished.append(fixed)
    if repair_future:
        active_ids = set(results) | set(running)
        check_problem = deepcopy(actual_problem)
        check_problem['matches'] = [m for m in check_problem['matches'] if m['id'] in active_ids]
        for match in check_problem['matches']:
            if any(p not in active_ids for p in match.get('predecessors', [])):
                raise ValueError('A started or completed match has an unfinished predecessor')
        check_schedule = [entry for entry in actual_schedule if entry['id'] in active_ids]
    else:
        check_problem, check_schedule = actual_problem, actual_schedule
    violations = verify_schedule(check_problem, check_schedule, started_ids=list(feeders))
    if violations:
        raise ValueError(f'Recorded and planned matches conflict: {violations}')
    known, deferred, used = [], [], []
    for key, target in next_matches.items():
        sources = target['feeders']
        bye = target.get('bye_team')
        if not isinstance(sources,list) or len(sources) not in (1,2) or any(k not in feeders for k in sources):
            raise ValueError('Each next match needs two feeders or one feeder and a bye team')
        if len(sources) == 1:
            if not isinstance(bye,list) or not 1 <= len(bye) <= 2 or any(not isinstance(p,str) or not p.strip() for p in bye) or len(set(bye)) != len(bye):
                raise ValueError('A bye team must have one or two unique players')
        elif bye is not None:
            raise ValueError('A bye team requires exactly one feeder')
        used.extend(sources)
        if not set(sources) <= set(results):
            deferred.append(key)
            continue
        players = [p for source in sources for p in feeders[source]['side_' + results[source]['winner']]]
        if bye is not None:
            if len(bye) != len(players):
                raise ValueError('A bye team must match the feeder team size')
            players += bye
        if len(players) != len(set(players)):
            raise ValueError(f'Duplicate participant in {key}')
        if key in definitions:
            raise ValueError(f'Next match ID conflicts with a feeder: {key}')
        known.append({'id':key,'players':players,'duration':target['duration']})
    if len(used) != len(set(used)) or set(used) != set(feeders):
        raise ValueError('Each feeder must belong to exactly one next match')
    if not known:
        raise ValueError('No next match has all required results yet')
    preview_problem = {'courts':deepcopy(problem['courts']), 'rest':problem['rest'],
        'horizon':problem['horizon'], 'notice':now,
        'closures':deepcopy(problem.get('closures',[])) + blocked,
        'prior':deepcopy(problem.get('prior',[])) + prior, 'matches':unfinished + known}
    reference = running_slots + (future_slots if repair_future else [])
    draft = schedule(preview_problem, published_schedule=reference, started_ids=list(running))
    if draft['status'] in ('OPTIMAL','FEASIBLE') and verify_schedule(preview_problem,draft['matches'], started_ids=list(running)):
        raise RuntimeError('Partial preview failed verification')
    changed = []
    if draft['status'] in ('OPTIMAL','FEASIBLE'):
        by_id = {entry['id']: entry for entry in draft['matches']}
        changed = [{'id':old['id'], 'before':old, 'after':by_id[old['id']]}
                   for old in future_slots if old != by_id[old['id']]]
    return {'problem':preview_problem,'draft':draft,'deferred':deferred,'preview_only':True,
            'repair_future':repair_future, 'changed_future':changed}


def advance_finals(problem, published, fixture, results, now):
    """Compatibility entry point for semifinal-to-final inputs."""
    return advance_stage(problem, published, fixture, results, now)


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Create the next stage draft from confirmed match results')
    parser.add_argument('input', type=argparse.FileType('r'), help='JSON with problem, published, fixture, results and now')
    args = parser.parse_args()
    source = json.load(args.input)
    print(json.dumps(advance_finals(source['problem'], source['published'], source['fixture'],
                                   source['results'], source['now']), indent=2))
