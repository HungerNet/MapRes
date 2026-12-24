import os
import time
from typing import Optional

import pytest

from mapres import ConfigValidationError, datamap, key, loadConfig


def total(file):
    file.addKey('server.slots.total', file.removeKey('slots') + file.get('extra', 0))


@datamap.config
class Config:
    __config_version__ = 3
    __migrations__ = {2: {'motd': 'server.motd', 'never': 'there'}, 3: total}
    motd: Optional[str] = 'server.motd'
    slots: int = key('server.slots.total', min=1)


OLD = '''\
# Settings

# Shown in the list
motd: "Hello"  # short
slots: 20
'''


@pytest.fixture
def path(tmp_path):
    return tmp_path / 'config.yaml'


def load(path, schema=Config):
    return loadConfig(schema, runtime_path=str(path))


def edit(path, text):
    path.write_text(text, encoding='utf-8')
    return loadConfig(Config, runtime_path=str(path))


def test_old_files_are_upgraded(path):
    config = edit(path, OLD)
    assert (config.motd, config.slots, config.raw.get('config-version')) == ('Hello', 20, 3)
    text = path.read_text()
    assert text.startswith('# Settings\n')
    assert '  # Shown in the list\n  motd: "Hello"  # short\n' in text
    assert (path.parent / 'config.yaml.v1.bak').read_text() == OLD

    load(path)
    assert path.read_text() == text
    assert len(os.listdir(path.parent)) == 2


def test_steps_that_were_done_are_skipped(path):
    config = edit(path, 'config-version: 2\nmotd: keep\nslots: 1\nextra: 2\n')
    assert config.slots == 3
    assert config.raw.get('motd') == 'keep'


def test_nothing_is_written_if_the_result_is_invalid(path):
    text = 'motd: x\nslots: 0\n'
    with pytest.raises(ConfigValidationError, match='server.slots.total'):
        edit(path, text)
    assert path.read_text() == text
    assert os.listdir(path.parent) == ['config.yaml']


@pytest.mark.parametrize('version, message', [('9', 'only knows versions up to 3'), ('x', 'a version number')])
def test_wrong_versions(path, version, message):
    with pytest.raises(ConfigValidationError, match=message):
        edit(path, f'config-version: {version}\n')


def test_new_files_get_the_current_version(path):
    @datamap.config
    class New:
        __config_version__ = 4
        __version_key__ = 'meta.version'
        a: Optional[int] = 'a'

    assert load(path, New).raw.get('meta.version') == 4
    assert 'version: 4' in path.read_text()
    assert os.listdir(path.parent) == ['config.yaml']


# moveKey
@datamap.config
class Empty:
    pass


@pytest.mark.parametrize('text, old, new, expected', [
    # the comment above the first key of the file
    ('# File\n\n# About a\na: 1 # one\nb: 2\n', 'a', 'c.a', '# File\n\nb: 2\nc:\n  # About a\n  a: 1 # one\n'),
    ('# About a\na: 1\n# Next\nb: 2\n', 'a', 'z', '# About a\nz: 1\n# Next\nb: 2\n'),
    # sections take the comments inside along
    ('a:\n  b: # x\n    # y\n    c: 1\n  # z\n  d: 2\n', 'a.b', 'b', 'a:\n  # z\n  d: 2\nb: # x\n  # y\n  c: 1\n'),
    ('l: # x\n  # y\n  - 1\n# z\nm:\n', 'l', 'm.l', '# z\nm:\n  l: # x\n    # y\n    - 1\n'),
    # the footer stays at the end
    ('a: 1\n# foot\n', 'a', 'b.c', 'b:\n  c: 1\n# foot\n'),
])
def test_move_key(path, text, old, new, expected):
    path.write_text(text)
    config = load(path, Empty)
    config.moveKey(old, new)
    config.save()
    assert path.read_text() == expected
    assert config.hasKey(new) and not config.hasKey(old)


@pytest.mark.parametrize('old, new, error', [
    ('nope', 'x', KeyError), ('a', 'b', KeyError), ('a', 'b.c', KeyError), ('s', 's.t', ValueError),
])
def test_move_key_refuses(path, old, new, error):
    path.write_text('a: 1\nb: 2\ns:\n  x: 1\n')
    with pytest.raises(error):
        load(path, Empty).moveKey(old, new)


def test_add_key_creates_missing_sections(path):
    path.write_text('a: 1\nb:\n')
    config = load(path, Empty)
    assert config.addKey('x.y.z', 5, comment='New') == 5
    config.addKey('b.c', 6)
    config.save()
    assert path.read_text() == 'a: 1\nb:\n  c: 6\n# New\nx:\n  y:\n    z: 5\n'
    with pytest.raises(KeyError):
        config.addKey('a.b', 1)


# watch()
@datamap.config
class Watched:
    value: int = 'value'


def wait_for(condition):
    end = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < end, 'nothing happened'
        time.sleep(0.01)


def test_watch(path):
    path.write_text('value: 1\n')
    config = load(path, Watched)
    changes, errors = [], []
    with config.watch(lambda config: changes.append(config.value), errors.append, interval=0.02):
        config.value = 2
        config.save()                       # an own change
        path.write_text('value: x\n')
        wait_for(lambda: errors)
        assert config.value == 2
        path.write_text('value: 3\n')
        wait_for(lambda: changes)
        assert config.value == 3
    path.write_text('value: 4\n')
    time.sleep(0.1)
    assert changes == [3]
    assert len(errors) == 1 and isinstance(errors[0], ConfigValidationError)


def test_watch_survives_a_failing_callback(path, caplog):
    path.write_text('value: 1\n')
    config = load(path, Watched)

    def fail(config):
        raise RuntimeError('oops')

    with config.watch(fail, interval=0.02):
        path.write_text('value: 2\n')
        wait_for(lambda: 'oops' in caplog.text)
        path.write_text('value: x\n')
        wait_for(lambda: 'not reloaded' in caplog.text)
        path.write_text('value: 3\n')
        wait_for(lambda: config.value == 3)


def test_watch_needs_a_loaded_config():
    with pytest.raises(TypeError):
        Watched().watch()
