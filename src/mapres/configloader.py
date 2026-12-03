import os
import importlib
import stat
import tempfile
from copy import deepcopy
from collections.abc import Mapping
from dataclasses import fields
from io import StringIO
from typing import Any, Optional, Union, get_args, get_origin, get_type_hints

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import CommentMark
from ruamel.yaml.scalarstring import ScalarString
from ruamel.yaml.tokens import CommentToken
from .exceptions import ConfigValidationError


_MISSING = object()
_UNION_ORIGINS = [Union]
try:
    import types
    _UNION_ORIGINS.append(types.UnionType)
except AttributeError:
    pass


# yaml helpers
def load_yaml(path: str) -> dict:
    '''Loads a YAML file and always returns a dict.'''
    with open(path, 'r') as f:
        data = _yaml().load(f)
        return data if isinstance(data, Mapping) else CommentedMap()


def _yaml():
    yaml = YAML()
    yaml.preserve_quotes = True
    return yaml


def deep_get(data: dict, path: str, default=None):
    '''Resolve dotted YAML paths like 'server.port'.'''
    cur = data
    for part in path.split('.'):
        if not isinstance(cur, Mapping):
            return default
        if part not in cur:
            return default
        cur = cur[part]
    return cur


def merge_dicts(defaults: dict, overrides: dict) -> dict:
    merged = deepcopy(defaults) if isinstance(defaults, CommentedMap) else CommentedMap(deepcopy(defaults))
    for key, value in overrides.items():
        if isinstance(merged.get(key), Mapping) and isinstance(value, Mapping):
            merged[key] = merge_dicts(merged[key], value)
        else:
            merged[key] = deepcopy(value)
        if isinstance(overrides, CommentedMap) and key in overrides.ca.items:
            merged.ca.items[key] = deepcopy(overrides.ca.items[key])
    if isinstance(overrides, CommentedMap):
        if overrides.ca.comment:
            merged.ca.comment = deepcopy(overrides.ca.comment)
        if overrides.ca.end:
            merged.ca.end = deepcopy(overrides.ca.end)
    return merged


def _type_name(annotation):
    return getattr(annotation, '__name__', str(annotation))


def _validation_error(path, annotation, value, reason=None):
    if reason:
        return ConfigValidationError(path, _type_name(annotation), value, reason)
    return ConfigValidationError(path, _type_name(annotation), value)


def _is_exact_type(value, annotation):
    return isinstance(annotation, type) and type(value) is annotation


def _allows_none(annotation):
    return annotation is type(None) or (
        get_origin(annotation) in _UNION_ORIGINS and type(None) in get_args(annotation)
    )


def convert_value(value, annotation, path='<value>'):
    '''Convert and validate a YAML value against its dataclass annotation.'''
    origin = get_origin(annotation)
    args = get_args(annotation)

    if annotation is Any or annotation is object:
        return value

    if origin in _UNION_ORIGINS:
        if value is None and type(None) in args:
            return None
        for option in args:
            if _is_exact_type(value, option):
                return value
        for option in args:
            if option is type(None):
                continue
            try:
                return convert_value(value, option, path)
            except ConfigValidationError:
                continue
        raise _validation_error(path, annotation, value, 'did not match any allowed type')

    if value is None:
        if annotation is type(None):
            return None
        raise _validation_error(path, annotation, value)

    if origin is list or annotation is list:
        if not isinstance(value, list):
            raise _validation_error(path, annotation, value)
        if not args:
            return value
        converted = [convert_value(item, args[0], f'{path}[{index}]') for index, item in enumerate(value)]
        if converted == list(value):
            return value
        result = deepcopy(value)
        result[:] = converted
        return result

    if origin is dict or annotation is dict:
        if not isinstance(value, Mapping):
            raise _validation_error(path, annotation, value)
        if len(args) < 2:
            return value
        return {
            convert_value(key, args[0], f'{path}.<key>'):
            convert_value(item, args[1], f'{path}.{key}')
            for key, item in value.items()
        }

    if annotation is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ('true', 'yes', 'on', '1'):
                return True
            if normalized in ('false', 'no', 'off', '0'):
                return False
        raise _validation_error(path, annotation, value)

    if annotation is int:
        if isinstance(value, bool):
            raise _validation_error(path, annotation, value)
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                pass
        raise _validation_error(path, annotation, value)

    if annotation is float:
        if isinstance(value, bool):
            raise _validation_error(path, annotation, value)
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
        raise _validation_error(path, annotation, value)

    if annotation is str:
        if isinstance(value, str):
            return value
        raise _validation_error(path, annotation, value)

    if isinstance(annotation, type) and isinstance(value, annotation):
        return value
    raise _validation_error(path, annotation, value)


