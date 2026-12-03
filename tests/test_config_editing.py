from ruamel.yaml import YAML

from mapres import datamap, loadConfig


@datamap.braces.config(recursive=True)
class ExampleConfig:
    information_name: str = 'information.name'
    information_version: int = 'information.version'


def load_example(tmp_path):
    config_path = tmp_path / 'config.yaml'
    config_path.write_text(
        "# Example settings\n"
        "information:\n"
        "  name: 'example'\n"
        "  enabled: true\n"
    )
    return loadConfig(ExampleConfig, runtime_path=str(config_path)), config_path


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
        blank_lines_before=1, blank_lines_after=2,
    )
    config.insertComment(
        'End of information settings', after='information.description',
        blank_lines_before=1, blank_lines_after=1,
    )
    config.save()

    saved = config_path.read_text()
    assert '\n\n  description: An example\n\n\n\n  # End of information settings\n\n' in saved
    assert 'error: error' not in saved


def test_remove_trailing_comment(tmp_path):
    config, config_path = load_example(tmp_path)

    config.insertComment('Temporary trailing note', after='information.enabled')
    config.removeComment('information.enabled', 'Temporary trailing note')
    config.save()

    assert 'Temporary trailing note' not in config_path.read_text()


def test_direct_field_assignment_is_saved(tmp_path):
    config, config_path = load_example(tmp_path)

    config.information_name = 'assigned_name'
    config.save()

    assert "name: 'assigned_name'" in config_path.read_text()