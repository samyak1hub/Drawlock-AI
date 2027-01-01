import json
from importlib.metadata import PackageNotFoundError
from io import BytesIO
from check_setup import check


def test_fresh_clone_reports_missing_local_resources(tmp_path,monkeypatch):
    (tmp_path/'requirements.txt').write_text('example==1.0\n')
    def missing(package):
        raise PackageNotFoundError(package)
    monkeypatch.setattr('check_setup.version',missing)
    report=check(tmp_path)
    rows={r['name']:r for r in report['checks']}
    assert not rows['example']['ok']
    assert not rows['matches.csv']['ok'] and rows['matches.csv']['feature']=='forecasts'
    assert not rows['rulebook.pdf']['ok']
    assert not rows['duration_comparison.json']['ok'] and not rows['delay_results.json']['ok']
    assert 'Ollama model' not in rows


def test_explicit_ollama_probe_checks_requested_model(tmp_path,monkeypatch):
    (tmp_path/'requirements.txt').write_text('')
    monkeypatch.setattr('check_setup.urlopen',lambda *a,**k:BytesIO(json.dumps({'models':[{'name':'qwen3:8b'}]}).encode()))
    assert next(r for r in check(tmp_path,probe_ollama=True)['checks'] if r['name']=='Ollama model')['ok']
    assert not next(r for r in check(tmp_path,probe_ollama=True,model='missing')['checks'] if r['name']=='Ollama model')['ok']
