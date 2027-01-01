import pytest
from rule_answer import prepare_answer


def test_prepare_keeps_exact_quote_and_strips_display_text():
    source={'answer':' 21 points ', 'citations':[{'title':' BWF Laws ','page':5,'url':'https://example.org/rules.pdf','quote':'A game\nshall be won by 21 points.'}]}
    result=prepare_answer(source)
    assert result['answer']=='21 points'
    assert result['citations'][0]['quote']==source['citations'][0]['quote']
    assert result['citations'][0]['title']=='BWF Laws'
    assert source['citations'][0]['title']==' BWF Laws '
    assert prepare_answer({'answer':'No supported answer','citations':[]})['citations']==[]


def test_rejects_bad_citations_and_unsafe_or_malformed_links():
    citation=dict(title='BWF',page=5,url='https://example.org/rules.pdf')
    for patch in ({'page':True},{'page':0},{'title':None},{'quote':None},
                  {'url':'javascript:alert(1)'},{'url':'file:///tmp/rules.pdf'},
                  {'url':'https://user:password@example.org/rules.pdf'},
                  {'url':'https://example.org/\nother'}, {'url':'https://'}, {'url':'https://example.org\\other'}):
        with pytest.raises(ValueError):
            prepare_answer({'answer':'21 points','citations':[dict(citation,**patch)]})


def test_rejects_missing_text_and_nonlist_citations():
    for response in (None, {}, {'answer':3}, {'answer':'x','citations':None}, {'answer':'x','citations':[None]}):
        with pytest.raises(ValueError):
            prepare_answer(response)
