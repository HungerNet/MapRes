import copy
import os
from enum import Enum
from pathlib import Path
from typing import Dict, List, Literal, Optional, Union

import pytest

from mapres import ConfigValidationError, MapResolver, datamap, loadConfig


@datamap.braces.config
class Info:
    name: Optional[str] = 'info.name'


@datamap.braces.config
class Values:
    ratio: float = 'values.ratio'
    code: Union[int, str] = 'values.code'
    counts: Dict[str, int] = 'values.counts'
    tags: List[str] = 'values.tags'


VALUES = '''\
# File header

# About values
values:  # main block
  # About ratio
  ratio: 1.50  # not 1.5
  code: "0123"

  # About counts
  counts:
    # About b
    b: 2  # two
    a: 0x10
  tags: [x, 'y']
# Footer
'''

COMMENTED = '''\
info:
  name: n  # end of line
  # About enabled
  # second line
  enabled: true

  # ---- Section ----

  # About last
  last: 1
  # end of info
# About other
other: 2
'''


def load(schema, path, text):
    path.write_bytes(text.encode('utf-8'))
    return loadConfig(schema, runtime_path=str(path))


def saved(config, path):
    config.save()
    return path.read_bytes().decode('utf-8')


@pytest.fixture
def path(tmp_path):
    return tmp_path / 'config.yaml'


def test_saving_an_unmodified_config_changes_nothing(path):
    assert saved(load(Values, path, VALUES), path) == VALUES
    assert saved(load(Info, path, COMMENTED), path) == COMMENTED


def test_quoted_values_stay_strings_in_unions(path):
    assert load(Values, path, VALUES).code == '0123'


def test_non_ascii_text_survives_a_save(path):
    config = load(Info, path, 'info:\n  name: "§aHi ★"\n')
    assert config.name == '§aHi ★'
    config.updateKey('info.name', '§bBye ★')
    assert saved(config, path) == 'info:\n  name: "§bBye ★"\n'


def test_line_endings_are_preserved(path):
    assert saved(load(Info, path, 'info:\r\n  name: a\r\n'), path) == 'info:\r\n  name: a\r\n'
    assert saved(load(Info, path, 'info:\n  name: a\n'), path) == 'info:\n  name: a\n'


def test_long_values_are_not_wrapped(path):
    text = f'info:\n  name: {"word " * 40}end\n'
    assert saved(load(Info, path, text), path) == text


def test_file_with_the_wrong_top_level_type_is_rejected(path):
    with pytest.raises(ConfigValidationError, match='top level must be a mapping'):
        load(Info, path, '- a\n- b\n')
    assert path.read_text() == '- a\n- b\n'


def test_comments_can_be_removed_after_a_reload(path):
    config = load(Info, path, 'info:\n  first: 1\n  name: n\n')
    config.addComment('info.name', 'Shown to players\nin the lobby')
    config.save()

    config = loadConfig(Info, runtime_path=str(path))
    config.removeComment('info.name', 'Shown to players\nin the lobby')
    assert saved(config, path) == 'info:\n  first: 1\n  name: n\n'


def test_removing_one_comment_line_keeps_the_others(path):
    config = load(Info, path, COMMENTED)
    config.removeComment('info.enabled', 'About enabled')
    assert saved(config, path) == COMMENTED.replace('  # About enabled\n', '')


def test_removing_a_key_keeps_comments_about_other_keys(path):
    config = load(Info, path, COMMENTED)
    config.removeKey('info.name')
    config.removeKey('info.last')
    assert saved(config, path) == '''\
info:
  # About enabled
  # second line
  enabled: true

  # ---- Section ----

  # end of info
# About other
other: 2
'''


def test_inserted_keys_do_not_split_a_comment_from_its_key(path):
    config = load(Info, path, COMMENTED)
    config.insertKey('info.new', 1, before='info.enabled')
    config.addKey('info.newest', 2)
    text = saved(config, path)
    assert '  new: 1\n  # About enabled\n  # second line\n  enabled: true\n' in text
    assert '  newest: 2\n# About other\nother: 2\n' in text


def test_removing_the_only_key_of_a_block_leaves_a_loadable_file(path):
    config = load(Info, path, 'info:  # note\n  name: n\nother: 2\n')
    config.removeKey('info.name')
    assert saved(config, path) == 'info: {} # note\nother: 2\n'

    config = loadConfig(Info, runtime_path=str(path))
    config.addKey('info.name', 'back')
    config.save()
    assert loadConfig(Info, runtime_path=str(path)).name == 'back'


def test_leftover_comments_do_not_become_block_text(path):
    config = load(Info, path, 'a: |\n  text\nb:\n  # note\nc: 1\n')
    config.removeKey('b')
    assert saved(config, path) == 'a: |\n  text\n# note\nc: 1\n'


def test_editing_a_parent_updates_the_fields_inside_it(path):
    config = load(Info, path, 'info:\n  name: old\n')
    config.updateKey('info', {'name': 'new'})
    assert config.name == 'new'
    assert saved(config, path) == 'info:\n  name: new\n'

    config.removeKey('info')
    assert config.name is None
    assert 'name' not in saved(config, path)


def test_editing_inside_a_mapping_field_updates_it(path):
    config = load(Values, path, VALUES)
    config.updateKey('values.counts.b', 7)
    assert config.counts['b'] == 7
    assert 'b: 7  # two' in saved(config, path)


def test_rejected_edits_change_nothing(path):
    config = load(Values, path, VALUES)
    with pytest.raises(ConfigValidationError, match='values.counts'):
        config.updateKey('values.counts.b', 'many')
    with pytest.raises(ConfigValidationError, match='values.counts'):
        config.addKey('values.counts.c', 'many')
    assert config.counts == {'b': 2, 'a': 16}
    assert saved(config, path) == VALUES


