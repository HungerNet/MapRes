'''What a config class declares: its fields, their types and limits.'''
import dataclasses
import os
import types
from collections.abc import Mapping, Sized
from contextlib import contextmanager
from copy import deepcopy
from enum import Enum
from pathlib import Path, PurePath
from typing import Any, ForwardRef, Literal, Union, get_args, get_origin, get_type_hints
from weakref import WeakKeyDictionary

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarbool import ScalarBoolean
from ruamel.yaml.scalarstring import ScalarString

from .exceptions import ConfigValidationError
from .text import closest


class _Missing:
    def __repr__(self):
        return 'MISSING'

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        return 'MISSING'


MISSING = _Missing()
_UNION_ORIGINS = [Union]
if hasattr(types, 'UnionType'):
    _UNION_ORIGINS.append(types.UnionType)


# declaring fields
class Key(str):
    '''The path of a value in the file, with what key() says about it.'''
    def __new__(cls, path, default=MISSING, min=None, max=None, env=None, secret=False):
        self = super().__new__(cls, path)
        self.default = default
        self.min = min
        self.max = max
        self.env = env
        self.secret = secret
        return self

    def __set_name__(self, owner, name):
        # runs before @dataclass, which then calls __post_init__ after __init__
        original = getattr(owner, '__post_init__', None)
        if getattr(original, '__fills_defaults__', False):
            return

        def __post_init__(self, *args, **kwargs):
            _fill_defaults(self)
            if original is not None:
                original(self, *args, **kwargs)

        __post_init__.__fills_defaults__ = True
        owner.__post_init__ = __post_init__


def _fill_defaults(section):
    '''Give fields that were left out when an object was created their default.'''
    for field in schema_fields(type(section)):
        if not isinstance(getattr(section, field.name, None), Key):
            continue
        value = field.fallbacks()
        if value is MISSING:
            if not allows_none(field.annotation):
                name = type(section).__name__
                raise TypeError(f'{name} needs a value for {field.name!r}. A config is created with loadConfig()')
            value = None
        object.__setattr__(section, field.name, deepcopy(value))


def key(path: str, *, default: Any = MISSING, min=None, max=None, env=None, secret=False) -> Any:
    '''
    Declare a config field with more than its path.

    default: the value if the key is missing from the file
    min, max: limits of a number, or of the length of a text, list or mapping
    env: an environment variable that is used instead of the file if it is set
    secret: keep the value out of errors, repr() and templates
    '''
    if not isinstance(path, str) or not all(path.split('.')):
        raise ValueError('The path of a config key must be a non-empty dotted string')
    if min is not None and max is not None and min > max:
        raise ValueError(f'key({path!r}): min is larger than max')
    return Key(path, default, min, max, env, secret)


@dataclasses.dataclass(frozen=True)
class Field:
    '''One field of a config class, or of a class used for a section.'''
    name: str
    path: str           # where the value is in the file, or None
    annotation: Any
    key: Any            # the Key it was declared with, or None
    fallbacks: Any      # function that returns the value for a missing key, or MISSING

    @property
    def secret(self):
        return self.key is not None and self.key.secret

    def convert(self, value, path=None):
        '''Convert a value and check its limits.'''
        path = path or self.path
        try:
            value = convert_value(value, self.annotation, path)
            _check_limits(value, self.key, path)
            return value
        except ConfigValidationError as exc:
            problems = exc.problems
        if self.secret:
            problems = [
                ConfigValidationError(
                    problem.path, problem.expected, '***',
                    f'expected {problem.expected} (the value is secret)',
                ) for problem in problems
            ]
        raise ConfigValidationError.combine(problems)

    def fallback(self, path=None):
        '''The converted value for a missing key, or MISSING.'''
        value = self.fallbacks()
        return value if value is MISSING else self.convert(deepcopy(value), path)

    def from_env(self, path=None):
        '''The converted value of the environment variable, or MISSING.'''
        name = self.key.env if self.key is not None else None
        text = os.environ.get(name) if name else None
        if not text:
            return MISSING
        source = f'{path or self.path} (environment variable {name})'
        try:
            return self.convert(text, source)
        except ConfigValidationError as exc:
            error = exc
        try:
            # lists and mappings are written as YAML, such as [a, b]
            value = YAML(typ='safe', pure=True).load(text)
        except YAMLError:
            value = text
        if isinstance(value, (list, dict)):
            return self.convert(value, source)
        raise error


