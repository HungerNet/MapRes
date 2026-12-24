import os
import importlib
import shutil
import stat
import tempfile
from copy import deepcopy
from collections.abc import Mapping
from dataclasses import fields
from enum import Enum
from io import StringIO
from pathlib import Path, PurePath
from typing import Any, Literal, Optional, Union, get_args, get_origin, get_type_hints

from ruamel.yaml import YAML
from ruamel.yaml.comments import Comment, CommentedMap, CommentedSeq, Format, LineCol, Tag
from ruamel.yaml.error import CommentMark
from ruamel.yaml.scalarbool import ScalarBoolean
from ruamel.yaml.scalarstring import FoldedScalarString, LiteralScalarString, ScalarString
from ruamel.yaml.tokens import CommentToken
from .exceptions import ConfigChangedError, ConfigValidationError


_MISSING = object()
_UNION_ORIGINS = [Union]
try:
    import types
    _UNION_ORIGINS.append(types.UnionType)
except AttributeError:
    pass


# yaml helpers
def load_yaml(path: str) -> dict:
    '''Loads a YAML mapping. An empty file is an empty mapping.'''
    with open(path, 'r', encoding='utf-8-sig') as f:
        data = _yaml().load(f)
    if data is None:
        return CommentedMap()
    if not isinstance(data, Mapping):
        # returning {} here would let save() overwrite the file's contents
        raise ConfigValidationError(
            path, 'mapping', data, 'the top level must be a mapping of keys to values'
        )
    _keep_anchors(data)
    _attach_comments(data, {(id(parent), key) for parent, key, *_ in _aliases(data)})
    return data


def _dump_yaml(document, stream, indentation):
    yaml = _yaml()
    mapping, sequence, dash = indentation
    yaml.indent(mapping=mapping, sequence=sequence, offset=dash)
    changed = []
    try:
        for parent, key, holder, holder_key in _aliases(document):
            item = parent.ca.items.get(key) if isinstance(parent, CommentedMap) else None
            if item:
                # ruamel would replace the comments at the anchor with the ones at the alias
                changed.append((item, item[2:]))
                own = holder.ca.items.get(holder_key)
                if not own:
                    own = getattr(getattr(parent[key], 'ca', None), 'comment', None)
                    item[2:] = own[:2] if own else [None, None]
                else:
                    item[2:] = own[2:] if isinstance(holder, CommentedMap) else own[:2]
        yaml.dump(document, stream)
    finally:
        for item, comments in changed:
            item[2:] = comments


def _yaml():
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # do not re-wrap long values
    return yaml


# comment helpers
#
# ruamel stores the comment above a key as the tail of whatever precedes it, so
# editing one key would drop or miss the comment that documents its neighbour.
# _attach_comments moves each one onto its own key, without changing the output.
def _last_leaf(container, key):
    '''Where ruamel keeps text following container[key]: (container, key, slot).'''
    value = container[key]
    while isinstance(value, (CommentedMap, CommentedSeq)) and value and not value.fa.flow_style():
        container = value
        key = list(value)[-1] if isinstance(value, CommentedMap) else len(value) - 1
        value = container[key]
    return container, key, 2 if isinstance(container, CommentedMap) else 0


def _read_tail(leaf):
    '''Split the text following a leaf into (end-of-line comment, lines below).'''
    container, key, slot = leaf
    item = container.ca.items.get(key)
    token = item[slot] if item else None
    if not isinstance(token, CommentToken):
        return '', []
    if isinstance(container[key], (LiteralScalarString, FoldedScalarString)):
        # nothing can follow a block scalar on its line; the first indent is separate
        return '', (' ' * token.start_mark.column + token.value).splitlines()
    eol, _, below = token.value.partition('\n')
    return eol, below.splitlines()


def _write_tail(leaf, eol, lines):
    container, key, slot = leaf
    item = container.ca.items.setdefault(key, [None, None, None, None])
    column = item[slot].start_mark.column if isinstance(item[slot], CommentToken) else 0
    if not eol and not lines:
        item[slot] = None
        return
    text = ''.join(line + '\n' for line in lines)
    if isinstance(container[key], (LiteralScalarString, FoldedScalarString)):
        column = _indent(lines[0])
        text = text.lstrip(' ')
    else:
        text = eol + '\n' + text
    item[slot] = CommentToken(text, CommentMark(column))


def _indent(line):
    return len(line) - len(line.lstrip())


def _split_deeper(lines, column):
    '''Split off leading lines that still belong to a more indented block.'''
    split = 0
    for index, line in enumerate(lines):
        if line.strip() and _indent(line) > column:
            split = index + 1
    return lines[:split], lines[split:]


def _token_lines(tokens):
    '''Source lines of comment tokens; a token leaves out its first indent.'''
    return [
        ' ' * token.start_mark.column + line if index == 0 and line else line
        for token in tokens or ()
        for index, line in enumerate(token.value.splitlines())
    ]


