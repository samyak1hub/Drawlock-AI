"""Minute-based tournament scheduling using OR-Tools CP-SAT.

Times are integer minutes on one shared timeline, with half-open intervals.
"""
from itertools import combinations
from ortools.sat.python import cp_model
from verifier import verify_schedule


def _first_open_start(start, duration, closures):
    for left, right in closures:
        if start + duration <= left:
            break
        start = max(start, right)
    return start


def _direct_conflicts(problem, published, started_ids, closures_by_court):
    """Report only contradictions implied directly by the supplied bounds."""
    reasons = []
    groups = {}
    blocked = {}
    for match in problem['matches']:
        key = match['id']
        duration = match['duration']
        if key in started_ids:
            slot = published[key]
            start, court = slot['start'], slot['court']
            end = start + duration
            for closure in problem.get('closures', []):
                if (court == closure['court'] and start < closure['end']
                        and closure['start'] < end):
                    reasons.append(
                        f"Match {key} has started on court {court} and occupies minutes "
                        f"{start}–{end}. The closure at minutes {closure['start']}–{closure['end']} "
                        "overlaps it. Check the closure times or the match duration.")
        else:
            start = max(problem.get('notice', 0), match.get('earliest', 0))
            end = start + duration
            if start > match.get('latest', start):
                reasons.append(f"Match {key} cannot start before minute {start}, "
                               f"past its latest start of {match['latest']}.")
        latest = min(problem['horizon'] - duration, match.get('latest', problem['horizon']))
        fixed = start if key in started_ids else match.get('fixed_start')
        if fixed is not None:
            latest = min(latest, fixed)
            start = max(start, fixed)
        ready = start
        for record in problem.get('prior', []):
            shared = sorted(set(match['players']).intersection(record['players']))
            if shared:
                rested = record['end'] + problem['rest']
                if rested > latest and start <= latest:
                    reasons.append(
                        f"Match {key} must start by minute {latest}. After finishing at minute "
                        f"{record['end']}, {', '.join(shared)} must rest for {problem['rest']} "
                        f"minutes and can play again at minute {rested}.")
                ready = max(ready, rested)
        if key not in started_ids and ready <= latest:
            court = match.get('fixed_court')
            eligible = [court] if court is not None else problem['courts']
            first = min(_first_open_start(ready, duration, closures_by_court[c]) for c in eligible)
            if first > latest:
                location = f"court {court}" if court is not None else "any court"
                reasons.append(
                    f"Match {key} needs {duration} uninterrupted minutes. Closures prevent "
                    f"a start on {location} between minutes {ready} and {latest}.")
        if end > problem['horizon']:
            reasons.append(f"Match {key} cannot finish before minute {end}. "
                           f"The event ends at minute {problem['horizon']}.")
        if ready <= latest:
            resources = [('player', player) for player in match['players']]
            locked = published[key]['court'] if key in started_ids else match.get('fixed_court')
            if len(problem['courts']) == 1:
                locked = problem['courts'][0]
            if locked is not None:
                blocked[key] = closures_by_court[locked]
                resources.append(('court', locked))
            if len(problem['courts']) > 1:
                resources.append(('all', None))
            for resource in resources:
                groups.setdefault(resource, []).append((key, ready, latest + duration, duration))
    if not reasons:
        reasons.extend(_capacity_conflicts(groups, closures_by_court, problem['rest']))
    if not reasons:
        reason = _shared_order_conflict(groups, blocked, problem['rest'])
        if reason:
            reasons.append(reason)
    return reasons