def test_added_mappings_can_be_edited_further(path):
    config = load(Info, path, 'info:\n  name: n\n')
    config.addKey('extra', {'a': 1})
    config.insertKey('extra.b', 2, before='extra.a', comment='About b')
    assert saved(config, path).endswith('extra:\n  # About b\n  b: 2\n  a: 1\n')


def test_field_under_an_empty_section_can_be_set(path):
    config = load(Info, path, 'info:\n')
    config.name = 'n'
    assert saved(config, path) == 'info:\n  name: n\n'


def test_validation_errors_name_the_full_type(path):
    with pytest.raises(ConfigValidationError, match=r"List\[str\], got 5 \(int\)"):
        load(Values, path, VALUES.replace("[x, 'y']", '5'))


def test_loaded_configs_can_be_copied(path):
    config = load(Info, path, 'info:\n  name: n\n')
    duplicate = copy.deepcopy(config)
    duplicate.updateKey('info.name', 'changed')
    assert (config.name, duplicate.name) == ('n', 'changed')


def test_fallbacks_can_be_nested_in_the_schema(path):
    @datamap.braces.config
    class WithFallback:
        name: str = 'info.name'

        class fallbacks:
            name = 'fallback'

    assert load(WithFallback, path, '').name == 'fallback'


def test_saving_through_a_symlink_keeps_the_link(tmp_path, path):
    config_path = tmp_path / 'link.yaml'
    path.write_text('info:\n  name: old\n')
    try:
        os.symlink(path, config_path)
    except OSError:
        pytest.skip('symlinks are not available')

    config = loadConfig(Info, runtime_path=str(config_path))
    config.updateKey('info.name', 'new')
    config.save()
    assert config_path.is_symlink()
    assert 'new' in path.read_text()


class Difficulty(Enum):
    PEACEFUL = 0
    HARD = 3


class Mode(Enum):
    SURVIVAL = 'survival'
    CREATIVE = 'creative'


@datamap.braces.config
class Typed:
    mode: Mode = 'server.mode'
    difficulty: Difficulty = 'server.difficulty'
    level: Literal['info', 'debug', 3] = 'server.level'
    folder: Path = 'server.folder'
    extra: Optional[List[Path]] = 'server.extra'


TYPED = '''\
server:
  mode: survival  # game mode
  difficulty: hard
  level: 'info'
  folder: worlds/main
  extra:
  - a/b  # first
  - c
'''


def test_enum_literal_and_path_fields(path):
    config = load(Typed, path, TYPED)
    assert (config.mode, config.difficulty, config.level) == (Mode.SURVIVAL, Difficulty.HARD, 'info')
    assert (config.folder, config.extra) == (Path('worlds/main'), [Path('a/b'), Path('c')])
    assert saved(config, path) == TYPED

    config.mode = Mode.CREATIVE
    config.updateKey('server.difficulty', Difficulty.PEACEFUL)
    config.updateKey('server.folder', Path('worlds') / 'other')
    config.extra[1] = Path('d/e')
    assert saved(config, path) == (
        TYPED.replace('survival', 'creative').replace('hard', 'peaceful')
        .replace('worlds/main', 'worlds/other').replace('- c', '- d/e')
    )
    assert (config.folder, config.extra[1]) == (Path('worlds/other'), Path('d/e'))


@pytest.mark.parametrize('old, new, message', [
    ('mode: survival', 'mode: hardcore', "one of 'survival', 'creative', got 'hardcore'"),
    ('difficulty: hard', 'difficulty: 9', "one of 'PEACEFUL', 'HARD', got 9"),
    ("level: 'info'", "level: '3'", "one of 'info', 'debug', 3, got '3' \\(str\\)"),
])
def test_choices_are_listed_in_errors(path, old, new, message):
    with pytest.raises(ConfigValidationError, match=message):
        load(Typed, path, TYPED.replace(old, new))


def test_reload_reads_the_file_again(path):
    config = load(Info, path, 'info:\n  name: old\n')
    config.name = 'unsaved'
    path.write_bytes(b'info:\n  name: new\n')
    config.reload()
    assert (config.name, config.raw.name) == ('new', 'new')

    config.updateKey('info.name', 'edited')
    assert config.name == 'edited'
    assert saved(config, path) == 'info:\n  name: edited\n'


def test_failed_reload_keeps_the_current_values(path):
    config = load(Values, path, VALUES)
    path.write_text('values:\n  ratio: high\n')
    with pytest.raises(ConfigValidationError):
        config.reload()
    assert (config.ratio, config.code) == (1.5, '0123')


def test_templates_can_use_yaml_paths(path):
    config = load(Values, path, VALUES)
    resolver = MapResolver()
    resolver.layers.add_layer(config)
    assert resolver.res('{{values.code}} {{code}} {{values.counts.b}} {{values.tags.1}}') == '0123 0123 2 y'
    config.code = 'unsaved'
    assert resolver.res('{{values.code}}') == 'unsaved'


@pytest.mark.parametrize('text', [
    'info:\n    name: n\n    list:\n      - a\n      - b: 1\n        c: 2\n',
    'info:\n    name: n\n    list:\n    - a\n    - b\n',
    'info:\n  name: n\n  list:\n    - a\n    - b\n',
])
def test_indentation_is_preserved(path, text):
    config = load(Info, path, text)
    assert saved(config, path) == text
    config.addKey('info.new', 1, comment='About new')
    step = ' ' * (text.index('name') - len('info:\n'))
    assert saved(config, path) == f'{text}{step}# About new\n{step}new: 1\n'