def _prepend_lines(parent, key, lines):
    item = parent.ca.items.setdefault(key, [None, None, None, None])
    item[1] = _comment_tokens(lines) + (item[1] or [])


def _comment_tokens(lines):
    return [CommentToken(line.strip() + '\n', CommentMark(_indent(line))) for line in lines]


def _split_attached(lines):
    '''Split comments above a key into (unrelated, attached).

    A block separated from the key's own comment by a blank line, such as a
    section heading, is unrelated.
    '''
    start = len(lines)
    while start and not lines[start - 1].strip():
        start -= 1
    while start and lines[start - 1].strip():
        start -= 1
    return lines[:start], lines[start:]


def _attach_comments(parent, aliases):
    if not isinstance(parent, CommentedMap) or parent.fa.flow_style():
        return
    positions = parent.lc.data or {}
    keys = [key for key in parent if key in positions]
    for key in keys:
        if (id(parent), key) in aliases and parent.ca.items.get(key):
            # ruamel lists the comments at the anchor here once more
            parent.ca.items[key][2:] = [None, None]

    for previous, key in zip(keys, keys[1:]):
        if (id(parent), previous) in aliases:
            continue  # what follows an alias is on the next key already
        leaf = _last_leaf(parent, previous)
        eol, below = _read_tail(leaf)
        deeper, above_key = _split_deeper(below, positions[key][1])
        if any(line.strip() for line in above_key):
            _write_tail(leaf, eol, deeper)
            _prepend_lines(parent, key, above_key)

    for key in keys:
        child = parent[key]
        if not isinstance(child, CommentedMap) or child.fa.flow_style():
            continue
        first = next((name for name in child if name in (child.lc.data or {})), None)
        item = parent.ca.items.get(key)
        if (id(parent), key) in aliases:
            continue
        if first is not None and item and _has_merge(child) and not getattr(child.merge, 'merge_pos', 0):
            # the comments are above `<<`, which is not a key and keeps them
            if item[3] and item[3][0].start_mark.line == positions[key][0]:
                item[2], item[3] = item[3][0], item[3][1:] or None
        elif first is not None and item:
            if item[3]:
                tokens = list(item[3])
                item[3] = None
                if tokens[0].start_mark.line == positions[key][0]:
                    # follows the anchor or tag on the key's own line
                    eol, _, below = tokens[0].value.partition('\n')
                    item[2] = CommentToken(eol + '\n', tokens[0].start_mark)
                    tokens[0] = CommentToken(below, CommentMark(0))
                    if not below:
                        del tokens[0]
                lines = _token_lines(tokens)
                child.ca.comment = None
                _prepend_lines(child, first, lines)
            elif isinstance(item[2], CommentToken):
                eol, _, below = item[2].value.partition('\n')
                if below.strip():
                    item[2] = CommentToken(eol + '\n', item[2].start_mark)
                    child.ca.comment = None
                    _prepend_lines(child, first, below.splitlines())
        _attach_comments(child, aliases)


# anchor helpers
#
# ruamel gives every place that uses an anchor the same object, so an edit in one
# place would change all of them. A document keeps its anchors until an edit
# touches a shared block, and then every shared block is written out in full.
def _keep_anchors(document):
    '''Write anchors that nothing refers to as well.'''
    for _, _, value in _places(document):
        if isinstance(value, (CommentedMap, CommentedSeq)) and value.anchor.value:
            value.anchor.always_dump = True


def _places(node, seen=None):
    '''Every (container, key, value) in the order of the file, without what `<<` adds.'''
    seen = set() if seen is None else seen
    if not isinstance(node, (CommentedMap, CommentedSeq)) or id(node) in seen:
        return
    seen.add(id(node))
    if isinstance(node, CommentedMap):
        own = getattr(node, '_ok', node)
        items = [(key, value) for key, value in node.items() if key in own]
    else:
        items = list(enumerate(node))
    for key, value in items:
        yield node, key, value
        yield from _places(value, seen)


def _aliases(document):
    '''Every alias as (container, key, container with the anchor, key of the anchor).'''
    anchors = {}
    for parent, key, value in _places(document):
        anchor = value.yaml_anchor() if hasattr(value, 'yaml_anchor') else None
        if anchor is None or not anchor.value:
            continue
        if id(value) in anchors:
            yield (parent, key, *anchors[id(value)])
        else:
            anchors[id(value)] = parent, key


def _shared_nodes(document):
    '''The ids of mappings and lists that are used in more than one place.'''
    seen, shared = set(), set()

    def visit(node):
        if not isinstance(node, (CommentedMap, CommentedSeq)):
            return
        if id(node) in seen:
            shared.add(id(node))
            return
        seen.add(id(node))
        merged = _has_merge(node)
        for child in list(node.values() if isinstance(node, CommentedMap) else node):
            visit(child)
        if merged:
            # what a mapping gets with `<<` depends on the mapping it comes from
            shared.update(_merge_sources(node))

    visit(document)
    return shared