def _hints(cls):
    try:
        return get_type_hints(cls)
    except Exception:
        pass
    # one type that cannot be resolved must not affect the other fields
    hints = {}
    for field in dataclasses.fields(cls):
        holder = type('Hint', (), {'__annotations__': {field.name: field.type}, '__module__': cls.__module__})
        try:
            hints.update(get_type_hints(holder, localns=dict(vars(cls))))
        except Exception:
            hints[field.name] = field.type
    return hints


_schemas = WeakKeyDictionary()


def schema_fields(cls, fallbacks=None):
    '''
    The fields of a class.

    In a config datamap a default is the path of the value. In an ordinary dataclass
    the name of the field is its path, unless it is declared with key().
    '''
    if fallbacks is None and cls in _schemas:
        return _schemas[cls]
    is_config = getattr(cls, '__mode__', None) == 'config'
    nested = getattr(cls, 'fallbacks', None) if is_config else None
    values = fallbacks if fallbacks is not None else nested if isinstance(nested, type) else None
    hints = _hints(cls)
    result = []
    for field in dataclasses.fields(cls):
        if field.name.startswith('__') or not field.init:
            continue
        default = field.default
        declared = default if isinstance(default, Key) else None
        path = field.name
        fallback = _constant(MISSING)
        if declared is not None:
            path = str(declared)
            fallback = _constant(declared.default)
        elif is_config and isinstance(default, str):
            path = default
        elif is_config and default is not dataclasses.MISSING:
            path = None
        elif not is_config and default is not dataclasses.MISSING:
            fallback = _constant(default)
        elif not is_config and field.default_factory is not dataclasses.MISSING:
            fallback = field.default_factory
        if fallback() is MISSING and values is not None and hasattr(values, field.name):
            fallback = _attribute(values, field.name)
        result.append(Field(field.name, path, hints.get(field.name, field.type), declared, fallback))
    if fallbacks is None and not any(isinstance(field.annotation, (str, ForwardRef)) for field in result):
        _schemas[cls] = result
    return result


def _constant(value):
    return lambda: value


def _attribute(holder, name):
    return lambda: getattr(holder, name)


def _check_limits(value, key, path):
    if key is None or value is None or (key.min is None and key.max is None):
        return
    size, unit = value, ''
    if isinstance(value, Sized):
        size, unit = len(value), ' characters' if isinstance(value, str) else ' items'
    if (key.min is None or size >= key.min) and (key.max is None or size <= key.max):
        return
    if key.max is None:
        expected = f'at least {key.min}{unit}'
    elif key.min is None:
        expected = f'at most {key.max}{unit}'
    else:
        expected = f'{key.min} to {key.max}{unit}'
    raise _validation_error(path, expected, value)


# collecting problems
class Problems(list):
    @contextmanager
    def collect(self):
        try:
            yield
        except ConfigValidationError as exc:
            self.extend(exc.problems)

    def raise_all(self):
        if self:
            raise ConfigValidationError.combine(self)


# sections as objects
class Origin:
    '''Where a section object came from: its mapping in the file, and values of the environment.'''
    def __init__(self, node=None, env=None):
        self.node = node
        self.env = env or {}

    def __deepcopy__(self, memo):
        # a copied object still comes from the same place in the file
        return Origin(self.node, deepcopy(self.env, memo))


def origin(section):
    return getattr(section, '_config_origin', None) or Origin()