# raw namespace
class RawNamespace:
    '''
    Provides attribute-style access to raw YAML values.
    Uses the dataclass default (YAML path) instead of guessing.
    '''
    def __init__(self, raw_dict, schema):
        self._raw = raw_dict
        self._schema = schema

    def __getattr__(self, name):
        # Look up the YAML path from the dataclass default
        field = self._schema.__dataclass_fields__.get(name)
        if not field:
            return None

        yaml_path = field.default  # e.g. 'panel.api_key'
        if not isinstance(yaml_path, str):
            return None

        return self._deep_get(self._raw, yaml_path)

    def get(self, path, default=None):
        value = self._deep_get(self._raw, path)
        return default if value is None else value

    def _deep_get(self, data, path):
        cur = data
        for part in path.split('.'):
            if not isinstance(cur, Mapping):
                return None
            cur = cur.get(part)
            if cur is None:
                return None
        return cur


class ConfigEditor:
    def __init__(self, config, schema, document, runtime_path, annotations):
        self.config = config
        self.schema = schema
        self.document = document
        self.runtime_path = runtime_path
        self.field_paths = {
            field.name: field.default
            for field in fields(schema)
            if field.init and not field.name.startswith('__') and isinstance(field.default, str)
        }
        self.path_fields = {path: name for name, path in self.field_paths.items()}
        self.field_types = {
            field.name: annotations.get(field.name, field.type)
            for field in fields(schema)
            if field.init and not field.name.startswith('__') and isinstance(field.default, str)
        }

    def _parts(self, path):
        if not isinstance(path, str) or not path or any(not part for part in path.split('.')):
            raise ValueError('Config paths must be non-empty dotted strings')
        return path.split('.')

    def _parent(self, path, create=False):
        parts = self._parts(path)
        current = self.document
        for part in parts[:-1]:
            if part not in current:
                if not create:
                    raise KeyError(path)
                current[part] = CommentedMap()
            current = current[part]
            if not isinstance(current, Mapping):
                raise KeyError(path)
        return current, parts[-1]

    def _get(self, path):
        parent, key = self._parent(path)
        if key not in parent:
            raise KeyError(path)
        return parent[key]

    def _exists(self, path):
        try:
            self._get(path)
        except KeyError:
            return False
        return True

    def _set(self, path, value, create=False):
        parent, key = self._parent(path, create=create)
        field_name = self.path_fields.get(path)
        if field_name:
            value = convert_value(value, self.field_types[field_name], path)
        if key in parent and isinstance(parent[key], ScalarString) and isinstance(value, str):
            value = type(parent[key])(value)
        parent[key] = value
        if field_name:
            object.__setattr__(self.config, field_name, value)
        return value

    def _validate_blank_lines(self, *values):
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in values):
            raise ValueError('blank_lines_before and blank_lines_after must be non-negative integers')

    def _comment(self, parent, key, text, blank_lines_before=0, blank_lines_after=0):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        before = ('\n' * blank_lines_before) + str(text) + ('\n' * (blank_lines_after + 1))
        indent = 2 * len(self._path_for_parent(parent))
        parent.yaml_set_comment_before_after_key(key, before=before, indent=indent)

    def _blank_lines_before(self, parent, key, count):
        self._validate_blank_lines(count)
        if count:
            indent = 2 * len(self._path_for_parent(parent))
            item = parent.ca.items.setdefault(key, [None, None, None, None])
            existing = item[1]
            comments = existing if isinstance(existing, list) else ([existing] if existing else [])
            blank_tokens = [CommentToken('\n', CommentMark(indent)) for _ in range(count)]
            item[1] = blank_tokens + comments

    def _blank_lines_after(self, parent, key, count):
        self._validate_blank_lines(count)
        if not count:
            return
        keys = list(parent)
        next_index = keys.index(key) + 1
        if next_index < len(keys):
            self._blank_lines_before(parent, keys[next_index], count)
            return

        indent = 2 * len(self._path_for_parent(parent))
        item = parent.ca.items.setdefault(key, [None, None, None, None])
        existing = item[2]
        if existing is None:
            content = '\n' * (count + 1)
        else:
            existing_content = existing.value if isinstance(existing, CommentToken) else ''
            content = existing_content + ('\n' * count)
        item[2] = CommentToken(content, CommentMark(indent))

    def _path_for_parent(self, target):
        def find(mapping, parts):
            if mapping is target:
                return parts
            for key, value in mapping.items():
                if isinstance(value, Mapping):
                    found = find(value, parts + [key])
                    if found is not None:
                        return found
            return None

        return find(self.document, []) or []

    def update_key(self, path, value):
        if not self._exists(path):
            raise KeyError(path)
        return self._set(path, value)

    def add_key(self, path, value, comment=None, blank_lines_before=0, blank_lines_after=0):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        parent, key = self._parent(path)
        if key in parent:
            raise KeyError(f'Config key already exists: {path}')
        field_name = self.path_fields.get(path)
        if field_name:
            value = convert_value(value, self.field_types[field_name], path)
        parent[key] = value
        if comment is not None:
            self._comment(parent, key, comment, blank_lines_before, blank_lines_after)
        else:
            self._blank_lines_before(parent, key, blank_lines_before)
        self._blank_lines_after(parent, key, blank_lines_after)
        field_name = self.path_fields.get(path)
        if field_name:
            object.__setattr__(self.config, field_name, value)
        return value

    def insert_key(
        self, path, value, before=None, after=None, comment=None,
        blank_lines_before=0, blank_lines_after=0,
    ):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        if (before is None) == (after is None):
            raise ValueError('Provide exactly one of before or after')
        parent, key = self._parent(path)
        if key in parent:
            raise KeyError(f'Config key already exists: {path}')
        field_name = self.path_fields.get(path)
        if field_name:
            value = convert_value(value, self.field_types[field_name], path)
        anchor = before if before is not None else after
        anchor_parent, anchor_key = self._parent(anchor)
        if parent is not anchor_parent or anchor_key not in parent:
            raise ValueError('The insertion anchor must be an existing sibling key')
        keys = list(parent)
        position = keys.index(anchor_key) + (1 if after is not None else 0)
        parent.insert(position, key, value)
        if comment is not None:
            self._comment(parent, key, comment, blank_lines_before, blank_lines_after)
        else:
            self._blank_lines_before(parent, key, blank_lines_before)
        self._blank_lines_after(parent, key, blank_lines_after)
        field_name = self.path_fields.get(path)
        if field_name:
            object.__setattr__(self.config, field_name, value)
        return value

    def remove_key(self, path):
        parent, key = self._parent(path)
        if key not in parent:
            raise KeyError(path)
        value = parent[key]
        if isinstance(parent, CommentedMap):
            parent.ca.items.pop(key, None)
        del parent[key]
        field_name = self.path_fields.get(path)
        if field_name:
            object.__setattr__(self.config, field_name, None)
        return value

    def add_comment(self, path, text, blank_lines_before=0, blank_lines_after=0):
        parent, key = self._parent(path)
        if key not in parent:
            raise KeyError(path)
        self._comment(parent, key, text, blank_lines_before, blank_lines_after)

    def insert_comment(
        self, text, before=None, after=None,
        blank_lines_before=0, blank_lines_after=0,
    ):
        if (before is None) == (after is None):
            raise ValueError('Provide exactly one of before or after')
        anchor = before if before is not None else after
        parent, key = self._parent(anchor)
        if key not in parent:
            raise KeyError(anchor)
        if before is not None:
            self._comment(parent, key, text, blank_lines_before, blank_lines_after)
            return
        keys = list(parent)
        next_index = keys.index(key) + 1
        if next_index < len(keys):
            self._comment(parent, keys[next_index], text, blank_lines_before, blank_lines_after)
        else:
            self._validate_blank_lines(blank_lines_before, blank_lines_after)
            indent = 2 * len(self._path_for_parent(parent))
            prefix = '\n' * (blank_lines_before + 1)
            comment = prefix + (' ' * indent) + '# ' + str(text) + ('\n' * (blank_lines_after + 1))
            item = parent.ca.items.setdefault(key, [None, None, None, None])
            existing = item[2]
            if existing is not None:
                previous = existing.value if isinstance(existing, CommentToken) else ''
                comment = previous + ('\n' * blank_lines_before) + (' ' * indent) + '# ' + str(text) + ('\n' * (blank_lines_after + 1))
            item[2] = CommentToken(comment, CommentMark(indent))

    def remove_comment(self, path, text=None):
        parent, key = self._parent(path)
        if key not in parent:
            raise KeyError(path)
        if not isinstance(parent, CommentedMap):
            raise TypeError('Comments can only be edited on YAML mappings')
        item = parent.ca.items.get(key)
        if not item or not any(item):
            raise KeyError(f'No comment found for: {path}')
        if text is None:
            for index in range(len(item)):
                item[index] = None
            return
        wanted = str(text).strip().lstrip('#').strip()
        for slot, value in enumerate(item):
            tokens = value if isinstance(value, list) else [value]
            retained = []
            removed = False
            for token in tokens:
                if isinstance(token, CommentToken) and any(
                    line.strip().lstrip('#').strip() == wanted
                    for line in token.value.splitlines()
                ):
                    removed = True
                    continue
                if token is not None:
                    retained.append(token)
            if removed:
                item[slot] = retained if isinstance(value, list) and retained else (retained[0] if retained else None)
                return
        raise KeyError(f'Comment not found for: {path}')

    def save(self):
        updates = []
        for field_name, path in self.field_paths.items():
            if path and hasattr(self.config, field_name):
                value = getattr(self.config, field_name)
                annotation = self.field_types[field_name]
                if value is None and not _allows_none(annotation):
                    raise ConfigValidationError(
                        path, _type_name(annotation), value, 'missing required value'
                    )
                if self._exists(path) or value is not None:
                    updates.append((path, value))
        for path, value in updates:
            self._set(path, value, create=True)
        stream = StringIO()
        _yaml().dump(self.document, stream)
        directory = os.path.dirname(self.runtime_path)
        existing_mode = None
        try:
            existing_mode = stat.S_IMODE(os.stat(self.runtime_path).st_mode)
        except FileNotFoundError:
            pass

        descriptor, temporary_path = tempfile.mkstemp(
            prefix='.mapres-', suffix='.yaml', dir=directory
        )
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as config_file:
                config_file.write(stream.getvalue())
                config_file.flush()
                os.fsync(config_file.fileno())
            if existing_mode is not None:
                os.chmod(temporary_path, existing_mode)
            os.replace(temporary_path, self.runtime_path)
        except Exception:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise
        return self.runtime_path


