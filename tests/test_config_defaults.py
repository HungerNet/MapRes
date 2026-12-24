'''Combining the user's file with the packaged defaults, and saving next to other writers.'''
import copy
import sys
import types
from typing import Any, Dict, Optional

import pytest
from ruamel.yaml import YAML

from mapres import ConfigChangedError, MapResError, datamap, loadConfig


DEFAULTS = '''\
# Bot settings

# The server
server:
  # Display name
  name: Default
  # Port to use
  port: 25565  # TCP
  # New in v2
  region: EU

commands:
  hello: Hi there
  bye: See you
'''


@pytest.fixture
def load(tmp_path, monkeypatch):
    '''Loads a text as the user's file, with DEFAULTS as the packaged defaults.'''
    module = types.ModuleType('packaged_schema')
    module.__file__ = str(tmp_path / 'package' / 'configs' / 'schema.py')
    monkeypatch.setitem(sys.modules, 'packaged_schema', module)
    (tmp_path / 'package' / 'configs').mkdir(parents=True)

    def load(text, defaults=DEFAULTS, replace=(), **annotations):
        (tmp_path / 'package' / 'defaults.yaml').write_text(defaults)
        (tmp_path / 'config.yaml').write_text(text)
        schema = datamap.braces.config(type('Config', (), {
            '__module__': 'packaged_schema',
            '__annotations__': annotations,
            '__default_config_path__': 'defaults.yaml',
            '__replace_defaults__': replace,
            **{name: name.replace('_', '.') for name in annotations},
        }))
        return loadConfig(schema, runtime_path=str(tmp_path / 'config.yaml'))

    return load


@pytest.fixture
def path(tmp_path):
    return tmp_path / 'config.yaml'


def saved(config, path):
    config.save()
    return path.read_text()


# keys that only the defaults have

def test_new_defaults_do_not_rearrange_the_file(load, path):
    text = '''\
# my header

commands:
  bye: B
  hello: H

# mine
server:
  port: 1  # custom
  name: a
  # end of server

extra: 1
# footer
'''
    config = load(text, server_region=str)
    assert config.server_region == 'EU'
    # next to `port`, as in the defaults; comments the user removed stay removed
    expected = text.replace('# custom\n', '# custom\n  # New in v2\n  region: EU\n')
    assert saved(config, path) == expected
    assert saved(load(expected), path) == expected


def test_new_section_goes_before_the_footer(load, path):
    text = '# header\nserver:\n  name: a\n  port: 1\n  region: X\n'
    assert saved(load(text + '# footer\n'), path) == (
        text + '\ncommands:\n  hello: Hi there\n  bye: See you\n# footer\n'
    )


def test_file_header_stays_at_the_top(load, path):
    text = '# header\ncommands:\n  hello: a\n  bye: b\n'
    assert saved(load(text), path).startswith(text + '# The server\nserver:\n  # Display name\n')


def test_new_keys_fit_in_flow_mappings(load, path):
    text = saved(load('server: {name: a}\n'), path)
    assert text.startswith('server: {name: a, port: 25565, region: EU}\n')


def test_comments_do_not_become_text_of_a_new_value(load, path):
    defaults = 'a:\n  b:\n    c: 1\nd: |\n  text\n'
    text = saved(load('a:\n  b:\n  # note\n', defaults), path)
    assert YAML(typ='safe').load(text) == YAML(typ='safe').load(defaults)
    assert text.count('# note') == 1


# sections without content

@pytest.mark.parametrize('text', [
    'server:\n  # port: 1\ncommands:\n  hello: x\n  bye: y\n',
    'commands:\n  hello: x\n  bye: y\nserver:\n  # port: 1\n',
])
def test_empty_section_uses_the_defaults(load, path, text):
    config = load(text, server_name=str, server_port=int)
    assert (config.server_name, config.server_port) == ('Default', 25565)
    assert saved(config, path) == text.replace('  # port: 1\n', '''\
  # port: 1
  # Display name
  name: Default
  # Port to use
  port: 25565  # TCP
  # New in v2
  region: EU
''')


@pytest.mark.parametrize('annotation', [Optional[dict], Any])
def test_null_stays_null_where_a_field_accepts_it(load, annotation):
    assert load('server: null\n', server=annotation).server is None


# sections that are not combined

COMMANDS = {'replace': ['commands'], 'commands': Dict[str, str]}


def test_replaced_section_keeps_removed_keys_removed(load, path):
    config = load('commands:\n  hello: x\n', **COMMANDS, server_name=str)
    assert (config.commands, config.server_name) == ({'hello': 'x'}, 'Default')

    config.removeKey('commands.hello')
    assert load(saved(config, path), **COMMANDS).commands == {}


def test_replaced_section_can_be_one_path(load):
    assert load('commands:\n  hello: x\n', replace='commands', commands=dict).commands == {'hello': 'x'}


def test_replaced_section_without_content_is_empty(load, path):
    config = load('commands:\n  # hello: x\nserver:\n  name: a\n', **COMMANDS)
    assert config.commands == {}
    text = saved(config, path)
    assert '# hello: x' in text
    assert load(text, **COMMANDS).commands == {}


def test_missing_replaced_section_comes_from_the_defaults(load):
    assert load('server:\n  name: a\n', **COMMANDS).commands == {'hello': 'Hi there', 'bye': 'See you'}


# other writers

@datamap.braces.config
class Server:
    name: str = 'server.name'
    port: int = 'server.port'


SERVER = 'server:\n  name: a\n  port: 1\n'
EDITED = 'server:\n  name: a\n  port: 2  # changed by an admin\n'


@pytest.fixture
def server(path):
    path.write_text(SERVER)
    return loadConfig(Server, runtime_path=str(path))


def test_save_does_not_undo_changes_of_others(server, path):
    server.name = 'b'
    path.write_text(EDITED)
    with pytest.raises(ConfigChangedError) as caught:
        server.save()
    assert isinstance(caught.value, MapResError)
    assert caught.value.path == str(path)
    assert path.read_text() == EDITED
    assert server.name == 'b'

    server.reload()
    server.name = 'b'
    assert saved(server, path) == EDITED.replace('name: a', 'name: b')


def test_save_can_overwrite_changes_of_others(server, path):
    server.name = 'b'
    path.write_text(EDITED)
    server.save(overwrite=True)
    assert path.read_text() == SERVER.replace('name: a', 'name: b')
    server.port = 3
    server.save()
    assert 'port: 3' in path.read_text()


def test_save_without_changes_leaves_the_file_alone(server, path, monkeypatch):
    def fail_replace(source, target):
        raise AssertionError('the file was written')

    monkeypatch.setattr('mapres.configloader.os.replace', fail_replace)
    server.save()
    path.write_text(EDITED)
    server.save()
    assert path.read_text() == EDITED


def test_save_writes_a_deleted_file_again(server, path):
    path.unlink()
    assert saved(server, path) == SERVER


def test_two_objects_for_one_file_notice_each_other(server, path):
    other = copy.deepcopy(server)
    server.name = 'b'
    server.save()
    other.port = 5
    with pytest.raises(ConfigChangedError):
        other.save()
