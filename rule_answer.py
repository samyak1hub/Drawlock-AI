"""Validate rule-answer display fields without claiming semantic correctness."""
from urllib.parse import urlsplit


def prepare_answer(response):
    if not isinstance(response, dict):
        raise ValueError('Invalid rule answer')
    answer = response.get('answer') or response.get('question')
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError('Assistant did not provide answer text')
    citations = response.get('citations', [])
    if not isinstance(citations, list):
        raise ValueError('Rule citations must be a list')
    cleaned = []
    for source in citations:
        if not isinstance(source, dict):
            raise ValueError('Invalid rule citation')
        title, page, url = source.get('title'), source.get('page'), source.get('url')
        if not isinstance(title, str) or not title.strip() or type(page) is not int or page < 1:
            raise ValueError('Rule citations require a title and positive page number')
        if not isinstance(url, str) or any(ord(c) < 32 or ord(c) == 127 for c in url) or '\\' in url:
            raise ValueError('Invalid rule source URL')
        parsed = urlsplit(url)
        if parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError('Rule sources require an HTTP or HTTPS URL without credentials')
        citation = dict(title=title.strip(), page=page, url=url)
        if 'quote' in source:
            if not isinstance(source['quote'], str):
                raise ValueError('Rule quote must be text')
            citation['quote'] = source['quote']
        cleaned.append(citation)
    return dict(answer=answer.strip(), citations=cleaned,
                note='Display fields are validated here. The rule agent separately checks quoted text against its retrieved source page. Neither check alone establishes that the passage answers the question or supplies tournament-specific scheduling policy.')