# main loader
def loadConfig(schema, runtime_path: Optional[str] = None):
    '''
    Loads a config dataclass using:
    - schema.__user_config_path__ for runtime file
    - schema.__default_config_path__ for packaged default
    - dataclass defaults as YAML key paths (mode='config')
    - fallback values from schema.fallbacks.<key>
    '''

    # 1. Resolve runtime path
    if runtime_path is None:
        runtime_path = getattr(schema, '__user_config_path__', 'config/config.yaml')

    abs_runtime = os.path.abspath(runtime_path)
    os.makedirs(os.path.dirname(abs_runtime), exist_ok=True)

    # 2. Resolve default config path inside the package
    default_rel = getattr(schema, '__default_config_path__', None)
    abs_default = None

    if default_rel:
        module = importlib.import_module(schema.__module__)
        schema_file = os.path.abspath(module.__file__)
        package_dir = os.path.dirname(os.path.dirname(schema_file))
        abs_default = os.path.join(package_dir, default_rel.lstrip('/'))

    # 3. Ensure runtime config exists
    if not os.path.exists(abs_runtime):
        if abs_default and os.path.exists(abs_default):
            with open(abs_default, 'r') as src, open(abs_runtime, 'w') as dst:
                dst.write(src.read())
        else:
            open(abs_runtime, 'a').close()  # create empty file

    # 4. Load packaged defaults, then apply runtime overrides.
    raw = load_yaml(abs_default) if abs_default and os.path.exists(abs_default) else CommentedMap()
    if os.path.exists(abs_runtime):
        raw = merge_dicts(raw, load_yaml(abs_runtime))
    values = {}

    # 5. Load fallback class from the same module
    module = importlib.import_module(schema.__module__)
    fallbacks = getattr(module, 'fallbacks', None)

    # 6. Map YAML → dataclass fields
    mode = getattr(schema, '__mode__', None)
    try:
        annotations = get_type_hints(schema)
    except (NameError, TypeError):
        annotations = {}

    for f in fields(schema):
        if f.name.startswith('__') or not f.init:
            continue

        yaml_path = f.default
        annotation = annotations.get(f.name, f.type)
        yaml_value = _MISSING

        # mode='config': default string = YAML path
        if mode == 'config' and isinstance(yaml_path, str):
            yaml_value = deep_get(raw, yaml_path, _MISSING)

        if yaml_value is not _MISSING:
            values[f.name] = convert_value(yaml_value, annotation, yaml_path)
        else:
            # fallback from fallback class
            if fallbacks and hasattr(fallbacks, f.name):
                values[f.name] = convert_value(
                    getattr(fallbacks, f.name), annotation, yaml_path
                )
            elif _allows_none(annotation):
                values[f.name] = None
            else:
                raise ConfigValidationError(
                    yaml_path,
                    _type_name(annotation),
                    None,
                    'missing required value',
                )

    # 7. Build config instance
    config = schema(**values)

    # 8. Attach fallback namespace
    config.fallbacks = fallbacks

    # 9. Attach raw YAML namespace
    config.raw = RawNamespace(raw, schema)
    config._config_editor = ConfigEditor(config, schema, raw, abs_runtime, annotations)
    config._config_editor = ConfigEditor(config, schema, raw, abs_runtime, annotations)

    return config