def _shared_order_conflict(groups, blocked, rest):
    """Every pair in a clique shares a player, possibly different for each pair."""
    neighbors = {}
    by_id = {}
    for (kind, label), jobs in groups.items():
        if kind != 'player':
            continue
        if 2 <= len(jobs) <= 12 and any(blocked.get(j[0]) for j in jobs):
            if not _player_order_exists(jobs, rest, blocked):
                ids = ', '.join(j[0] for j in jobs)
                return (f"Player {label} cannot fit matches {ids} around court closures "
                        f"within their start windows with {rest} minutes of rest.")
        if len(jobs) > 32:
            return None
        for job in jobs:
            by_id[job[0]] = job
            neighbors.setdefault(job[0], set())
        for a, b in combinations(jobs, 2):
            neighbors[a[0]].add(b[0])
            neighbors[b[0]].add(a[0])
    # Bound the additional diagnostic work on large draws.
    if len(by_id) > 32:
        return None
    seen = set()
    for a, b in combinations(by_id, 2):
        if b not in neighbors[a]:
            continue
        clique = [a, b]
        for c in sorted(neighbors[a] & neighbors[b]):
            if all(c in neighbors[x] for x in clique):
                clique.append(c)
                if len(clique) == 12:
                    break
        key = frozenset(clique)
        if len(key) < 3 or key in seen:
            continue
        seen.add(key)
        if not _player_order_exists([by_id[x] for x in clique], rest, blocked):
            return (f"Every pair of matches in {', '.join(clique)} shares a player. "
                    f"No order fits their start windows and assigned court availability "
                    f"with {rest} minutes of rest.")
        if len(seen) >= 64:
            break
    return None


def _open_lengths(left, right, closures):
    """Yield continuous gaps inside the window using sorted, merged closures."""
    cursor = left
    for start, end in closures:
        if start >= right:
            break
        if start > cursor:
            yield start - cursor
        cursor = max(cursor, end)
    if cursor < right:
        yield right - cursor


def _capacity_conflicts(groups, closures_by_court, rest):
    """Compare mandatory work with an upper bound on available minutes."""
    for (kind, label), jobs in groups.items():
        if len(jobs) < 2:
            continue
        reason = _window_conflict(kind, label, jobs, closures_by_court, rest)
        if not reason:
            # A flexible match can hide a bottleneck inside the full event.
            for subset in _deadline_groups(jobs):
                reason = _window_conflict(kind, label, subset, closures_by_court, rest)
                if reason:
                    break
        if not reason and kind == 'player' and len(jobs) <= 12:
            if not _player_order_exists(jobs, rest):
                windows = ', '.join(f"{key} ({ready}–{end - duration})"
                                    for key, ready, end, duration in jobs)
                reason = (f"Player {label} cannot play these matches in any order with "
                          f"{rest} minutes of rest. Review the allowed start windows "
                          f"in minutes for {windows}.")
        if reason:
            yield reason


def _player_order_exists(jobs, rest, blocked=None):
    """Keep the earliest reachable finish for each subset of mutually conflicting matches."""
    # An earlier finish never reduces the options for the next match.
    finish = {0: -rest}
    full = (1 << len(jobs)) - 1
    for mask in range(full):
        if mask not in finish:
            continue
        for index, (key, ready, deadline, duration) in enumerate(jobs):
            bit = 1 << index
            if mask & bit:
                continue
            start = max(ready, finish[mask] + rest)
            if blocked:
                start = _first_open_start(start, duration, blocked.get(key, ()))
            end = start + duration
            if end <= deadline:
                target = mask | bit
                finish[target] = min(end, finish.get(target, end))
    return full in finish


def _deadline_groups(jobs):
    """Inspect contained matches, limiting extra work after an infeasible solve."""
    ordered = sorted(jobs, key=lambda job: job[2])
    remaining = 256
    for left in sorted({job[1] for job in jobs}, reverse=True):
        inside = []
        touches_left = False
        added = False
        for i, job in enumerate(ordered):
            if job[1] >= left:
                inside.append(job)
                touches_left |= job[1] == left
                added = True
            if i + 1 < len(ordered) and ordered[i + 1][2] == job[2]:
                continue
            if added and touches_left and 2 <= len(inside) < len(jobs):
                yield inside.copy()
                remaining -= 1
                if not remaining:
                    return
            added = False


