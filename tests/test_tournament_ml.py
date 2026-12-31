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
