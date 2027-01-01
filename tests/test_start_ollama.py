from pathlib import Path
import pytest
from start_ollama import configuration


def test_launcher_uses_existing_binary_and_models_without_mutating_environment(tmp_path,monkeypatch):
    root=tmp_path/'project';root.mkdir()
    binary=tmp_path/'ollama-runtime/bin/ollama';binary.parent.mkdir(parents=True)
    binary.write_text('#!/bin/sh\nexit 0\n');binary.chmod(0o755)
    models=tmp_path/'ollama-models';models.mkdir()
    monkeypatch.setattr('start_ollama.shutil.which',lambda name, **kwargs:None)
    original={'HOME':'/unchanged/home','OLLAMA_HOST':'0.0.0.0:9999'}
    command,env=configuration(root,original)
    assert command==[str(binary),'serve']
    assert original=={'HOME':'/unchanged/home','OLLAMA_HOST':'0.0.0.0:9999'}
    assert env['HOME']=='/unchanged/home'
    assert env['OLLAMA_HOST']=='127.0.0.1:11434'
    assert env['OLLAMA_NO_CLOUD']=='true'
    assert env['OLLAMA_MODELS']==str(models)


def test_explicit_install_and_model_paths_are_preserved_or_rejected(tmp_path,monkeypatch):
    binary=tmp_path/'custom-ollama';binary.write_text('#!/bin/sh\n');binary.chmod(0o755)
    monkeypatch.setattr('start_ollama.shutil.which',lambda name, **kwargs:None)
    command,env=configuration(tmp_path,{'DRAWLOCK_OLLAMA_BIN':str(binary),'OLLAMA_MODELS':'/custom/models'})
    assert command[0]==str(binary)
    assert env['OLLAMA_MODELS']=='/custom/models'
    with pytest.raises(ValueError,match='executable unavailable'):
        configuration(tmp_path,{'DRAWLOCK_OLLAMA_BIN':str(tmp_path/'missing')})
