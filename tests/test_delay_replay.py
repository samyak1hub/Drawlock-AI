import pytest

from delay_replay import simulate_delays


def test_delay_propagates_across_courts_and_early_finish_does_not_advance_start():
    problem = dict(rest=10, horizon=100, courts=["A", "B"], matches=[
        dict(id=k, players=[p], duration=10) for k, p in zip("abcd", "xyxz")])
    slots = [dict(id=k, court=c, start=t, end=t+10)
             for k, c, t in zip("abcd", "AABB", [0, 10, 20, 30])]
    result = simulate_delays(problem, slots[::-1], dict(a=15, b=5, c=10, d=10))
    assert result["late_starts"] == 3
    assert result["delay_minutes"] == 15
    assert result["actual_finish"] == 45
    early = simulate_delays(problem, slots, dict(a=5, b=5, c=5, d=10))
    assert early["actual_finish"] == 40
    slots[1]["start"] = 0
    with pytest.raises(ValueError):
        simulate_delays(problem, slots, {})


def test_stronger_baselines_use_training_rows_and_cover_identical_sessions(monkeypatch):
    import pandas as pd
    import delay_replay
    rows = [dict(date='2021-01-01',split='train',edition='old',round='QF',discipline='MS',duration_minutes=20,elo_gap=0,bwf_match_id=0,side_a='a',side_b='b'),
            dict(date='2021-01-02',split='train',edition='old',round='SF',discipline='MS',duration_minutes=40,elo_gap=0,bwf_match_id=1,side_a='c',side_b='d')]
    rows += [dict(date='2025-01-01',split='test',edition='new',round='QF',discipline='MS',duration_minutes=50,elo_gap=0,bwf_match_id=i+2,side_a=f'a{i}',side_b=f'b{i}') for i in range(4)]
    monkeypatch.setattr(delay_replay, 'predict_duration', lambda x: pd.DataFrame({'p50_minutes':25.,'p80_minutes':30.},index=x.index))
    data = pd.DataFrame(rows)
    result = delay_replay.evaluate(data)
    assert result['session_count'] == 1
    assert result['totals']['discipline_round_p80']['reserved_minutes'] == 80
    assert result['totals']['discipline_round_plus_two']['reserved_minutes'] == 88
    assert all(v['matches'] == 4 for v in result['totals'].values())
    assert result['editions']['new'] == result['totals']
    paired = result['paired_model_p80']['discipline_round_p80']
    assert sum(paired[k] for k in ('model_lower_delay_sessions','equal_delay_sessions','model_higher_delay_sessions')) == 1
    data.loc[data.split.eq('test'),'duration_minutes'] = 60
    assert delay_replay.evaluate(data)['totals']['discipline_round_p80']['reserved_minutes'] == 80


def test_replay_rejects_overlapping_periods_and_missing_partitions(monkeypatch):
    import pandas as pd
    import delay_replay
    data = pd.DataFrame([dict(date='2025-01-01',split='train'), dict(date='2025-01-01',split='test')])
    with pytest.raises(ValueError, match='precede'):
        delay_replay.evaluate(data)
    with pytest.raises(ValueError, match='Nonempty'):
        delay_replay.evaluate(data.iloc[:1])
