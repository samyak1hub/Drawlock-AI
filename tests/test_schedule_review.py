from copy import deepcopy
import pytest
from schedule_review import compare_schedules


def slot(key,start=0,end=20,court='A'):
    return dict(id=key,start=start,end=end,court=court)


def test_review_separates_end_only_changes_and_start_court_changes():
    old=[slot('a'),slot('b',30,50),slot('c',60,80),slot('d',90,110)]
    new=[slot('a',end=25),slot('b',35,55,'B'),slot('c',55,75),slot('d',90,110)]
    original=deepcopy((old,new))
    report=compare_schedules(old,new)
    assert (old,new)==original
    assert report['counts']==dict(added=0,removed=0,changed=3,unchanged=1,start_changes=2,court_changes=1,duration_changes=1,later_starts=1,earlier_starts=1)
    assert report['total_absolute_start_shift_minutes']==10
    assert report['changes'][0]['start_shift_minutes']==0
    old[0]['end']=999
    assert report['approved'][0]['end']==20


def test_new_and_removed_matches_do_not_invent_start_shifts():
    report=compare_schedules([slot('old')],[slot('new',30,50)])
    assert report['counts']['added']==report['counts']['removed']==1
    assert report['counts']['start_changes']==0
    assert all(r['start_shift_minutes'] is None for r in report['changes'])
    assert compare_schedules([],[])['changes']==[]


def test_duplicate_ids_are_rejected():
    for old,new in (([slot('a'),slot('a')],[]),([],[slot('a'),slot('a')])):
        with pytest.raises(ValueError,match='unique'):
            compare_schedules(old,new)