def _has_merge(node):
    return isinstance(node, CommentedMap) and bool(_merge_sources(node))


def _merge_sources(node):
    merge = getattr(node, 'merge', None) or ()
    if isinstance(getattr(merge, 'value', None), (list, tuple)):
        merge = merge.value
    sources = [item[1] if isinstance(item, tuple) else item for item in merge]
    return {id(source) for source in sources if isinstance(source, Mapping)}


def _independent(value):
    '''A copy that shares nothing with other places, and looks the same otherwise.'''
    if isinstance(value, CommentedMap):
        copy = CommentedMap()
        for key, item in value.items():
            copy[key] = _independent(item)
    elif isinstance(value, CommentedSeq):
        copy = CommentedSeq(_independent(item) for item in value)
    else:
        return value
    for attribute in (Comment.attrib, Format.attrib, LineCol.attrib, Tag.attrib):
        if hasattr(value, attribute):
            setattr(copy, attribute, deepcopy(getattr(value, attribute)))
    return copy


def _to_yaml(value, previous=None):
    '''Turn a config value into what is written to the file.'''
    if isinstance(value, Enum):
        return _enum_to_yaml(value, previous)
    if isinstance(value, PurePath):
        return value.as_posix()
    if isinstance(value, Mapping):
        # plain dicts cannot hold comments
        items = {key: _to_yaml(item) for key, item in value.items()}
        if not isinstance(value, CommentedMap):
            return CommentedMap(items)
        changed = [key for key in items if items[key] is not value[key]]
    elif isinstance(value, list):
        items = [_to_yaml(item) for item in value]
        changed = [index for index, item in enumerate(items) if item is not value[index]]
    else:
        return value
    if changed:
        value = deepcopy(value)
        for key in changed:
            value[key] = items[key]
    return value


def _enum_to_yaml(member, previous):
    # stay with names if the file used one, or if the value cannot be written
    values = [other.value for other in type(member)]
    by_name = isinstance(previous, str) and previous not in values
    if not by_name and isinstance(member.value, (str, int, float)):
        return member.value
    return member.name.lower() if by_name and previous.islower() else member.name


def _indentation(*documents):
    '''The (mapping, sequence, dash) indentation used in the given documents.'''
    mapping = sequence = None

    def visit(node):
        nonlocal mapping, sequence
        if isinstance(node, CommentedSeq):
            for item in node:
                visit(item)
        if not isinstance(node, CommentedMap) or node.fa.flow_style():
            return
        for key, position in (node.lc.data or {}).items():
            child = node.get(key)
            if not isinstance(child, (CommentedMap, CommentedSeq)) or not child or child.fa.flow_style():
                continue
            if isinstance(child, CommentedMap) and mapping is None and child.lc.data:
                # the position of the child itself is that of its anchor or tag, if it has one
                column = min(place[1] for place in child.lc.data.values())
                mapping = column - position[1] if column > position[1] else None
            elif isinstance(child, CommentedSeq) and sequence is None and child.lc.data:
                item = child.lc.data[0][1]
                # after an anchor or tag, the position of the first dash is not known
                dash = child.lc.col if child.lc.line != position[0] else max(item - 2, position[1])
                sequence = item - position[1], dash - position[1]
            visit(child)

    for document in documents:
        visit(document)
    return (mapping or 2, *(sequence or (2, 0)))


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


