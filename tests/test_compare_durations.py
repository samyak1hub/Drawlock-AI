from copy import deepcopy
import pandas as pd
import pytest
from compare_durations import compare


def data():
    return pd.DataFrame([
        dict(date='2021-01-01',split='train',discipline='MS',round='QF',elo_gap=0,duration_minutes=20,edition='old'),
        dict(date='2021-01-02',split='train',discipline='MS',round='Final',elo_gap=0,duration_minutes=40,edition='old'),
        dict(date='2025-01-01',split='test',discipline='MS',round='QF',elo_gap=0,duration_minutes=25,edition='new-a'),
        dict(date='2025-02-01',split='test',discipline='MS',round='SF',elo_gap=0,duration_minutes=50,edition='new-b')], index=[9,4,7,2])


def predict(rows):
    assert list(rows) == ['discipline','round','elo_gap']
    return pd.DataFrame({'p50_minutes':[25.,45.], 'p80_minutes':[30.,50.]}, index=rows.index)


def test_baselines_are_training_only_with_fallback_and_edition_counts():
    source = data()
    original = deepcopy(source)
    report = compare(source, predict)
    pd.testing.assert_frame_equal(source, original)
    assert report['discipline_round_fallback_matches'] == 1
    assert report['overall']['model']['mae_minutes'] == 2.5
    assert report['overall']['discipline_round']['mae_minutes'] == 12.5
    assert report['overall']['discipline_round']['mean_allowance_minutes'] == 28
    assert report['overall']['discipline_round_plus_two']['mean_allowance_minutes'] == 30
    assert sum(x['matches'] for x in report['editions'].values()) == 2
    changed = source.copy()
    changed.loc[7,'duration_minutes'] = 250
    assert compare(changed,predict)['overall']['discipline_round']['mean_allowance_minutes'] == 28


def test_rejects_overlap_missing_partitions_and_bad_predictions():
    source = data()
    source.loc[9,'date'] = '2025-01-01'
    with pytest.raises(ValueError,match='precede'):
        compare(source,predict)
    with pytest.raises(ValueError,match='Nonempty'):
        compare(data().iloc[:2],predict)
    with pytest.raises(ValueError,match='indexes'):
        compare(data(),lambda x: predict(x).reset_index(drop=True))


def test_invalid_observations_and_crossing_quantiles_are_rejected():
    source = data()
    source.loc[7,'duration_minutes'] = -1
    with pytest.raises(ValueError,match='positive'):
        compare(source,predict)
    def crossed(rows):
        result = predict(rows)
        result['p80_minutes'] = 0
        return result
    with pytest.raises(ValueError,match='Invalid duration'):
        compare(data(),crossed)


def test_excluding_an_edition_removes_its_outcomes_from_scoring():
    source = data()
    original = compare(source, predict)['leave_one_edition_out']
    assert original['new-a']['retained_matches'] == 1
    delta = original['new-a']['model_minus_baseline']['discipline_round']
    assert delta['mae_minutes'] == -15
    assert delta['p80_pinball'] == pytest.approx(-11.2)
    source.loc[7, 'duration_minutes'] = 300
    changed = compare(source, predict)['leave_one_edition_out']
    assert changed['new-a'] == original['new-a']
    assert changed['new-b'] != original['new-b']
    source.loc[7, 'edition'] = 'new-b'
    assert compare(source, predict)['leave_one_edition_out'] == {}
