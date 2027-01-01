"""Inspect stored AI evaluation reports without pooling unlike experiments."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = {
    'Rule retrieval development': ('rag_eval_results.json', 'retrieval', 'Author-curated same-document queries. Measures page retrieval, not answer correctness.'),
    'Rule retrieval additional questions': ('rag_holdout_results.json', 'retrieval', 'Same-source questions authored after tuning. Not an independent holdout.'),
    'LangGraph fixed decisions': ('agent_matrix_results.json', 'decisions', 'Fixed model decisions test orchestration and guards, not LLM interpretation.'),
    'Ollama resumed workflow': ('live_resume_results.json', 'live', 'Fresh repeat of the original smoke prompts after restarting the local service. Repeated development cases, not new independent cases.'),
    'Ollama smoke cases': ('live_eval_results.json', 'live', 'Real local inference on a small development set.'),
    'Additional Ollama first attempts': ('live_extra_initial.json', 'live', 'Original attempts, including failures before targeted changes.'),
    'Additional Ollama latest responses': ('live_extra_results.json', 'live', 'Latest responses for the same extra cases after targeted fixes. These are not new independent cases.'),
}


def summarize(report, kind):
    if kind not in ('retrieval', 'decisions', 'live') or not isinstance(report, dict):
        raise ValueError('Unknown evaluation type or invalid report')
    cases = report.get('cases')
    if not isinstance(cases, list) or not cases or type(report.get('total')) is not int or report['total'] != len(cases):
        raise ValueError('Report total must match its nonempty case list')
    fields = ('hit_at_1', 'hit_at_3') if kind == 'retrieval' else ('passed',)
    for case in cases:
        if not isinstance(case, dict) or any(type(case.get(field)) is not bool for field in fields):
            raise ValueError('Case results must contain boolean outcome flags')
        if kind == 'retrieval':
            expected = case.get('expected_pages', [case.get('expected_page')])
            pages = case.get('retrieved_pages', case.get('pages'))
            if (not isinstance(expected, list) or not expected or not isinstance(pages, list)
                or any(type(p) is not int or p < 1 for p in expected + pages)):
                raise ValueError('Retrieval cases need valid expected and retrieved page lists')
            if case['hit_at_1'] != bool(pages and pages[0] in expected) or case['hit_at_3'] != bool(set(pages[:3]) & set(expected)):
                raise ValueError('Retrieval flags disagree with the recorded pages')
        elif 'checks' in case:
            checks = case['checks']
            if not isinstance(checks, dict) or not checks or any(type(value) is not bool for value in checks.values()) or case['passed'] != all(checks.values()):
                raise ValueError('Live-case outcome disagrees with its checks')
    counts = {field: sum(case[field] for case in cases) for field in fields}
    for field, count in counts.items():
        if type(report.get(field)) is not int or report[field] != count:
            raise ValueError('Stored totals disagree with case outcomes')
    return dict(total=len(cases), **counts)


def load_evidence(root=ROOT):
    reports, errors = {}, {}
    for name, (filename, kind, scope) in REPORTS.items():
        try:
            report = json.loads((root / filename).read_text())
            if not isinstance(report, dict):
                raise ValueError('Report must be an object')
            counts = summarize(report, kind)
            reports[name] = dict(filename=filename, kind=kind, scope=scope, counts=counts, report=report)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors[name] = str(exc)
    return reports, errors