class _DefaultsMerger:
    '''
    Adds what a user's document is missing from the packaged defaults.

    The document is changed in place, so its key order and comments stay. New keys
    go next to the same neighbours as in the defaults and bring their comments.

    replaced: paths of sections the document replaces as a whole
    nullable: paths where null is a value, and not just a section left empty
    '''
    def __init__(self, document, defaults, indentation, replaced=(), nullable=()):
        self.document = document
        self.defaults = defaults
        self.indentation = indentation
        self.replaced = frozenset(replaced)
        self.nullable = frozenset(nullable)

    def is_needed(self):
        return self._is_needed(self.document, self.defaults, ())

    def _is_needed(self, node, defaults, parents):
        for key, default in defaults.items():
            path = (*parents, str(key))
            if key not in node or self._is_empty_section(node[key], default, path):
                return True
            if self._is_merged(node[key], default, path) and self._is_needed(node[key], default, path):
                return True
        return False

    def _is_merged(self, value, default, path):
        return (
            isinstance(value, Mapping) and isinstance(default, Mapping)
            and '.'.join(path) not in self.replaced
        )

    def _is_empty_section(self, value, default, path):
        '''Whether a key is written without the content that a section must have.'''
        if value is None:
            return isinstance(default, Mapping) and '.'.join(path) not in self.nullable
        return self._is_merged(value, default, path) and not value and bool(default)

    def merge(self):
        self._merge(self.document, self.defaults, (), None, False)

    def _merge(self, node, defaults, parents, following, in_flow):
        '''following: the (container, key) written after this node, or None at the end.'''
        in_flow = in_flow or bool(node.fa.flow_style())
        # read first, because comments move with the keys
        gaps = self._gaps(defaults)
        previous = _MISSING
        for key, default in defaults.items():
            path = (*parents, str(key))
            if key not in node:
                self._insert(node, defaults, key, previous, gaps.get(key, 0), len(parents), following, in_flow)
            elif self._is_empty_section(node[key], default, path):
                if '.'.join(path) in self.replaced:
                    default = CommentedMap()
                self._fill(node, defaults, key, default, len(parents), following, in_flow)
            elif self._is_merged(node[key], default, path):
                self._merge(node[key], default, path, self._after(node, key, following), in_flow)
            previous = key

    def _gaps(self, defaults):
        '''Blank lines above the keys that have no comment.'''
        gaps = {}
        keys = list(defaults)
        for previous, key in zip(keys, keys[1:]):
            below = _read_tail(_last_leaf(defaults, previous))[1]
            gaps[key] = len(below) if not any(line.strip() for line in below) else 0
        return gaps

    def _after(self, node, key, following):
        keys = list(node)
        index = keys.index(key) + 1
        return (node, keys[index]) if index < len(keys) else following

    def _column(self, node, depth):
        positions = node.lc.data or {}
        return next((positions[key][1] for key in node if key in positions), self.indentation[0] * depth)

    def _position(self, node, defaults, previous):
        keys = list(node)
        if previous is not _MISSING:
            return keys.index(previous) + 1
        neighbour = next((key for key in defaults if key in node), _MISSING)
        if neighbour is _MISSING:
            return len(keys)
        position = keys.index(neighbour)
        if position == 0 and node is self.document and (node.ca.comment or [None, None])[1]:
            return 1  # the file header must stay at the top, with the key below it
        return position

    def _insert(self, node, defaults, key, previous, gap, depth, following, in_flow):
        position = self._position(node, defaults, previous)
        if in_flow:
            node.insert(position, key, _without_comments(defaults[key]))
            return

        column = self._column(node, depth)
        default_column = self._column(defaults, depth)
        above, tail = [], []
        if position:
            # what follows the section, such as a blank line, must follow the new key
            before = list(node)[position - 1]
            leaf = _last_leaf(node, before)
            eol, below = _read_tail(leaf)
            inside, tail = _split_deeper(below, column)
            if tail:
                _write_tail(leaf, eol, inside)
            # a text block as the new value would swallow comments that are indented deeper
            above = self._take_deeper(self._after(node, before, following), column)

        item = defaults.ca.items.get(key) or [None, None, None, None]
        own = _token_lines(item[1])
        if defaults is self.defaults and key == next(iter(defaults)):
            header = (defaults.ca.comment or [None, None])[1]
            own = _split_attached(_token_lines(header))[1] + own
        own = own or [''] * gap
        while own and not position and not own[0].strip():
            own = own[1:]
        above += [
            ' ' * max(_indent(line) + column - default_column, 0) + line.strip() for line in own
        ]

        node.insert(position, key, defaults[key])
        node.ca.items[key] = [item[0], None, *item[2:]]
        self._end_with(node, key, default_column, tail)
        if above:
            _prepend_lines(node, key, above)

    def _fill(self, node, defaults, key, section, depth, following, in_flow):
        '''Give a section that was left empty its content.'''
        if in_flow or not section:
            node[key] = _without_comments(section)
            return
        column = self._column(node, depth)
        leaf = node, key, 2
        eol, below = _read_tail(leaf)
        if below:
            _write_tail(leaf, eol, [])
        inside, tail = _split_deeper(below, column)
        inside += self._take_deeper(self._after(node, key, following), column)
        node[key] = section
        self._end_with(node, key, self._column(defaults, depth), tail)
        if inside:
            _prepend_lines(section, next(iter(section)), inside)

    def _end_with(self, node, key, default_column, tail):
        '''Replace what followed a key in the defaults with what follows it in the document.'''
        leaf = _last_leaf(node, key)
        eol, below = _read_tail(leaf)
        if below or tail:
            _write_tail(leaf, eol, _split_deeper(below, default_column)[0] + tail)

    def _take_deeper(self, following, column):
        '''Remove and return comments of an empty section, which ruamel keeps on the next key.'''
        if following:
            node, key = following
            item = node.ca.items.get(key)
            tokens = item[1] if item else None
        else:
            tokens = self.document.ca.end
        deeper, rest = _split_deeper(_token_lines(tokens), column)
        if not deeper:
            return []
        if following:
            item[1] = None
            _prepend_lines(node, key, rest)
            item[1] = item[1] or None
        else:
            self.document.ca.end = _comment_tokens(rest)
        return deeper


