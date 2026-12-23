from typing import Optional

import pytest
from ruamel.yaml import YAML

from mapres import datamap, loadConfig


TEXT = '''\
# Shared by all servers
defaults: &defaults
  # in seconds
  timeout: 5
  labels: [a, b]
# The main server
main: *defaults
other:
  <<: *defaults
  port: 1
name: x
'''


@datamap.braces.config
class AnchorConfig:
    name: str = 'name'
    timeout: int = 'defaults.timeout'
    main_timeout: int = 'main.timeout'
    main: dict = 'main'
    other_timeout: int = 'other.timeout'
    port: int = 'other.port'
    labels: list = 'other.labels'
    extra: Optional[int] = 'other.extra'


@pytest.fixture
def path(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text(TEXT)
    return path


def load(path):
    return loadConfig(AnchorConfig, runtime_path=str(path))


def read(path):
    def plain(value):
        if isinstance(value, dict):
            return {key: plain(item) for key, item in value.items()}
        return [plain(item) for item in value] if isinstance(value, list) else value

    return plain(YAML(typ='safe').load(path.read_text()))


def test_saving_keeps_anchors_and_indentation(path):
    config = load(path)
    config.save()
    assert path.read_text() == TEXT

    config.name = 'y'
    config.port = 2
    config.addKey('other.extra', 3, comment='mine')
    config.save()
    assert path.read_text() == TEXT.replace('name: x', 'name: y').replace(
        '  port: 1\n', '  port: 2\n  # mine\n  extra: 3\n'
    )


@pytest.mark.parametrize('text', [
    'a: !tag\n  b:\n    c: 1\nname: x\n',
    'a: &a\n    b:\n        c: 1\nname: x\n',
    'a: &a {b: 1}\nd:\n    c: *a\nname: x\n',
    'a: &a # one\n  # two\n  b: 1\n# three\nc: *a\n# four\nd: *a\n# five\nname: x\n',
    'a: &a\n  # one\n  b: 1\n\n  # two\n  c: 2\nd:\n  # three\n  <<: *a\n  # four\n  c: 3\n# five\nname: x\n',
    'a: &a\n  - 1\n  # one\n  - 2\nb: *a\nname: x\n',
    'a: !tag\n- 1\n- 2\nname: x\n',
    'a:\n  b: 1\n  c: &c 5 # one\n# two\nd: 3\n# three\ne: *c\n# four\nname: x\n',
    'a: &a 1\nb: &b "two"\nc: *b\nname: x\n',
    'a:\n  - &a\n    b: 1 # one\n  - c: 2\n# two\nd: *a\nname: x\n',
    'a: !tag # one\n  b: 1\nname: x\n',
    'a: &a\n  b: 1\nc: &c # one\n  # two\n  <<: *a\n  d: 1\ne: *c\nname: x\n',
])
def test_tags_and_anchors_do_not_change_the_indentation(tmp_path, text):
    @datamap.braces.config
    class Named:
        name: str = 'name'

    path = tmp_path / 'config.yaml'
    path.write_text(text)
    config = loadConfig(Named, runtime_path=str(path))
    config.name = 'y'
    config.save()
    assert path.read_text() == text.replace('name: x', 'name: y')


@pytest.mark.parametrize('field, place', [
    ('timeout', 'defaults'), ('main_timeout', 'main'), ('other_timeout', 'other'),
])
def test_an_edit_only_changes_the_place_it_names(path, field, place):
    config = load(path)
    expected = read(path)
    expected[place]['timeout'] = 9

    setattr(config, field, 9)
    config.save()
    config.save()

    assert read(path) == expected
    fresh = load(path)
    assert [fresh.timeout, fresh.main_timeout, fresh.other_timeout].count(9) == 1
    assert '# in seconds' in path.read_text()


def test_mappings_and_lists_of_fields_are_not_shared(path):
    config = load(path)
    expected = read(path)
    config.main['timeout'] = 9
    config.labels.append('c')
    expected['main']['timeout'] = 9
    expected['other']['labels'] = ['a', 'b', 'c']

    config.save()
    assert read(path) == expected


def test_inherited_keys_can_be_removed(path):
    config = load(path)
    expected = read(path)
    del expected['other']['labels']

    assert config.removeKey('other.labels') == ['a', 'b']
    config.labels = None
    config._config_editor.field_paths.pop('labels')  # a required field cannot stay without a value
    config.save()
    assert read(path) == expected


@pytest.mark.parametrize('edit', [
    lambda config: config.removeKey('name'),
    lambda config: config.updateKey('defaults', {'timeout': 1}),
    lambda config: config.insertComment('note', after='main'),
    lambda config: config.addComment('main.timeout', 'note'),
    lambda config: config.addKey('defaults.more', 1),
    lambda config: config.insertKey('main.more', 1, before='main.timeout'),
])
def test_other_edits_do_not_reach_other_places(path, edit):
    config = load(path)
    before = read(path)
    edit(config)
    config._config_editor.field_paths.clear()
    config.save()

    after = read(path)
    changed = [key for key in before if after.get(key) != before[key]]
    assert len(changed) <= 1


def test_file_that_has_every_default_stays_as_it_is(tmp_path, monkeypatch):
    package = tmp_path / 'package'
    (package / 'config').mkdir(parents=True)
    (package / 'defaults.yaml').write_text('# About a\na: 1\nb:\n  c: 2\n')
    (package / 'config' / 'schema.py').write_text(
        'from mapres import datamap\n'
        '@datamap.braces.config\n'
        'class Config:\n'
        "    __default_config_path__ = 'defaults.yaml'\n"
        "    a: int = 'a'\n"
        "    c: int = 'b.c'\n"
    )
    monkeypatch.syspath_prepend(str(package / 'config'))
    from schema import Config

    path = tmp_path / 'config.yaml'
    path.write_text('b: &b\n  c: 3\na: 1\nd: *b\n')
    config = loadConfig(Config, runtime_path=str(path))
    config.a = 5
    config.save()
    assert path.read_text() == 'b: &b\n  c: 3\na: 5\nd: *b\n'

    path.write_text('b:\n  x: 1\n')
    loadConfig(Config, runtime_path=str(path)).save()
    assert path.read_text() == '# About a\na: 1\nb:\n  c: 2\n  x: 1\n'

    path.write_text('b: &b\n  c: 3\nd: *b\ne:\n  <<: *b\n')
    loadConfig(Config, runtime_path=str(path)).save()
    assert path.read_text() == '# About a\na: 1\nb:\n  c: 3\nd:\n  c: 3\ne:\n  c: 3\n'


@datamap.braces.config
class FallbackConfig:
    name: str = 'server.name'
    slots: int = 'server.slots'
    tags: list = 'server.tags'

    class fallbacks:
        slots = '20'
        tags = ['a']


def test_removed_key_goes_back_to_its_fallback(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('server:\n  name: x\n  slots: 60\n  tags: [b]\n')
    config = loadConfig(FallbackConfig, runtime_path=str(path))

    assert config.removeKey('server.slots') == 60
    config.removeKey('server.tags')
    assert (config.slots, config.tags) == (20, ['a'])
    config.save()
    assert path.read_text() == 'server:\n  name: x\n'

    config.tags.append('c')
    config.slots = 30
    config.save()
    assert read(path) == {'server': {'name': 'x', 'slots': 30, 'tags': ['a', 'c']}}
    assert FallbackConfig.fallbacks.tags == ['a']
    config.slots = 20
    config.save()
    assert read(path)['server']['slots'] == 20
