from ruamel.yaml import YAML
from typing import Optional, Union

import pytest

from mapres import ConfigValidationError, datamap, loadConfig


@datamap.braces.config(recursive=True)
class ExampleConfig:
    information_name: str = 'information.name'
    information_version: Optional[int] = 'information.version'


def load_example(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text(
        "# Example settings\n"
        "information:\n"
        "  name: 'example'\n"
        "  enabled: true\n"
    )
    return loadConfig(ExampleConfig, runtime_path=str(config_path)), config_path


@datamap.braces.config
class TypedConfig:
    port: int = 'server.port'
    enabled: bool = 'server.enabled'
    threshold: Union[int, float] = 'server.threshold'
    labels: list[str] = 'server.labels'
    nickname: Optional[str] = 'server.nickname'


def test_update_key_updates_loaded_value_and_save_preserves_style(tmp_path):
    config, config_path = load_example(tmp_path)

    config.updateKey('information.name', 'new_example_name')

    assert config.information_name == 'new_example_name'
    assert config.raw.information_name == 'new_example_name'
    config.save()

    saved = config_path.read_text()
    assert "name: 'new_example_name'" in saved
    assert '# Example settings' in saved


def test_add_and_insert_keys_preserve_mapping_order_and_comments(tmp_path):
    config, config_path = load_example(tmp_path)

    config.addKey('information.description', 'An example', comment='Config description')
    config.insertKey('information.version', 2, before='information.name')
    config.insertComment('Version used by the app', before='information.version')
    config.save()

    saved = config_path.read_text()
    assert saved.index('version: 2') < saved.index("name: 'example'")
    assert '# Version used by the app' in saved
    assert '# Config description' in saved
    parsed = YAML().load(saved)
    assert parsed['information']['description'] == 'An example'


def test_insert_after_key_and_add_trailing_comment(tmp_path):
    config, config_path = load_example(tmp_path)

    config.insertKey('information.version', 2, after='information.name')
    config.insertComment('Version follows the name', after='information.name', blank_lines_before=1)
    config.insertComment('End of information settings', after='information.enabled')
    config.save()

    saved = config_path.read_text()
    assert saved.index("name: 'example'") < saved.index('# Version follows the name')
    assert saved.index('# Version follows the name') < saved.index('version: 2')
    assert saved.index('enabled: true') < saved.index('# End of information settings')
    assert '\n  # End of information settings\n' in saved


def test_remove_key_and_comment(tmp_path):
    config, config_path = load_example(tmp_path)

    config.addComment('information.name', 'Temporary note')
    config.removeComment('information.name', 'Temporary note')
    config.removeKey('information.enabled')
    config.save()

    saved = config_path.read_text()
    assert 'Temporary note' not in saved
    assert 'enabled:' not in saved


def test_blank_lines_before_and_after_keys_and_comments(tmp_path):
    config, config_path = load_example(tmp_path)

    config.insertKey(
        'information.version', 2, before='information.name',
        blank_lines_before=1, blank_lines_after=2,
    )
    config.addComment(
        'information.enabled', 'Controls the feature',
        blank_lines_before=1, blank_lines_after=1,
    )
    config.save()

    saved = config_path.read_text()
    assert '\n\n  version: 2\n\n\n  name:' in saved
    assert '\n\n  # Controls the feature\n\n  enabled:' in saved


def test_add_key_spacing_and_trailing_comment_spacing(tmp_path):
    config, config_path = load_example(tmp_path)

    config.addKey(
        'information.description', 'An example',
        comment='Description', blank_lines_before=1, blank_lines_after=2,
    )
    config.insertComment(
        'End of information settings', after='information.description',
        blank_lines_before=1, blank_lines_after=1,
    )
    config.save()

    saved = config_path.read_text()
    assert '\n\n  # Description\n\n\n  description: An example\n\n\n\n  # End of information settings\n\n' in saved
    assert 'error: error' not in saved


def test_remove_trailing_comment(tmp_path):
    config, config_path = load_example(tmp_path)

    config.insertComment('Temporary trailing note', after='information.enabled')
    config.removeComment('information.enabled', 'Temporary trailing note')
    config.save()

    assert 'Temporary trailing note' not in config_path.read_text()


def test_invalid_config_values_report_yaml_path(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text('server:\n  port: invalid\n')

    with pytest.raises(ConfigValidationError, match='server.port'):
        loadConfig(TypedConfig, runtime_path=str(config_path))


def test_update_and_save_enforce_schema_types(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text(
        "server:\n"
        "  port: 25565\n"
        "  enabled: true\n"
        "  threshold: 1\n"
        "  labels: []\n"
        "  nickname: null\n"
    )
    config = loadConfig(TypedConfig, runtime_path=str(config_path))

    with pytest.raises(ConfigValidationError, match='server.port'):
        config.updateKey('server.port', 'not-an-int')
    assert config.port == 25565
    assert config.raw.get('server.port') == 25565

    original = config_path.read_text()
    config.port = 'not-an-int'
    with pytest.raises(ConfigValidationError, match='server.port'):
        config.save()
    assert config_path.read_text() == original


def test_config_validation_handles_unions_optional_values_and_lists(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text(
        "server:\n"
        "  port: '25565'\n"
        "  enabled: 'false'\n"
        "  threshold: 1.5\n"
        "  labels: [alpha, beta]\n"
        "  nickname: null\n"
    )

    config = loadConfig(TypedConfig, runtime_path=str(config_path))

    assert config.port == 25565
    assert config.enabled is False
    assert config.threshold == 1.5
    assert config.labels == ['alpha', 'beta']
    assert config.nickname is None


def test_missing_required_config_value_reports_yaml_path(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text('server:\n  enabled: true\n')

    with pytest.raises(ConfigValidationError, match='server.port'):
        loadConfig(TypedConfig, runtime_path=str(config_path))


def test_invalid_spacing_does_not_mutate_config(tmp_path):
    config, _ = load_example(tmp_path)

    with pytest.raises(ValueError):
        config.addKey('information.invalid', 'value', blank_lines_before=-1)

    assert config.raw.get('information.invalid') is None


def test_failed_atomic_save_keeps_original_file(tmp_path, monkeypatch):
    config, config_path = load_example(tmp_path)
    original = config_path.read_text()
    config.updateKey('information.name', 'updated')

    def fail_replace(source, target):
        raise OSError('simulated replace failure')

    monkeypatch.setattr('mapres.configloader.os.replace', fail_replace)
    with pytest.raises(OSError, match='simulated replace failure'):
        config.save()

    assert config_path.read_text() == original
    assert list(tmp_path.glob('.mapres-*.yaml')) == []


def test_direct_field_assignment_is_saved(tmp_path):
    config, config_path = load_example(tmp_path)

    config.information_name = 'assigned_name'
    config.save()

    assert "name: 'assigned_name'" in config_path.read_text()