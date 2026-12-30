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