def _without_comments(value):
    if isinstance(value, Mapping):
        return CommentedMap((key, _without_comments(item)) for key, item in value.items())
    if isinstance(value, list):
        return CommentedSeq(_without_comments(item) for item in value)
    return value


def _type_name(annotation):
    if isinstance(annotation, type) and not get_args(annotation):
        return annotation.__name__
    return str(annotation).replace('typing.', '')


def _validation_error(path, expected, value):
    if not isinstance(expected, str):
        expected = _type_name(expected)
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


def _allows_none(annotation):
    return annotation is type(None) or (
        get_origin(annotation) in _UNION_ORIGINS and type(None) in get_args(annotation)
    )


def _accepts_none(annotation):
    return annotation is Any or annotation is object or _allows_none(annotation)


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

    if annotation in (Path, PurePath) and isinstance(value, str):
        return annotation(value)

    if origin is list or annotation is list:
        if not isinstance(value, list):
            raise _validation_error(path, annotation, value)
        if not args:
            return value
        converted = [convert_value(item, args[0], f'{path}[{index}]') for index, item in enumerate(value)]
        if all(new is old for new, old in zip(converted, value)):
            return value
        result = deepcopy(value)
        for index, item in enumerate(converted):
            result[index] = item
        return result

    if origin is dict or annotation is dict:
        if not isinstance(value, Mapping):
            raise _validation_error(path, annotation, value)
        if len(args) < 2:
            return value
        converted = {
            convert_value(key, args[0], f'{path}.<key>'):
            convert_value(item, args[1], f'{path}.{key}')
            for key, item in value.items()
        }
        if list(converted) != list(value):
            return converted
        if all(converted[key] is value[key] for key in value):
            return value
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


