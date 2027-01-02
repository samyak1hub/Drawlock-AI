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


def test_input_only_closure_change_is_visible_without_match_movement():
    before={'courts':['A'],'rest':10,'horizon':100,'matches':[{'id':'a','players':['x','y'],'duration':20}]}
    after=deepcopy(before);after['notice']=0
    after['closures']=[dict(court='A',start=50,end=60)]
    original=deepcopy((before,after))
    report=compare_schedules([slot('a')],[slot('a')],approved_problem=before,proposed_problem=after)
    assert report['counts']['changed']==0 and report['counts']['unchanged']==1
    assert report['problem_changes']==[dict(scope='event',id=None,field='closures',previous=[],proposed=after['closures'])]
    assert (before,after)==original
    after['closures'][0]['end']=70
    assert report['proposed_problem']['closures'][0]['end']==60


def test_problem_review_covers_participants_bounds_and_added_removed_definitions():
    from schedule_review import compare_problems
    before={'courts':['A'],'rest':10,'horizon':100,'matches':[{'id':'a','players':['x','y'],'duration':20}]}
    after=deepcopy(before)
    after['matches'][0].update(players=['new-x','new-y'],latest=80,fixed_court='A',earliest=0)
    changes=compare_problems(before,after)
    assert {row['field'] for row in changes}=={'players','latest','fixed_court'}
    assert all(row['scope']=='match' and row['id']=='a' for row in changes)
    after['matches'][0]['id']='b'
    replacements=compare_problems(before,after)
    assert {row['id'] for row in replacements}=={'a','b'}
    assert all(row['field']=='definition' for row in replacements)
    with pytest.raises(ValueError,match='both problems'):
        compare_schedules([],[],approved_problem=before)