def set_origin(section, node, env=None):
    try:
        object.__setattr__(section, '_config_origin', Origin(node, env))
    except AttributeError:  # __slots__
        if env:
            raise TypeError(f'{type(section).__name__} has __slots__, so key(env=...) cannot be used in it') from None


def is_section_type(annotation):
    return isinstance(annotation, type) and dataclasses.is_dataclass(annotation)


def _has_section_type(annotation):
    return is_section_type(annotation) or any(map(_has_section_type, get_args(annotation)))


def is_section(value):
    return not isinstance(value, type) and dataclasses.is_dataclass(value)


def holds_sections(value):
    if isinstance(value, Mapping):
        value = value.values()
    elif not isinstance(value, list):
        return is_section(value)
    return any(holds_sections(item) for item in value)


def is_same(left, right):
    '''Whether two config values have equal types and content.'''
    if type(left) is not type(right):
        return False
    if is_section(left):
        return all(
            is_same(getattr(left, field.name), getattr(right, field.name))
            for field in schema_fields(type(left))
        )
    if isinstance(left, Mapping):
        return list(left) == list(right) and all(is_same(left[key], right[key]) for key in left) \
            if holds_sections(left) else left == right
    if isinstance(left, list) and (holds_sections(left) or holds_sections(right)):
        return len(left) == len(right) and all(map(is_same, left, right))
    return left == right


def to_plain(value):
    '''Section objects as dictionaries for templates, without secrets.'''
    if is_section(value):
        return {
            field.name: to_plain(getattr(value, field.name))
            for field in schema_fields(type(value)) if not field.secret
        }
    if holds_sections(value):
        if isinstance(value, Mapping):
            return {key: to_plain(item) for key, item in value.items()}
        return [to_plain(item) for item in value]
    return value


def safe_repr(value):
    '''repr() that does not show secrets.'''
    if is_section(value):
        shown = ', '.join(
            f'{field.name}=' + ("'***'" if field.secret else safe_repr(getattr(value, field.name, None)))
            for field in schema_fields(type(value))
        )
        return f'{type(value).__qualname__}({shown})'
    if holds_sections(value):
        if isinstance(value, Mapping):
            return '{' + ', '.join(f'{key!r}: {safe_repr(item)}' for key, item in value.items()) + '}'
        return '[' + ', '.join(map(safe_repr, value)) + ']'
    return repr(value)


def read_fields(fields, data, prefix=''):
    '''Read fields from a mapping. Returns (values, values from the environment, problems).'''
    values, env, problems = {}, {}, Problems()
    for field in fields:
        path = f'{prefix}.{field.path}' if prefix and field.path else field.path
        with problems.collect():
            # also checked when it is not needed, so a wrong default is noticed at once
            fallback = field.fallback(path or field.name) if field.key is not None else MISSING
            value = field.from_env(path)
            if value is not MISSING:
                values[field.name] = value
                env[field.name] = deepcopy(value)
                continue
            value = deep_get(data, field.path, MISSING) if field.path else MISSING
            if value is not MISSING:
                values[field.name] = field.convert(value, path)
                continue
            if fallback is MISSING:
                fallback = field.fallback(path or field.name)
            if fallback is not MISSING:
                values[field.name] = fallback
            elif allows_none(field.annotation):
                values[field.name] = None
            elif field.path is None:
                raise TypeError(
                    f'The default of the config field {field.name!r} must be its path in the file. '
                    'Use key(path, default=...) for a default value'
                )
            else:
                reason = 'missing required value'
                if field.key is not None and field.key.env:
                    reason += f', set it here or in the environment variable {field.key.env}'
                raise ConfigValidationError(path, type_name(field.annotation), None, reason)
    return values, env, problems


def deep_get(data, path, default=None):
    '''Resolve dotted YAML paths like 'server.port'.'''
    for part in path.split('.'):
        if not isinstance(data, Mapping) or part not in data:
            return default
        data = data[part]
    return data


