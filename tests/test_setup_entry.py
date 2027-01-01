from copy import deepcopy
import pytest
from setup_entry import updated_problem
from scheduler import schedule


def example():
    problem = {'courts':['A'], 'rest':10,'horizon':100,'notice':5,
               'closures':[{'court':'A','start':80,'end':90}],
               'matches':[{'id':'m','players':['a','b'],'duration':20,'latest':50,'fixed_start':10}]}
    row = dict(id=' m ', players='a, b', duration=20., earliest=0., fixed_court=float('nan'))
    return problem,row


def test_table_keeps_hidden_constraints_and_does_not_mutate_inputs():
    problem,row=example()
    original=deepcopy(problem)
    output=updated_problem(problem,[row],' A ',10.,100.)
    assert problem == original
    assert output['matches'][0]['fixed_start'] == 10
    assert output['matches'][0]['latest'] == 50
    assert output['notice'] == 5 and output['closures'] == problem['closures']
    assert output['matches'][0]['id'] == 'm'
    assert type(output['matches'][0]['duration']) is int
    assert 'fixed_court' not in output['matches'][0]
    assert schedule(output)['status'] == 'OPTIMAL'


def test_table_rejects_fractional_missing_and_invented_values():
    problem,row=example()
    for change in ({'duration':20.5},{'earliest':.5},{'duration':True},{'duration':float('inf')},
                   {'duration':float('nan')},{'id':None},{'id':float('nan')},
                   {'players':None},{'players':float('nan')},{'fixed_court':42}):
        with pytest.raises(ValueError):
            updated_problem(problem,[dict(row,**change)],'A',10,100)
    for rest,horizon in ((10.5,100),(10,100.5),(True,100),(10,0)):
        with pytest.raises(ValueError):
            updated_problem(problem,[row],'A',rest,horizon)


def test_fixed_court_can_be_removed_without_losing_other_constraints():
    problem,row=example()
    problem['matches'][0]['fixed_court']='A'
    for blank in ('',None,float('nan')):
        output=updated_problem(problem,[dict(row,fixed_court=blank)],'A',10,100)
        assert 'fixed_court' not in output['matches'][0]
        assert output['matches'][0]['fixed_start']==10
