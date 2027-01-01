import json
import pandas as pd
import pytest
import historical_replay
import tournament_ml as ml


def test_automatic_draft(monkeypatch):
    history = pd.DataFrame([
        dict(date=day, discipline='MS', side_a='alex', side_b='ben', a_won=won,
             elo_gap=gap, split=split)
        for day, won, gap, split in [('2021-01-01', 1, 0, 'train'),
                                      ('2021-01-02', 0, -30, 'train'),
                                      ('2026-07-12', 1, 0, 'test')]])
    assert ml.ratings_before(history, '2021-01-02') == {('MS','alex'):1512, ('MS','ben'):1488}
    draw = json.loads((ml.ROOT / 'example_draw.json').read_text())

    def predict(inputs):
        assert set(inputs) == {'discipline', 'round', 'elo_gap'}
        return pd.DataFrame({'p50_minutes': 32.0, 'p80_minutes': 43.1}, index=inputs.index)

    monkeypatch.setattr(historical_replay, 'predict_duration', predict)
    result = ml.plan(draw, history)
    assert result == ml.plan(draw, history.iloc[:2])
    assert ('XD', 'alex') in result['cold_starts']
    assert ('MS', 'alex') not in result['cold_starts']
    assert all(m['median_duration'] == 32.0 and isinstance(m['elo_gap'], float)
               for m in result['fixture']['feeders'].values())
    draft = result['semifinal_draft']
    assert draft['status'] == 'OPTIMAL'
    assert all(m['end'] - m['start'] == 44 for m in draft['matches'])
    assert result['ranking'][0]['feeder_id'] in [m['id'] for m in draft['matches'] if not m['start']]


def test_reject_duplicate_player():
    draw = json.loads((ml.ROOT / 'example_draw.json').read_text())
    draw['semifinals']['MS'][1]['side_a'] = [' ALEX ']
    with pytest.raises(ValueError, match='Duplicate'):
        ml.prepare(draw, {}, None)


def test_known_round_forecasts_and_schedule(monkeypatch):
    from verifier import verify_schedule
    history = pd.DataFrame([
        dict(date=day, discipline='MS', side_a='alex', side_b='ben', a_won=won,
             elo_gap=gap, split='train')
        for day, won, gap in [('2021-01-01', 1, 0), ('2021-01-02', 0, -30)]])
    draw = json.loads((ml.ROOT / 'example_known_draw.json').read_text())
    def predict(inputs):
        assert inputs['round'].tolist() == ['QF', 'R16']
        return pd.DataFrame({'p50_minutes': [30, 40], 'p80_minutes': [45.1, 55.1]}, index=inputs.index)
    monkeypatch.setattr(historical_replay, 'predict_duration', predict)
    result = ml.plan_known(draw, history)
    assert [m['duration'] for m in result['semifinal_problem']['matches']] == [46, 56]
    assert not verify_schedule(result['semifinal_problem'], result['semifinal_draft']['matches'])
    assert ('XD', 'alex') in result['cold_starts']
    draw['matches'][0]['round'] = 'Unknown'
    with pytest.raises(ValueError, match='Unsupported'):
        ml.plan_known(draw, history)


def test_next_stage_ml_preserves_recorded_rest_and_court_constraints(monkeypatch):
    from copy import deepcopy
    from verifier import verify_schedule
    source = json.loads((ml.ROOT / 'example_finals_input.json').read_text())
    for target in source['fixture']['finals'].values():
        target.update(discipline='MS', round='Final')
    history = pd.DataFrame([
        dict(date=day, discipline='MS', side_a='alice', side_b='bob', a_won=won, elo_gap=gap, split='train')
        for day,won,gap in [('2021-01-01',1,0),('2021-01-02',0,-30)]])
    monkeypatch.setattr(historical_replay, 'predict_duration',
                        lambda x: pd.DataFrame({'p50_minutes':30.,'p80_minutes':45.1}, index=x.index))
    original = deepcopy(source)
    output = ml.plan_next_stage(source['problem'], source['published'], source['fixture'], source['results'], source['now'], '2026-07-12', history)
    assert source == original
    assert all(m['duration'] == 46 for m in output['problem']['matches'])
    assert len(output['problem']['prior']) == len(source['problem'].get('prior',[])) + len(source['published'])
    assert len(output['problem']['closures']) == len(source['problem'].get('closures',[])) + len(source['published'])
    assert not verify_schedule(output['problem'], output['draft']['matches'])
    assert output['forecasts']['single']['median_duration'] == 30
    assert output['cold_starts']
    monkeypatch.setattr(historical_replay, 'predict_duration',
                        lambda x: pd.DataFrame({'p50_minutes':100.,'p80_minutes':180.}, index=x.index))
    infeasible = ml.plan_next_stage(source['problem'], source['published'], source['fixture'], source['results'], source['now'], '2026-07-12', history)
    assert infeasible['draft']['status'] == 'INFEASIBLE'
    assert source == original
    with pytest.raises(ValueError, match='calibration'):
        ml.plan_next_stage(source['problem'], source['published'], source['fixture'], source['results'], source['now'], '2023-01-01', history)


def test_next_stage_ml_requires_metadata_and_confirmed_results():
    source = json.loads((ml.ROOT / 'example_finals_input.json').read_text())
    with pytest.raises(ValueError, match='discipline and round'):
        ml.plan_next_stage(source['problem'], source['published'], source['fixture'], source['results'], source['now'], '2026-07-12', None)
    for target in source['fixture']['finals'].values():
        target.update(discipline='MS', round='Final')
    with pytest.raises(ValueError, match='every feeder'):
        ml.plan_next_stage(source['problem'], source['published'], source['fixture'], {}, source['now'], '2026-07-12', None)