def _convert_section(value, cls, path):
    if isinstance(value, cls):
        # an object may have been changed since it was created
        problems = Problems()
        for field in schema_fields(cls):
            current = getattr(value, field.name)
            with problems.collect():
                converted = field.convert(current, f'{path}.{field.path or field.name}')
                if converted is not current:
                    object.__setattr__(value, field.name, converted)
        problems.raise_all()
        return value
    if not isinstance(value, Mapping):
        raise _validation_error(path, f'{cls.__name__} (a section with keys)', value)
    values, env, problems = read_fields(schema_fields(cls), value, path)
    problems.raise_all()
    try:
        section = cls(**values)
    except ValueError as exc:
        # a check in __post_init__
        reason = str(exc)
    else:
        set_origin(section, value, env)
        return section
    raise ConfigValidationError(path, cls.__name__, None, reason)


# converting values
def type_name(annotation):
    if isinstance(annotation, ForwardRef):
        return annotation.__forward_arg__
    if isinstance(annotation, type) and not get_args(annotation):
        return annotation.__name__
    return str(annotation).replace('typing.', '')


def _validation_error(path, expected, value):
    if not isinstance(expected, str):
        expected = type_name(expected)
    if isinstance(value, ScalarString):
        value = str(value)
    return ConfigValidationError(path, expected, value)


def _one_of(options):
    return 'one of ' + ', '.join(repr(option) for option in options)


def _convert_enum(value, annotation, path):
    if isinstance(value, annotation):
        return value
    for member in annotation:
        if member.value == value and _is_exact_type(value, type(member.value)):
            return member
    if isinstance(value, str):
        for name, member in annotation.__members__.items():
            if name.lower() == value.lower():
                return member
    options = [
        member.value if isinstance(member.value, str) else member.name for member in annotation
    ]
    raise _validation_error(path, _one_of(options), value)


def _is_exact_type(value, annotation):
    # ruamel wraps scalars to remember their style; a quoted '1' is still a str
    if isinstance(value, (bool, ScalarBoolean)):
        return annotation is bool
    for plain in (str, int, float):
        if isinstance(value, plain):
            return annotation is plain
    return type(value) is annotation


def allows_none(annotation):
    return annotation is type(None) or (
        get_origin(annotation) in _UNION_ORIGINS and type(None) in get_args(annotation)
    )


def accepts_none(annotation):
    return annotation is Any or annotation is object or allows_none(annotation)