def _fallback(fallbacks, name, annotation, path):
    '''The converted fallback of a field, or _MISSING.'''
    if not fallbacks or not hasattr(fallbacks, name):
        return _MISSING
    return convert_value(deepcopy(getattr(fallbacks, name)), annotation, path)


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
        if name.startswith('_'):
            # copy and pickle probe for these before _schema exists
            raise AttributeError(name)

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
    def __init__(self, config, schema, document, runtime_path, annotations, indentation=(2, 2, 0), content=b''):
        self.config = config
        self.schema = schema
        self.document = document
        self.runtime_path = runtime_path
        self.indentation = indentation
        self.content = content  # the file as it was last read or written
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
        self.removed_fields = set()

    def _separate(self, path=None):
        '''Write shared blocks out in full if an edit of a path, or of anything, would touch them.'''
        shared = _shared_nodes(self.document)
        if not shared:
            return
        if path is not None:
            node = self.document
            touched = False
            for part in self._parts(path):
                node = node.get(part) if isinstance(node, Mapping) else None
                touched = touched or id(node) in shared
            if not touched:
                return
        for key in list(self.document):
            self.document[key] = _independent(self.document[key])
        _attach_comments(self.document, set())

    def _parts(self, path):
        if not isinstance(path, str) or not path or any(not part for part in path.split('.')):
            raise ValueError('Config paths must be non-empty dotted strings')
        return path.split('.')

    def _parent(self, path, create=False):
        parts = self._parts(path)
        current = self.document
        for part in parts[:-1]:
            if current.get(part) is None and create:
                current[part] = CommentedMap()  # missing, or `part:` left empty
            elif part not in current:
                raise KeyError(path)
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

    def _store(self, path, value, position=None):
        '''Write a value and reload the fields it affects, or change nothing.'''
        self._separate(path)
        parent, key = self._parent(path)
        field_name = self.path_fields.get(path)
        if field_name:
            value = convert_value(value, self.field_types[field_name], path)

        existed = key in parent
        previous = parent.get(key)
        value = _to_yaml(value, previous)
        if not parent and parent is not self.document:
            parent.fa.set_block_style()
        if position is not None:
            parent.insert(position, key, value)
        else:
            parent[key] = self._styled(previous, value)
        try:
            self._sync_fields(path)
        except ConfigValidationError:
            if existed:
                parent[key] = previous
            else:
                del parent[key]
            raise
        return getattr(self.config, field_name) if field_name else parent[key]

    def _styled(self, previous, value):
        if isinstance(previous, ScalarString) and isinstance(value, str):
            return type(previous)(value)
        return value

    def _sync_fields(self, path):
        '''Reload every field at, inside or around an edited path.'''
        values = {}
        is_shared = bool(_shared_nodes(self.document))
        for name, field_path in self.field_paths.items():
            if not (
                f'{field_path}.'.startswith(f'{path}.') or f'{path}.'.startswith(f'{field_path}.')
            ):
                continue
            value = deep_get(self.document, field_path, _MISSING)
            if value is _MISSING:
                # as if the file was loaded without the key
                value = self._fallback(name)
                values[name] = None if value is _MISSING else value
            else:
                if is_shared:
                    value = _independent(value)
                values[name] = convert_value(value, self.field_types[name], field_path)
                self.removed_fields.discard(name)
        for name, value in values.items():
            object.__setattr__(self.config, name, value)

    def _fallback(self, name):
        return _fallback(
            self.config.fallbacks, name, self.field_types[name], self.field_paths[name]
        )

    def _stays_removed(self, name, path, value):
        '''Whether a key was removed and its field was not set to something else since.'''
        return name in self.removed_fields and not self._exists(path) and value == self._fallback(name)

    def _is_unchanged(self, path, value, annotation):
        try:
            current = convert_value(self._get(path), annotation, path)
        except (KeyError, ConfigValidationError):
            return False
        return type(current) is type(value) and current == value

    def _next_key(self, parent, key):
        '''The key written after this one and everything nested in it, if any.'''
        path = self._path_for_parent(parent)
        while True:
            keys = list(parent)
            index = keys.index(key) + 1
            if index < len(keys):
                return parent, keys[index]
            if not path:
                return None
            *path, key = path
            parent = self.document
            for part in path:
                parent = parent[part]

    def _append_after(self, parent, key, lines):
        '''Write lines below a key and everything nested in it.'''
        leaf = _last_leaf(parent, key)
        eol, below = _read_tail(leaf)
        _write_tail(leaf, eol, below + lines)

    def _validate_blank_lines(self, *values):
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in values):
            raise ValueError('blank_lines_before and blank_lines_after must be non-negative integers')

    def _comment(self, parent, key, text, blank_lines_before=0, blank_lines_after=0):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        before = ('\n' * blank_lines_before) + str(text) + ('\n' * (blank_lines_after + 1))
        indent = self._depth_indent(parent)
        parent.yaml_set_comment_before_after_key(key, before=before, indent=indent)

    def _blank_lines_before(self, parent, key, count):
        self._validate_blank_lines(count)
        if count:
            indent = self._depth_indent(parent)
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

        self._append_after(parent, key, [''] * count)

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
        return self._store(path, value)

    def add_key(self, path, value, comment=None, blank_lines_before=0, blank_lines_after=0):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        self._separate(None if blank_lines_after else path)
        parent, key = self._parent(path)
        if key in parent:
            raise KeyError(f'Config key already exists: {path}')
        value = self._store(path, value)
        if comment is not None:
            self._comment(parent, key, comment, blank_lines_before, blank_lines_after)
        else:
            self._blank_lines_before(parent, key, blank_lines_before)
        self._blank_lines_after(parent, key, blank_lines_after)
        return value

    def insert_key(
        self, path, value, before=None, after=None, comment=None,
        blank_lines_before=0, blank_lines_after=0,
    ):
        self._validate_blank_lines(blank_lines_before, blank_lines_after)
        if (before is None) == (after is None):
            raise ValueError('Provide exactly one of before or after')
        self._separate(None if blank_lines_after else path)
        parent, key = self._parent(path)
        if key in parent:
            raise KeyError(f'Config key already exists: {path}')
        anchor = before if before is not None else after
        anchor_parent, anchor_key = self._parent(anchor)
        if parent is not anchor_parent or anchor_key not in parent:
            raise ValueError('The insertion anchor must be an existing sibling key')
        keys = list(parent)
        position = keys.index(anchor_key) + (1 if after is not None else 0)
        value = self._store(path, value, position=position)
        if comment is not None:
            self._comment(parent, key, comment, blank_lines_before, blank_lines_after)
        else:
            self._blank_lines_before(parent, key, blank_lines_before)
        self._blank_lines_after(parent, key, blank_lines_after)
        return value

    def remove_key(self, path):
        if not self._exists(path):
            raise KeyError(path)
        self._separate()
        parent, key = self._parent(path)
        value = parent[key]
        following = self._next_key(parent, key)
        parent_path = self._path_for_parent(parent)
        keys = list(parent)
        index = keys.index(key)

        # comments that describe something else stay in the file
        column = self._column(parent, key)
        _, below = _split_deeper(_read_tail(_last_leaf(parent, key))[1], column)
        above = _token_lines((parent.ca.items.get(key) or [None, None])[1])
        lines = _split_attached(above)[0] + below
        parent.ca.items.pop(key, None)

        del parent[key]
        if not parent and parent is not self.document:
            # block style would write `{}` on its own line, which is not valid YAML
            parent.fa.set_flow_style()
        if any(line.strip() for line in lines):
            if index > 0:
                self._append_after(parent, keys[index - 1], lines)
            elif following:
                _prepend_lines(*following, lines)
            elif parent_path:
                holder = self.document
                for part in parent_path[:-1]:
                    holder = holder[part]
                self._append_after(holder, parent_path[-1], lines)

        # an indented comment would become text of a block scalar above it
        end = self.document.ca.end
        if following:
            next_parent, next_key = following
            item = next_parent.ca.items.get(next_key)
            if item and item[1]:
                column = self._column(next_parent, next_key)
                above = _token_lines(item[1])
                item[1] = None
                _prepend_lines(next_parent, next_key, [
                    ' ' * min(_indent(line), column) + line.strip() for line in above
                ])
        elif end:
            self.document.ca.end = [
                CommentToken(line.strip() + '\n', CommentMark(0))
                for token in end for line in token.value.splitlines()
            ]
        self.removed_fields.update(
            name for name, field_path in self.field_paths.items()
            if f'{field_path}.'.startswith(f'{path}.')
        )
        self._sync_fields(path)
        return value

    def _depth_indent(self, parent):
        return self.indentation[0] * len(self._path_for_parent(parent))

    def _column(self, parent, key):
        position = (parent.lc.data or {}).get(key)
        return position[1] if position else self._depth_indent(parent)

    def add_comment(self, path, text, blank_lines_before=0, blank_lines_after=0):
        self._separate(path)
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
        self._separate()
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
            indent = ' ' * self._depth_indent(parent)
            self._append_after(parent, key, [
                *[''] * blank_lines_before,
                *(f'{indent}# {line}' for line in str(text).splitlines()),
                *[''] * blank_lines_after,
            ])

    def remove_comment(self, path, text=None):
        self._separate()
        parent, key = self._parent(path)
        if key not in parent:
            raise KeyError(path)
        if not isinstance(parent, CommentedMap):
            raise TypeError('Comments can only be edited on YAML mappings')
        item = parent.ca.items.get(key) or [None, None, None, None]
        above = item[1] or []

        if text is None:
            unrelated, attached = _split_attached(_token_lines(above))
            eol = item[2].value.partition('\n')[0] if isinstance(item[2], CommentToken) else ''
            if not attached and not eol.strip():
                raise KeyError(f'No comment found for: {path}')
            item[1] = None
            if unrelated:
                _prepend_lines(parent, key, unrelated)
            self._replace_eol(parent, key, item, lambda line: False)
            return

        def normalize(line):
            return line.strip().lstrip('#').strip()

        wanted = {normalize(line) for line in str(text).splitlines()} - {''}
        found = set()

        def keep(line):
            if normalize(line) in wanted:
                found.add(normalize(line))
                return False
            return True

        item[1] = self._filter_tokens(above, keep) or None
        self._replace_eol(parent, key, item, keep)
        leaf = _last_leaf(parent, key)
        eol, below = _read_tail(leaf)
        kept = [line for line in below if keep(line)]
        if kept != below:
            _write_tail(leaf, eol, kept)
        header = self.document.ca.comment
        if parent is self.document and header and header[1] and next(iter(parent)) == key:
            # above the first key ruamel cannot tell a comment from a file header
            header[1] = self._filter_tokens(header[1], keep)

        if not found:
            raise KeyError(f'Comment not found for: {path}')

    def _filter_tokens(self, tokens, keep):
        kept = []
        for token in tokens:
            lines = token.value.splitlines()
            remaining = [line for line in lines if keep(line)]
            if remaining == lines:
                kept.append(token)
            elif any(line.strip() for line in remaining):
                kept.append(CommentToken('\n'.join(remaining) + '\n', token.start_mark))
        return kept

    def _replace_eol(self, parent, key, item, keep):
        '''Drop the comment on the key's own line unless keep() accepts it.'''
        token = item[2]
        if not isinstance(token, CommentToken):
            return
        if isinstance(parent[key], (LiteralScalarString, FoldedScalarString)):
            return
        eol, _, below = token.value.partition('\n')
        if not eol.strip() or keep(eol):
            return
        item[2] = CommentToken('\n' + below, token.start_mark) if below else None
        comment = getattr(getattr(parent[key], 'ca', None), 'comment', None)
        if comment and comment[0] is token:
            comment[0] = item[2]

    def save(self, overwrite=False):
        '''
        Check and write the file.

        Raises ConfigChangedError if somebody else changed the file since it was
        read, unless overwrite is set.
        '''
        updates = []
        for field_name, path in self.field_paths.items():
            if path and hasattr(self.config, field_name):
                value = getattr(self.config, field_name)
                annotation = self.field_types[field_name]
                if value is None and not _allows_none(annotation):
                    raise ConfigValidationError(
                        path, _type_name(annotation), value, 'missing required value'
                    )
                if self._is_unchanged(path, value, annotation):
                    continue  # leave untouched values exactly as written
                if self._stays_removed(field_name, path, value):
                    continue
                if self._exists(path) or value is not None:
                    updates.append((field_name, path, convert_value(value, annotation, path)))
        for field_name, path, value in updates:
            self._separate(path)
            parent, key = self._parent(path, create=True)
            previous = parent.get(key)
            parent[key] = self._styled(previous, _to_yaml(value, previous))
        for _, path, _ in updates:
            self._sync_fields(path)  # other fields may contain the same key
        stream = StringIO()
        _dump_yaml(self.document, stream, self.indentation)
        target = os.path.realpath(self.runtime_path)  # keep a symlinked config a symlink
        directory = os.path.dirname(target)
        newline = '\r\n' if b'\r\n' in self.content else '\n'
        content = stream.getvalue().replace('\n', newline).encode('utf-8')
        existing_mode = current = None
        try:
            existing_mode = stat.S_IMODE(os.stat(target).st_mode)
            with open(target, 'rb') as config_file:
                current = config_file.read()
        except FileNotFoundError:
            pass
        if current not in (None, content, self.content) and not overwrite:
            if content == self.content:
                return self.runtime_path  # nothing to write, so nothing gets lost
            raise ConfigChangedError(self.runtime_path)
        if current == content:
            self.content = content
            return self.runtime_path

        descriptor, temporary_path = tempfile.mkstemp(
            prefix='.mapres-', suffix='.yaml', dir=directory
        )
        try:
            with os.fdopen(descriptor, 'wb') as config_file:
                config_file.write(content)
                config_file.flush()
                os.fsync(config_file.fileno())
            if existing_mode is not None:
                os.chmod(temporary_path, existing_mode)
            os.replace(temporary_path, target)
        except Exception:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise
        self.content = content
        return self.runtime_path

    def reload(self):
        # load first, so an invalid file leaves the current values in place
        fresh = loadConfig(self.schema, self.runtime_path)
        fresh._config_editor.config = self.config
        vars(self.config).update(vars(fresh))

    def with_yaml_paths(self, values):
        '''Add every field under its YAML path, next to its field name.'''
        tree = dict(values)
        created = {id(tree)}
        for name, path in sorted(self.field_paths.items(), key=lambda item: len(item[1])):
            *parents, last = path.split('.')
            node = tree
            for part in parents:
                if part not in node:
                    node[part] = {}
                    created.add(id(node[part]))
                node = node[part]
                if id(node) not in created:
                    break  # a value of another field, which already contains this one
            else:
                node.setdefault(last, values.get(name))
        return tree


