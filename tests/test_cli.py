import sys

import pytest

from mapres.cli import main

MODULE = '''\
from mapres import datamap, key

@datamap.config
class Config:
    __user_config_path__ = 'config.yaml'
    __config_version__ = 2
    port: int = key('port', default=1, min=1)

@datamap
class Other:
    pass
'''


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    (tmp_path / 'cli_schema.py').write_text(MODULE)
    yield tmp_path
    sys.modules.pop('cli_schema', None)


def run(capsys, *args):
    code = main(['check', *args])
    return (code, *capsys.readouterr())


@pytest.mark.parametrize('text, args, code, message', [
    ('port: 5\nconfig-version: 2\n', [], 0, 'config.yaml is valid'),
    ('port: 5\n', [], 0, 'will be upgraded to 2'),
    ('port: 0\n', [], 1, "expected at least 1, got 0 (int) (config.yaml, line 1)"),
    ('port: [1\n', [], 1, 'config.yaml, line 1: '),
    ('prot: 5\n', [], 0, "warning: config.yaml, line 1: prot: unknown key, did you mean 'port'?"),
    ('other: 5\n', [], 0, 'other: unknown key'),
    ('other: 5\n', ['--strict'], 1, 'other: unknown key'),
])
def test_check(project, capsys, text, args, code, message):
    path = project / 'config.yaml'
    path.write_text(text)
    result, out, err = run(capsys, '--schema', 'cli_schema:Config', *args)
    assert result == code
    assert message in out + err
    assert path.read_text() == text
    assert len(list(project.glob('*.yaml*'))) == 1


@pytest.mark.parametrize('args, message', [
    (['nope.yaml', '--schema', 'cli_schema:Config'], 'nope.yaml does not exist'),
    (['--schema', 'cli_schema'], 'must look like'),
    (['--schema', 'cli_schema:Nope'], "has no 'Nope'"),
    (['--schema', 'cli_schema:Other'], 'is not a config'),
    (['--schema', 'no_such_module:Config'], 'cannot import'),
])
def test_wrong_usage(project, capsys, args, message):
    code, out, err = run(capsys, *args)
    assert code == 2
    assert message in err
    assert not (project / 'nope.yaml').exists()
