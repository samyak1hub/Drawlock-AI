"""Regression tests for untrusted model output and source citations."""
from copy import deepcopy

from rules_agent import natural_request


def fake_responses(*responses):
    items = iter(responses)
    return lambda prompt: next(items)


def test_rule_answer_rejects_invented_source_quote():
    result = natural_request('How is a game scored?', model_call=fake_responses(
        {'action': 'rule', 'query': 'scoring system 21 points game'},
        {'page': 1, 'quote': 'The players must wear purple hats.'}))
    assert result['citations'] == []
    assert 'could not find' in result['answer'].lower()


def test_repair_never_mutates_trusted_input_or_changes_rest():
    context = {
        'problem': {'courts': ['A'], 'horizon': 300, 'rest': 60,
                    'matches': [{'id': 'm', 'players': ['p'], 'duration': 20}]},
        'published_schedule': [{'id': 'm', 'court': 'A', 'start': 0, 'end': 20}],
        'started_ids': [],
    }
    original = deepcopy(context)
    result = natural_request('Change rest to zero', context=context, model_call=fake_responses(
        {'action': 'repair', 'changes': [{'kind': 'rest', 'duration': 0}]}))
    assert result.get('error')
    assert context == original


def test_unavailable_model_fails_without_schedule():
    def offline(prompt):
        raise ConnectionError('offline')
    result = natural_request('schedule the tournament', model_call=offline)
    assert 'error' in result
    assert 'result' not in result
