"""Start DrawLock's loopback-only local Ollama service using an existing install."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent


def configuration(root=ROOT, environ=None):
    env = dict(os.environ if environ is None else environ)
    binary = env.get('DRAWLOCK_OLLAMA_BIN') or shutil.which('ollama', path=env.get('PATH', os.defpath)) or str(root.parent / 'ollama-runtime/bin/ollama')
    executable = Path(binary).expanduser().resolve()
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError('Ollama executable unavailable. Install Ollama or set DRAWLOCK_OLLAMA_BIN to its executable path.')
    local_models = root.parent / 'ollama-models'
    if not env.get('OLLAMA_MODELS') and local_models.is_dir():
        env['OLLAMA_MODELS'] = str(local_models.resolve())
    env['OLLAMA_HOST'] = '127.0.0.1:11434'
    env['OLLAMA_NO_CLOUD'] = 'true'
    return [str(executable), 'serve'], env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Inspect launch configuration without starting a service')
    args = parser.parse_args()
    try:
        command, env = configuration()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.check:
        print(json.dumps({'command':command, 'host':env['OLLAMA_HOST'],
                          'models':env.get('OLLAMA_MODELS', 'Ollama default model directory'),
                          'cloud_disabled':env['OLLAMA_NO_CLOUD']}, indent=2))
        return 0
    # Keep the service in the foreground so the caller controls its lifecycle.
    os.execve(command[0], command, env)


if __name__ == '__main__':
    raise SystemExit(main())
