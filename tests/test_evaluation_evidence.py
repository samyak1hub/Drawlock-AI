import json
from copy import deepcopy
import pytest
from evaluation_evidence import REPORTS, summarize, load_evidence


def test_retrieval_counts_are_checked_against_cases_and_pages():
    report=dict(total=1,hit_at_1=0,hit_at_3=1,cases=[dict(expected_pages=[5],retrieved_pages=[3,5],hit_at_1=False,hit_at_3=True)])
    assert summarize(report,'retrieval')==dict(total=1,hit_at_1=0,hit_at_3=1)
    for change in ({'total':2},{'hit_at_1':True},{'hit_at_3':0}):
        with pytest.raises(ValueError):
            summarize(dict(report,**change),'retrieval')
    forged=deepcopy(report);forged['cases'][0]['hit_at_1']=True
    with pytest.raises(ValueError,match='recorded pages'):
        summarize(forged,'retrieval')


def test_fixed_decisions_and_live_attempts_keep_separate_counts():
    decisions=dict(total=1,passed=1,cases=[dict(passed=True)])
    initial=dict(total=1,passed=0,cases=[dict(passed=False,checks={'exact_quote':False})])
    assert summarize(decisions,'decisions')['passed']==1
    assert summarize(initial,'live')['passed']==0
    initial['cases'][0]['passed']=True
    with pytest.raises(ValueError,match='disagrees'):
        summarize(initial,'live')
    with pytest.raises(ValueError,match='Unknown'):
        summarize(decisions,'accuracy')


def test_missing_or_corrupt_reports_do_not_hide_valid_evidence(tmp_path):
    (tmp_path/'agent_matrix_results.json').write_text(json.dumps(dict(total=1,passed=1,cases=[dict(passed=True)])))
    (tmp_path/'rag_eval_results.json').write_text('{')
    reports,errors=load_evidence(tmp_path)
    assert set(reports)=={'LangGraph fixed decisions'}
    assert reports['LangGraph fixed decisions']['counts']==dict(total=1,passed=1)
    assert len(errors)==len(REPORTS)-1
    assert 'Rule retrieval development' in errors
