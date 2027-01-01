"""Evaluate additional same-source development questions against the BWF rulebook."""
import json
from pathlib import Path
import fitz
from rules_agent import BOOK, SOURCE, focused_evidence, retrieve_rules

ROOT = Path(__file__).parent


def evaluate(cases):
    with fitz.open(BOOK) as pdf:
        pages = [page.get_text().strip() for page in pdf]
    rows=[]
    for case in cases:
        for expected in case['pages']:
            if case['anchor'].lower() not in ' '.join(pages[expected-1].lower().split()):
                raise ValueError(f"Anchor missing for {case['id']} on page {expected}")
        citations=retrieve_rules(case['question'])
        found=[item['page'] for item in citations]
        excerpts=focused_evidence(case['question'], citations)
        anchor_in_prompt=any(c['page'] in case['pages'] and case['anchor'].lower() in ' '.join(c['text'].lower().split()) for c in excerpts)
        exact=all(c['url']==SOURCE and c['text']==pages[c['page']-1] for c in citations)
        rows.append(dict(id=case['id'],question=case['question'],expected_pages=case['pages'],
                         retrieved_pages=found, hit_at_1=bool(found and found[0] in case['pages']),
                         hit_at_3=bool(set(found[:3]) & set(case['pages'])), anchor_in_prompt=anchor_in_prompt,
                         citation_integrity=exact,
                         failure_reason='expected page absent' if not set(found[:3]) & set(case['pages']) else None))
    return {'total':len(rows),'hit_at_1':sum(r['hit_at_1'] for r in rows),
            'hit_at_3':sum(r['hit_at_3'] for r in rows),
            'anchor_in_prompt':sum(r['anchor_in_prompt'] for r in rows),
            'citation_integrity':sum(r['citation_integrity'] for r in rows), 'cases':rows,
            'note':'New questions on the same source and authored by the developer after tuning. Page-level retrieval, not live answer correctness. Missing citations make integrity vacuously true; inspect retrieved pages.'}


if __name__ == '__main__':
    data=json.loads((ROOT/'rag_holdout.json').read_text())
    report=evaluate(data)
    (ROOT/'rag_holdout_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print({key:report[key] for key in ('total','hit_at_1','hit_at_3','anchor_in_prompt','citation_integrity')})
