from copy import deepcopy
import pytest
from draw_entry import known_draw


def row():
    return dict(id=' QF1 ', discipline='XD', round='QF', side_a=' Alex | KIM ', side_b='Tom | Eva')


def test_table_normalizes_without_mutating_rows():
    rows = [row()]
    before = deepcopy(rows)
    draw = known_draw(rows, '2026-07-12', ['A'], 60, 480)
    assert rows == before
    assert draw['matches'][0] == dict(id='QF1', discipline='XD', round='QF', side_a=['alex', 'kim'], side_b=['tom', 'eva'])


@pytest.mark.parametrize('change', [dict(id=''), dict(discipline='XX'), dict(round='QF2'), dict(side_a='Alex'), dict(side_b='Alex | Eva'), dict(side_a=None)])
def test_invalid_table_entries_are_rejected(change):
    match = row()
    match.update(change)
    with pytest.raises(ValueError):
        known_draw([match], '2026-07-12', ['A'], 60, 480)


def test_empty_and_duplicate_matches_are_rejected():
    for rows in ([], [row(), row()]):
        with pytest.raises(ValueError):
            known_draw(rows, '2026-07-12', ['A'], 60, 480)
