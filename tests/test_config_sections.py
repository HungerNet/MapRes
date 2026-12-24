from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pytest

from mapres import ConfigValidationError, MapResolver, datamap, key, loadConfig


@dataclass
class Limits:
    slots: int = key('max-players', default=20, min=1)


@dataclass
class Server:
    host: str
    port: int = 25565
    limits: Optional[Limits] = None
    note: Optional[str] = None
    tags: List[str] = field(default_factory=list)


@datamap.braces.config
class Network:
    servers: List[Server] = key('servers', default=[])
    named: Dict[str, Server] = key('named', default={})
    lobby: Optional[Server] = 'lobby'


TEXT = '''\
# Header
servers:  # all of them
  # Frankfurt
  - host: eu  # main
    port: 0x10
    custom: 1  # no field
    limits:
      # how many
      max-players: 5

  # New York
  - host: us
# The lobby
lobby:
  host: lobby
# Footer
'''


@pytest.fixture
def path(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text(TEXT, encoding='utf-8')
    return path


def load(path):
    return loadConfig(Network, runtime_path=str(path))


def test_sections_become_objects(path):
    config = load(path)
    assert config.servers == [Server('eu', 16, Limits(5)), Server('us')]
    assert config.lobby.host == 'lobby'
    config.save()
    assert path.read_text(encoding='utf-8') == TEXT

    resolver = MapResolver()
    resolver.layers.add_layer(config)
    assert resolver.res('{{servers.0.host}} {{lobby.port}}') == 'eu 25565'


def test_problems_name_the_entry(path):
    path.write_text('servers:\n  - host: a\n    port: x\n  - port: 5\n    limits: {max-players: 0}\nlobby: 5\n')
    with pytest.raises(ConfigValidationError) as info:
        load(path)
    assert {(problem.path, problem.line) for problem in info.value.problems} == {
        ('servers[0].port', 3), ('servers[1].host', 4), ('servers[1].limits.max-players', 5), ('lobby', 6),
    }


def test_changing_a_value_keeps_everything_else(path):
    config = load(path)
    config.servers[0].limits.slots = 6
    config.servers[1].port = 1
    config.lobby.note = 'hi'
    config.save()
    assert path.read_text(encoding='utf-8') == TEXT.replace('max-players: 5', 'max-players: 6').replace(
        '- host: us\n', '- host: us\n    port: 1\n'
    ).replace('host: lobby\n', 'host: lobby\n  note: hi\n')


def test_entries_move_with_their_comments(path):
    config = load(path)
    eu, us = config.servers
    config.servers[:] = [us, Server('asia', 1), eu]
    config.save()
    text = path.read_text(encoding='utf-8')
    positions = [text.index(part) for part in (
        '# Header', '# all of them', '# New York', 'host: us', 'host: asia', '# Frankfurt', 'host: eu  # main',
        'custom: 1  # no field', '# how many', '# The lobby', '# Footer',
    )]
    assert positions == sorted(positions)
    assert load(path).servers == [us, Server('asia', 1), eu]

    # the objects still belong to the config
    eu.port = 99
    config.save()
    assert load(path).servers[2].port == 99


def test_removing_every_entry(path):
    config = load(path)
    config.servers.clear()
    config.save()
    text = path.read_text(encoding='utf-8')
    assert load(path).servers == []
    assert '# The lobby' in text and '# Footer' in text and '# Frankfurt' not in text

    config.servers.append(Server('new'))
    config.save()
    assert load(path).servers == [Server('new')]


@pytest.mark.parametrize('text', ['servers:\n# lead\n- host: a\n', 'servers: # end\n# lead\n- host: a\n'])
def test_lists_that_are_not_indented(path, text):
    path.write_text(text)
    config = load(path)
    config.servers[0].note = 'one\ntwo\n'
    config.save()
    assert path.read_text().startswith(text)
    config.servers.insert(0, Server('b'))
    config.save()
    assert load(path).servers == [Server('b'), Server('a', note='one\ntwo\n')]
    assert '# lead\n- host: a' in path.read_text()


def test_sections_in_a_dictionary(path):
    path.write_text('named:\n  a: {host: x}\n  b:\n    host: y # why\n')
    config = load(path)
    config.named['c'] = Server('z', limits=Limits(3))
    config.named['b'].port = 7
    del config.named['a']
    config.save()
    assert load(path).named == {'b': Server('y', 7), 'c': Server('z', limits=Limits(3))}
    assert '# why' in path.read_text()


def test_sections_are_checked_on_save(path):
    config = load(path)
    config.servers[1].port = 'many'
    with pytest.raises(ConfigValidationError, match=r'servers\[1\]\.port'):
        config.save()
    assert path.read_text(encoding='utf-8') == TEXT


def test_key_defaults_apply_to_objects_created_in_code():
    assert Limits().slots == 20
    with pytest.raises(TypeError):
        Server()


def test_replacing_a_plain_list_keeps_the_comments_around_it(path):
    @datamap.config
    class Tags:
        tags: List[str] = 'tags'

    path.write_text('tags: # end\n  # first\n  - a\n# footer\n')
    config = loadConfig(Tags, runtime_path=str(path))
    config.tags = ['b', 'c']
    config.save()
    assert path.read_text() == 'tags: # end\n  # first\n  - b\n  - c\n# footer\n'
