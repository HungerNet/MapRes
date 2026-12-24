import warnings
from typing import Dict, List, Optional

import pytest

from mapres import (
    ConfigError, ConfigSyntaxError, ConfigValidationError, ConfigWarning, MapResolver, MissingKeyError,
    datamap, key, loadConfig,
)


@datamap.braces.config
class Server:
    name: str = 'server.name'
    port: int = key('server.port', default=25565, min=1, max=65535)
    tags: List[str] = key('server.tags', default=['a'], max=2)
    token: Optional[str] = key('bot.token', env='TEST_BOT_TOKEN', secret=True)


@pytest.fixture
def path(tmp_path, monkeypatch):
    monkeypatch.delenv('TEST_BOT_TOKEN', raising=False)
    return tmp_path / 'config.yaml'


def load(path, text, schema=Server):
    path.write_text(text, encoding='utf-8')
    return loadConfig(schema, runtime_path=str(path))


# errors
def test_all_problems_are_reported_with_lines(path):
    with pytest.raises(ConfigValidationError) as info:
        load(path, 'bot:\n  token: [1]\nserver:\n  port: 0\n  tags: [a, b, c]\n')
    error = info.value
    assert [(problem.path, problem.line) for problem in error.problems] == [
        ('bot.token', 2), ('server.name', 3), ('server.port', 4), ('server.tags', 5),
    ]
    assert error.path == 'bot.token'
    assert 'has 4 problems:' in str(error)
    assert 'line 4  server.port: expected 1 to 65535, got 0 (int)' in str(error)
    assert isinstance(error, ConfigError)


def test_one_problem_names_the_file_and_line(path):
    with pytest.raises(ConfigValidationError, match=r"at 'server.port'.* line 3\)$"):
        load(path, 'server:\n  name: x\n  port: many\n')


@pytest.mark.parametrize('text, line', [
    ('a: 1\nb: [1, 2\nc: 3\n', 3),
    ('a: 1\nb: [1, 2\n', 2),
    ('server:\n  name: x\n   port: 1\n', 3),
    ('a: 1\na: 2\n', 2),
    ('a: "open\nb: 1\n', 1),
    ('a:\n\tb: 1\n', 2),
])
def test_broken_yaml(path, text, line):
    with pytest.raises(ConfigSyntaxError) as info:
        load(path, text)
    assert info.value.line == line
    assert str(info.value).startswith(f'{path}, line {line}: ')
    assert path.read_text() == text


def test_a_file_that_is_not_utf8(path):
    path.write_bytes(b'name: \xff\xfe\n')
    with pytest.raises(ConfigSyntaxError, match='UTF-8'):
        loadConfig(Server, runtime_path=str(path))


@pytest.mark.parametrize('mode, count', [('suggest', 1), ('warn', 2), ('ignore', 0)])
def test_unknown_keys_warn(path, mode, count):
    @datamap.config
    class Config:
        __unknown_keys__ = mode
        port: int = key('server.port', default=1)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        load(path, 'server:\n  prot: 5\nother: 1\n', Config)
    assert [entry.category for entry in caught] == [ConfigWarning] * count
    if count:
        assert "line 2: server.prot: unknown key, did you mean 'port'?" in str(caught[0].message)
        assert caught[0].filename == __file__


def test_unknown_keys_can_be_errors(path):
    @datamap.config
    class Config:
        __unknown_keys__ = 'error'
        port: int = key('server.port', default=1)

    with pytest.raises(ConfigValidationError) as info:
        load(path, 'server:\n  prot: 5\nother: 1\n', Config)
    assert [problem.path for problem in info.value.problems] == ['server.prot', 'other']


def test_keys_inside_a_dictionary_field_are_known(path):
    @datamap.config
    class Config:
        __unknown_keys__ = 'error'
        limits: Dict[str, int] = 'limits'

    assert load(path, 'limits:\n  a: 1\n', Config).limits == {'a': 1}


# key()
def test_defaults_are_copied_and_not_written(path):
    text = 'server:\n  name: x\n'
    config = load(path, text)
    assert (config.port, config.tags, config.token) == (25565, ['a'], None)
    config.save()
    assert path.read_text() == text

    config.tags.append('b')
    config.save()
    assert loadConfig(Server, runtime_path=str(path)).tags == ['a', 'b']
    assert load(path, text).tags == ['a']


def test_limits_apply_to_changes(path):
    config = load(path, 'server:\n  name: x\n  port: 5\n')
    config.port = 70000
    with pytest.raises(ConfigValidationError, match='expected 1 to 65535'):
        config.save()
    with pytest.raises(ConfigValidationError):
        config.updateKey('server.port', 0)
    assert 'port: 5' in path.read_text()


def test_environment_variables_win_and_are_never_written(path, monkeypatch):
    monkeypatch.setenv('TEST_BOT_TOKEN', 'from-env')
    text = 'server:\n  name: x\nbot:\n  token: from-file\n'
    config = load(path, text)
    assert config.token == 'from-env'
    config.name = 'y'
    config.save()
    assert path.read_text() == text.replace('x', 'y')


def test_environment_variables_are_checked(path, monkeypatch):
    @datamap.config
    class Config:
        port: int = key('port', env='TEST_BOT_TOKEN')

    monkeypatch.setenv('TEST_BOT_TOKEN', '80')
    assert load(path, '', Config).port == 80
    monkeypatch.setenv('TEST_BOT_TOKEN', 'many')
    with pytest.raises(ConfigValidationError, match='environment variable TEST_BOT_TOKEN'):
        load(path, '', Config)
    monkeypatch.delenv('TEST_BOT_TOKEN')
    with pytest.raises(ConfigValidationError, match='or in the environment variable TEST_BOT_TOKEN'):
        load(path, '', Config)


def test_secrets_stay_hidden(path):
    config = load(path, 'server:\n  name: x\nbot:\n  token: hunter2\n')
    assert config.token == 'hunter2'
    assert 'hunter2' not in repr(config)
    resolver = MapResolver()
    resolver.layers.add_layer(config)
    for template in ('{{token}}', '{{bot.token}}'):
        with pytest.raises(MissingKeyError):
            resolver.res(template)

    @datamap.config
    class Number:
        pin: int = key('pin', secret=True)

    with pytest.raises(ConfigValidationError) as info:
        load(path, 'pin: hunter2\n', Number)
    assert 'hunter2' not in str(info.value)
