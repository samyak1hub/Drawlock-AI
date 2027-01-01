import pytest
from result_entry import confirmed_results


def test_unrecorded_rows_are_excluded_and_whole_minutes_converted():
    rows=[{'id':'a','winner':'a','end':25.0},{'id':'b','winner':'Unrecorded','end':None}]
    assert confirmed_results(rows, ['a','b']) == {'a':{'winner':'a','end':25}}


@pytest.mark.parametrize('end',[None,True,2.5,-1,float('nan'),float('inf'),'30'])
def test_invalid_recorded_finish_is_rejected(end):
    with pytest.raises(ValueError):
        confirmed_results([{'id':'a','winner':'a','end':end}],['a'])


def test_duplicate_unknown_and_missing_ids_rejected():
    row={'id':'a','winner':'a','end':30}
    for rows,ids in [([row,row],['a']),([row],['b']),([],['a'])]:
        with pytest.raises(ValueError):
            confirmed_results(rows,ids)