def convert_value(value, annotation, path='<value>'):
    '''Convert and validate a YAML value against its dataclass annotation.'''
    origin = get_origin(annotation)
    args = get_args(annotation)

    if isinstance(annotation, (str, ForwardRef)):
        raise TypeError(f'The type {type_name(annotation)} of {path!r} cannot be resolved')

    if annotation is Any or annotation is object:
        return value

    if origin in _UNION_ORIGINS:
        if value is None and type(None) in args:
            return None
        for option in args:
            if _is_exact_type(value, option) and not is_section(value):
                return value
        options = [option for option in args if option is not type(None)]
        error = None
        for option in options:
            try:
                return convert_value(value, option, path)
            except ConfigValidationError as exc:
                error = exc
        if len(options) == 1 and (error.path != path or is_section_type(options[0])):
            raise error  # says what is wrong inside
        raise _validation_error(path, annotation, value)

    if origin is Literal:
        for option in args:
            if value == option and _is_exact_type(value, type(option)):
                return option
        raise _validation_error(path, _one_of(args), value)

    if value is None:
        if annotation is type(None):
            return None
        raise _validation_error(path, annotation, value)

    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return _convert_enum(value, annotation, path)

    if is_section_type(annotation):
        return _convert_section(value, annotation, path)

    if annotation in (Path, PurePath) and isinstance(value, str):
        return annotation(value)

    if origin is list or annotation is list:
        if not isinstance(value, list):
            raise _validation_error(path, annotation, value)
        if not args:
            return value
        problems = Problems()
        converted = []
        for index, item in enumerate(value):
            with problems.collect():
                converted.append(convert_value(item, args[0], f'{path}[{index}]'))
        problems.raise_all()
        is_document = type(value) is not list and _has_section_type(args[0])
        if all(new is old for new, old in zip(converted, value)) and not is_document:
            return value
        if is_document or holds_sections(converted):
            return converted  # objects must never get into the document
        result = deepcopy(value)
        for index, item in enumerate(converted):
            result[index] = item
        return result

    if origin is dict or annotation is dict:
        if not isinstance(value, Mapping):
            raise _validation_error(path, annotation, value)
        if len(args) < 2:
            return value
        problems = Problems()
        converted = {}
        for key, item in value.items():
            with problems.collect():
                new_key = convert_value(key, args[0], f'{path}.<key>')
                converted[new_key] = convert_value(item, args[1], f'{path}.{key}')
        problems.raise_all()
        if list(converted) != list(value):
            return converted
        is_document = type(value) is not dict and _has_section_type(args[1])
        if all(converted[key] is value[key] for key in value) and not is_document:
            return value
        if is_document or holds_sections(converted):
            return converted
        # keep the original mapping's comments and style
        result = deepcopy(value)
        for key, item in converted.items():
            result[key] = item
        return result

    if annotation is bool:
        if isinstance(value, (bool, ScalarBoolean)):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ('true', 'yes', 'on', '1'):
                return True
            if normalized in ('false', 'no', 'off', '0'):
                return False
        raise _validation_error(path, annotation, value)

    if annotation is int:
        if isinstance(value, (bool, ScalarBoolean)):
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
        if isinstance(value, (bool, ScalarBoolean)):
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


# keys nobody asked for
def unknown_keys(fields, data, defaults, prefix=(), known=()):
    '''
    Yield (path, suggestion or None) for keys that no field and no default file has.

    known: more paths that belong to the file
    '''
    tree = {}
    for path, field in [*((field.path, field) for field in fields if field.path), *((path, None) for path in known)]:
        node = tree
        *parents, last = path.split('.')
        for part in parents:
            node = node.setdefault(part, (None, {}))[1]
        node[last] = (field or known, node.get(last, (None, {}))[1])
    yield from _unknown_keys(tree, data, defaults, prefix)


def _unknown_keys(tree, data, defaults, prefix):
    if not isinstance(data, Mapping):
        return
    defaults = defaults if isinstance(defaults, Mapping) else {}
    for name, value in data.items():
        path = (*prefix, str(name))
        owner, children = tree.get(str(name), (None, {}))
        if owner is not None:
            # everything below belongs to the field
            if isinstance(owner, Field):
                yield from _unknown_in_value(owner.annotation, value, defaults.get(name), path)
        elif children:
            yield from _unknown_keys(children, value, defaults.get(name), path)
        elif name not in defaults:
            present = set(map(str, data))
            options = [option for option in [*tree, *defaults] if str(option) not in present]
            yield '.'.join(path), closest(name, options)


def _unknown_in_value(annotation, value, defaults, path):
    if is_section_type(annotation):
        yield from unknown_keys(schema_fields(annotation), value, defaults, path)
        return
    args = get_args(annotation)
    if get_origin(annotation) in _UNION_ORIGINS:
        options = [option for option in args if option is not type(None)]
        if len(options) == 1:
            yield from _unknown_in_value(options[0], value, defaults, path)
    elif isinstance(value, list) and args:
        for index, item in enumerate(value):
            yield from _unknown_in_value(args[0], item, None, (*path[:-1], f'{path[-1]}[{index}]'))
    elif isinstance(value, Mapping) and len(args) == 2:
        for name, item in value.items():
            yield from _unknown_in_value(args[1], item, None, (*path, str(name)))