def _window_conflict(kind, label, jobs, closures_by_court, rest):
    left = min(job[1] for job in jobs)
    right = max(job[2] for job in jobs)
    needed = sum(job[3] for job in jobs)
    if kind == 'player':
        needed += rest * (len(jobs) - 1)
        available = right - left
        subject = f"Player {label} needs {needed} minutes including required rest"
    else:
        courts = [label] if kind == 'court' else closures_by_court
        gaps = [gap for court in courts
                for gap in _open_lengths(left, right, closures_by_court[court])]
        available = sum(gaps)
        location = f"on court {label}" if kind == 'court' else "across all courts"
        if needed <= available:
            # Even ignoring individual start windows, each qualifying match
            # consumes at least one whole duration block in a single gap.
            for duration in sorted({job[3] for job in jobs}, reverse=True):
                ids = [job[0] for job in jobs if job[3] >= duration]
                capacity = sum(gap // duration for gap in gaps)
                if len(ids) > capacity:
                    return (f"Matches {', '.join(ids)} each need at least {duration} "
                           f"uninterrupted minutes. Between minutes {left} and {right}, "
                           f"at most {capacity} of these {len(ids)} matches fit {location}.")
            return None
        subject = f"These matches need {needed} court minutes {location}"
    if needed > available:
        ids = ', '.join(job[0] for job in jobs)
        return (f"Matches {ids}. {subject}, but only {available} are available "
               f"between minutes {left} and {right}.")


def schedule(problem, *, time_limit_seconds=10, published_schedule=None, started_ids=()):
    """Schedule known participants with player rest and court restrictions.

    Matches require id, players and duration. Optional fields are earliest,
    latest (latest start), fixed_court, fixed_start, and predecessors.
    Closures have court/start/end. Prior matches have players/end.
    """
    return _solve(problem, time_limit_seconds, published_schedule, started_ids, False)


def _solve(problem, time_limit_seconds, published_schedule, started_ids, diagnostic):
    if not isinstance(time_limit_seconds, (int, float)) or not 0 < time_limit_seconds < float('inf'):
        raise ValueError('time_limit_seconds must be positive and finite')

    def integer(value, name, minimum=0):
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise ValueError(f'{name} must be an integer >= {minimum}')
        return value

    courts = problem.get('courts')
    matches = problem.get('matches')
    if not isinstance(courts, list) or not courts or any(not isinstance(c, str) or not c for c in courts) or len(set(courts)) != len(courts):
        raise ValueError('courts must be unique nonempty strings')
    if not isinstance(matches, list):
        raise ValueError('matches must be a list')
    horizon = integer(problem.get('horizon'), 'horizon', 1)
    rest = integer(problem.get('rest'), 'rest')
    notice = integer(problem.get('notice', 0), 'notice')
    ids = []
    for match in matches:
        match_id = match.get('id')
        if not isinstance(match_id, str) or not match_id or match_id in ids:
            raise ValueError('match IDs must be unique nonempty strings')
        ids.append(match_id)
        players = match.get('players')
        if not isinstance(players, list) or not players or any(not isinstance(p, str) or not p for p in players) or len(set(players)) != len(players):
            raise ValueError(f'{match_id} requires unique nonempty player IDs')
        integer(match.get('duration'), f'{match_id}.duration', 1)
        integer(match.get('earliest', 0), f'{match_id}.earliest')
        integer(match.get('latest', horizon), f'{match_id}.latest')
        if match.get('fixed_court') is not None and match['fixed_court'] not in courts:
            raise ValueError(f'{match_id} has an unknown fixed court')
        if match.get('fixed_start') is not None:
            integer(match['fixed_start'], f'{match_id}.fixed_start')
    if published_schedule is None:
        published_schedule = []
    if not isinstance(published_schedule, list):
        raise ValueError('published_schedule must be a list')
    if not isinstance(started_ids, (list, tuple, set)) or any(not isinstance(i, str) for i in started_ids) or len(set(started_ids)) != len(started_ids):
        raise ValueError('started_ids must contain unique match IDs')
    published = {}
    for entry in published_schedule:
        if not isinstance(entry, dict) or entry.get('id') not in ids or entry['id'] in published:
            raise ValueError('published entries must have unique active match IDs')
        if entry.get('court') not in courts:
            raise ValueError('published entry has unknown court')
        integer(entry.get('start'), 'published.start')
        integer(entry.get('end'), 'published.end')
        published[entry['id']] = entry
    if not set(started_ids) <= set(published):
        raise ValueError('every started match needs a published entry')
    for match in matches:
        predecessors = match.get('predecessors', [])
        if not isinstance(predecessors, list) or any(not isinstance(p, str) or p not in ids or p == match['id'] for p in predecessors) or len(set(predecessors)) != len(predecessors):
            raise ValueError(f"{match['id']} has invalid predecessors")

    closures = problem.get('closures', [])
    prior = problem.get('prior', [])
    if not isinstance(closures, list) or not isinstance(prior, list):
        raise ValueError('closures and prior must be lists')
    for closure in closures:
        if closure.get('court') not in courts:
            raise ValueError('closure has an unknown court')
        start = integer(closure.get('start'), 'closure.start')
        end = integer(closure.get('end'), 'closure.end')
        if start >= end or end > horizon:
            raise ValueError('closure must have start < end <= horizon')
    for record in prior:
        players = record.get('players')
        if not isinstance(players, list) or not players or any(not isinstance(p, str) or not p for p in players) or len(set(players)) != len(players):
            raise ValueError('prior must contain unique nonempty player IDs')
        integer(record.get('end'), 'prior.end', -horizon)

    model = cp_model.CpModel()
    starts, ends, assignments = {}, {}, {}
    court_intervals = {court: [] for court in courts}
    closures_by_court = {}
    # Union overlapping closures so they do not conflict with each other.
    for court in courts:
        blocked = sorted((c['start'], c['end']) for c in closures if c['court'] == court)
        merged = []
        for start, end in blocked:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        closures_by_court[court] = merged
        for index, (start, end) in enumerate(merged):
            court_intervals[court].append(model.new_fixed_size_interval_var(
                start, end - start, f'closure_{court}_{index}'))

    extensions = {}
    for match in matches:
        key = match['id']
        duration = match['duration']
        starts[key] = model.new_int_var(0, horizon, f'start_{key}')
        ends[key] = model.new_int_var(0, horizon, f'end_{key}')
        model.add(ends[key] == starts[key] + duration)
        model.add(starts[key] >= max(0 if key in started_ids else notice, match.get('earliest', 0)))
        latest = match.get('latest', horizon)
        if diagnostic and latest < horizon and key not in started_ids and match.get('fixed_start') is None:
            extensions[key] = model.new_int_var(0, horizon - latest, f'extension_{key}')
            model.add(starts[key] <= latest + extensions[key])
        else:
            model.add(starts[key] <= latest)
        if match.get('fixed_start') is not None:
            model.add(starts[key] == match['fixed_start'])
        if key in started_ids:
            model.add(starts[key] == published[key]['start'])
        choices = []
        for court in courts:
            chosen = model.new_bool_var(f'assigned_{key}_{court}')
            assignments[key, court] = chosen
            choices.append(chosen)
            court_intervals[court].append(model.new_optional_interval_var(
                starts[key], duration, ends[key], chosen, f'interval_{key}_{court}'))
        model.add_exactly_one(choices)
        if match.get('fixed_court') is not None:
            model.add(assignments[key, match['fixed_court']] == 1)
        if key in started_ids:
            model.add(assignments[key, published[key]['court']] == 1)
        for record in prior:
            if set(match['players']) & set(record['players']):
                model.add(starts[key] >= record['end'] + rest)

    for intervals in court_intervals.values():
        model.add_no_overlap(intervals)
    for match in matches:
        for previous in match.get('predecessors', []):
            model.add(starts[match['id']] >= ends[previous])
    for left, right in combinations(matches, 2):
        if set(left['players']) & set(right['players']):
            before = model.new_bool_var(f"order_{left['id']}_{right['id']}")
            model.add(starts[right['id']] >= ends[left['id']] + rest).only_enforce_if(before)
            model.add(starts[left['id']] >= ends[right['id']] + rest).only_enforce_if(before.Not())

    if not matches:
        violations = verify_schedule(problem, [], started_ids=started_ids)
        if violations:
            raise RuntimeError(f'Independent schedule verification failed: {violations}')
        return {'status': 'OPTIMAL', 'matches': [], 'makespan': 0}
    makespan = model.new_int_var(0, horizon, 'makespan')
    model.add_max_equality(makespan, list(ends.values()))
    changes = []
    for key, entry in published.items():
        same_start = model.new_bool_var(f'same_start_{key}')
        model.add(starts[key] == entry['start']).only_enforce_if(same_start)
        model.add(starts[key] != entry['start']).only_enforce_if(same_start.Not())
        same_end = model.new_bool_var(f'same_end_{key}')
        model.add(ends[key] == entry['end']).only_enforce_if(same_end)
        model.add(ends[key] != entry['end']).only_enforce_if(same_end.Not())
        same_court = assignments[key, entry['court']]
        changed = model.new_bool_var(f'changed_{key}')
        model.add_bool_or([same_start, changed])
        model.add_bool_or([same_end, changed])
        model.add_bool_or([same_court, changed])
        model.add_bool_or([same_start.Not(), same_end.Not(), same_court.Not(), changed.Not()])
        changes.append(changed)
    # A single extra changed match outweighs any possible makespan reduction.
    model.minimize(sum(extensions.values()) if diagnostic else sum(changes) * (horizon + 1) + makespan)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    label = solver.status_name(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result = {'status': label, 'matches': [], 'makespan': None}
        if status == cp_model.INFEASIBLE and not diagnostic:
            reasons = _direct_conflicts(problem, published, started_ids, closures_by_court)
            if reasons:
                result['conflicts'] = reasons
            elif any('latest' in m for m in matches):
                alternative = _solve(problem, min(0.5, time_limit_seconds), published_schedule,
                                     started_ids, True)
                edits = alternative.get('deadline_option')
                if edits:
                    result['deadline_option'] = edits
                    details = ', '.join(f"{key} from minute {old} to {new}"
                                        for key, (old, new) in edits.items())
                    result['conflicts'] = [
                        f"One verified option is to extend the latest allowed starts for {details}. "
                        "No changes have been applied."]
        return result
    result = []
    for match in matches:
        key = match['id']
        court = next(c for c in courts if solver.boolean_value(assignments[key, c]))
        result.append({'id': key, 'court': court, 'start': solver.value(starts[key]), 'end': solver.value(ends[key])})
    result.sort(key=lambda item: (item['start'], item['court'], item['id']))
    if diagnostic:
        actual = {slot['id']: slot['start'] for slot in result}
        edits = {m['id']: [m['latest'], actual[m['id']]] for m in matches
                 if m['id'] in extensions and actual[m['id']] > m['latest']}
        adjusted = dict(problem, matches=[
            dict(m, latest=edits[m['id']][1]) if m['id'] in edits else m for m in matches])
        if verify_schedule(adjusted, result, started_ids=started_ids,
                           published_schedule=published_schedule or []):
            return {}
        return {'deadline_option': edits}
    violations = verify_schedule(problem, result, started_ids=started_ids)
    if violations:
        raise RuntimeError(f'Independent schedule verification failed: {violations}')
    result_by_id = {entry['id']: entry for entry in result}
    for key in started_ids:
        if (result_by_id[key]['start'], result_by_id[key]['court']) != (published[key]['start'], published[key]['court']):
            raise RuntimeError('Started match changed during scheduling')
    return {'status': label, 'matches': result, 'makespan': solver.value(makespan),
            'changed_matches': sum(solver.boolean_value(change) for change in changes),
            'best_bound': solver.best_objective_bound}


if __name__ == '__main__':
    import argparse
    import json

    parser = argparse.ArgumentParser(description='Schedule a tournament problem from a JSON file.')
    parser.add_argument('problem', help='Path to a problem JSON file')
    parser.add_argument('--time-limit', type=float, default=10, help='Solver time limit in seconds')
    arguments = parser.parse_args()
    with open(arguments.problem, encoding='utf-8') as source:
        instance = json.load(source)
    print(json.dumps(schedule(instance, time_limit_seconds=arguments.time_limit), indent=2))
