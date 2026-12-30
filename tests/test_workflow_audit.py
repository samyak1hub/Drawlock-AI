"""Cross-check publication drafts and future-information boundaries."""
from workflow import simulate_event


def fixture():
    feeders = {}
    for name in ("a", "b", "c", "d"):
        feeders[name] = {
            "side_a": [name + "1"], "side_b": [name + "2"],
            "probability_a": 0.5, "planned_duration": 10 if name in "bc" else 100,
        }
    return {
        "courts": ["one", "two", "three", "four"],
        "rest": 0,
        "horizon": 300,
        "feeders": feeders,
        "finals": {
            "short": {"feeders": ["b", "c"], "duration": 30},
            "long": {"feeders": ["a", "d"], "duration": 30},
        },
    }


def test_publication_does_not_reuse_running_feeder_court():
    data = fixture()
    scenario = {key: {"winner": "a", "duration": value["planned_duration"]}
                for key, value in data["feeders"].items()}
    result = simulate_event(data, scenario, policy="bracket")
    assert result["publication"] is not None
    draft = result["publication"]["draft"]["matches"]
    time = result["publication"]["time"]
    starts = {e["feeder"]: e for e in result["events"] if e["type"] == "start"}
    finishes = {e["feeder"]: e for e in result["events"] if e["type"] == "finish"}
    for final in draft:
        for feeder, start in starts.items():
            end = finishes[feeder]["time"]
            if start["time"] <= time < end:
                assert final["court"] != start["court"] or final["start"] >= end


def test_overrun_is_not_reported_before_closure_begins():
    data = fixture()
    data["closures"] = [{"court": "one", "start": 110, "end": 120}]
    scenario = {key: {"winner": "a", "duration": value["planned_duration"]}
                for key, value in data["feeders"].items()}
    scenario["a"]["duration"] = 115
    result = simulate_event(data, scenario, policy="bracket")
    assert result["status"] == "court_closure_overrun"
    # Other feeders finish at 10 and reveal their results before the closure.
    assert any(e["type"] == "finish" and e["time"] == 10 for e in result["events"])


def test_publication_accounts_for_cross_event_player_even_if_they_lose():
    data = fixture()
    data['rest'] = 20
    data['feeders']['a']['side_a'] = ['shared']
    data['feeders']['b']['side_a'] = ['shared']
    # The same player competes in both events; the outcome of b is a loss.
    scenario = {key: {'winner': 'a', 'duration': value['planned_duration']}
                for key, value in data['feeders'].items()}
    scenario['b']['winner'] = 'b'
    result = simulate_event(data, scenario, policy='bracket')
    starts = {e['feeder']: e['time'] for e in result['events'] if e['type'] == 'start'}
    finishes = {e['feeder']: e['time'] for e in result['events'] if e['type'] == 'finish'}
    assert starts['b'] >= finishes['a'] + 20 or starts['a'] >= finishes['b'] + 20
    assert result['publication'] is not None
    published_time = result['publication']['time']
    published = {m['id']: m for m in result['publication']['draft']['matches']}
    # At publication, include the planned end of any running feeder that shared the player.
    other_end = max(finishes['b'] if finishes['b'] <= published_time else starts['b'] + data['feeders']['b']['planned_duration'],
                    finishes['a'] if finishes['a'] <= published_time else starts['a'] + data['feeders']['a']['planned_duration'])
    if published_time < finishes['b'] or scenario['a']['winner'] == 'a':
        assert published['long']['start'] >= other_end + data['rest']


def test_frozen_publication_reports_actual_duration_overrun():
    data = fixture()
    scenario = {key: {'winner': 'a', 'duration': value['planned_duration']}
                for key, value in data['feeders'].items()}
    scenario['a']['duration'] = 150
    result = simulate_event(data, scenario, policy='bracket')
    assert result['publication'] is not None
    assert result['publication_violations']
    assert any(item['code'] in {'earliest', 'prior_rest', 'court_closed'}
               for item in result['publication_violations'])