# main loader
def loadConfig(schema, runtime_path: Optional[str] = None):
    '''
    Loads a config dataclass using:
    - schema.__user_config_path__ for runtime file
    - schema.__default_config_path__ for packaged default
    - schema.__replace_defaults__ for sections of the packaged default that the
      runtime file replaces as a whole
    - dataclass defaults as YAML key paths (mode='config')
    - fallback values from a `fallbacks` class nested in the schema or defined
      in its module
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
            shutil.copyfile(abs_default, abs_runtime)
        else:
            open(abs_runtime, 'a').close()  # create empty file

    mode = getattr(schema, '__mode__', None)
    try:
        annotations = get_type_hints(schema)
    except (NameError, TypeError):
        annotations = {}

    # 4. Load the runtime file, then add what only the packaged defaults have.
    with open(abs_runtime, 'rb') as f:
        # read before parsing: a change in between is then noticed by save()
        content = f.read()
    raw = load_yaml(abs_runtime)
    defaults = load_yaml(abs_default) if abs_default and os.path.exists(abs_default) else CommentedMap()
    indentation = _indentation(raw, defaults)
    replaced = getattr(schema, '__replace_defaults__', ())
    merger = _DefaultsMerger(
        raw, _independent(defaults), indentation,
        replaced=[replaced] if isinstance(replaced, str) else replaced,
        nullable=[
            f.default for f in fields(schema)
            if isinstance(f.default, str) and _accepts_none(annotations.get(f.name, f.type))
        ],
    )
    if not raw:
        raw = merger.defaults
    elif _has_merge(raw) or merger.is_needed():
        if _shared_nodes(raw):
            raw = merger.document = _independent(raw)
            _attach_comments(raw, set())
        merger.merge()
    is_shared = bool(_shared_nodes(raw))
    values = {}

    # 5. Load fallback class from the schema, or from the same module
    fallbacks = getattr(schema, 'fallbacks', None)
    if not isinstance(fallbacks, type):
        module = importlib.import_module(schema.__module__)
        fallbacks = getattr(module, 'fallbacks', None)

    # 6. Map YAML → dataclass fields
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
            if is_shared:
                yaml_value = _independent(yaml_value)
            values[f.name] = convert_value(yaml_value, annotation, yaml_path)
        else:
            # fallback from fallback class
            fallback = _fallback(fallbacks, f.name, annotation, yaml_path)
            if fallback is not _MISSING:
                values[f.name] = fallback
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
    config._config_editor = ConfigEditor(
        config, schema, raw, abs_runtime, annotations, indentation, content
    )

    return config
