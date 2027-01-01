"""Read-only dependency, local-resource and Ollama readiness checks."""
import argparse
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def check(root=ROOT, *, probe_ollama=False, model='qwen3:8b'):
    checks=[]
    def add(name, ok, detail, feature):
        checks.append(dict(name=name,ok=bool(ok),detail=detail,feature=feature))
    add('Python',sys.version_info[:2]==(3,12),sys.version.split()[0],'dependencies')
    for line in (root/'requirements.txt').read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        package,required=line.strip().split('==')
        try:
            installed=version(package)
        except PackageNotFoundError:
            installed='missing'
        add(package,installed==required,f'{installed} (required {required})','dependencies')
    files={'matches.csv':'forecasts','timed_matches.csv':'duration retraining',
           'duration_models.joblib':'forecasts','rulebook.pdf':'rule answers',
           'historical_results.json':'interface','duration_comparison.json':'interface',
           'delay_results.json':'interface','example_schedule.json':'interface',
           'example_draw.json':'interface','example_known_draw.json':'interface',
           'example_finals_input.json':'interface','assets/dashboard.html':'interface',
           'assets/shuttle.webp':'interface','assets/court.webp':'interface'}
    for name,feature in files.items():
        path=root/name
        detail = 'missing' if not path.is_file() else ('present' if path.stat().st_size > 0 else 'empty')
        add(name, detail == 'present', detail, feature)
    if probe_ollama:
        try:
            with urlopen('http://127.0.0.1:11434/api/tags',timeout=3) as response:
                models=json.load(response)['models']
            found=any(item.get('name')==model or item.get('model')==model for item in models)
            add('Ollama model',found,'available' if found else f'{model} missing','rule answers and natural language')
        except (OSError,ValueError,KeyError,TypeError) as exc:
            add('Ollama model',False,str(exc),'rule answers and natural language')
    return {'checks':checks,'passed':sum(c['ok'] for c in checks),'total':len(checks),
            'note':'File presence and package versions only. Does not load artifacts, validate data quality or execute model inference. Ollama is untested unless --ollama is supplied.'}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--ollama',action='store_true',help='Check local server and model listing')
    parser.add_argument('--json',action='store_true',help='Print JSON')
    args=parser.parse_args()
    report=check(probe_ollama=args.ollama)
    if args.json:
        print(json.dumps(report,indent=2))
    else:
        for row in report['checks']:
            print(f"{'OK' if row['ok'] else 'MISSING/MISMATCH'}  {row['name']} — {row['detail']} [{row['feature']}]")
        print(report['note'])
    return 0 if report['passed']==report['total'] else 1


if __name__=='__main__':
    raise SystemExit(main())
