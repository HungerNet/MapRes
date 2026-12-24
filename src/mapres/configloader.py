import importlib
import os
import re
import shutil
import stat
import tempfile
import warnings
from collections.abc import Mapping
from copy import deepcopy
from enum import Enum
from io import StringIO
from pathlib import PurePath
from threading import RLock
from typing import NamedTuple, Optional, Type, TypeVar

from ruamel.yaml import YAML
from ruamel.yaml.comments import Comment, CommentedMap, CommentedSeq, Format, LineCol, Tag
from ruamel.yaml.error import CommentMark, YAMLError
from ruamel.yaml.scalarstring import FoldedScalarString, LiteralScalarString, ScalarString
from ruamel.yaml.tokens import CommentToken

from .datamap import DataMap
from .exceptions import (
    ConfigChangedError, ConfigSyntaxError, ConfigValidationError, ConfigWarning,
)
from .schema import (
    MISSING, accepts_none, allows_none, convert_value, deep_get, holds_sections, is_same,
    is_section, origin, read_fields, schema_fields, set_origin, type_name, unknown_keys,
)


T = TypeVar('T')


# yaml helpers
def load_yaml(path: str, name: Optional[str] = None) -> dict:
    '''
    Loads a YAML mapping. An empty file is an empty mapping.

    name: what to call the file in errors
    '''
    name = name or path
    with open(path, 'rb') as f:
        content = f.read()
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        line = content.count(b'\n', 0, exc.start) + 1
        raise ConfigSyntaxError(name, 'the file is not valid UTF-8', line) from None
    try:
        data = _yaml().load(text.replace('\r\n', '\n').replace('\r', '\n'))
    except YAMLError as exc:
        error = _syntax_error(name, exc)
    else:
        error = None
    if error:
        raise error  # without ruamel's error, which would show values of the file
    if data is None:
        return CommentedMap()
    if not isinstance(data, Mapping):
        # returning {} here would let save() overwrite the file's contents
        raise ConfigValidationError(
            name, 'mapping', data, 'the top level must be a mapping of keys to values'
        )
    _keep_anchors(data)
    _attach_comments(data, {(id(parent), key) for parent, key, *_ in _aliases(data)})
    return data


def _syntax_error(name, exc):
    mark = getattr(exc, 'problem_mark', None) or getattr(exc, 'context_mark', None)
    reason = getattr(exc, 'problem', None) or 'the file is not valid YAML'
    # a duplicate key is reported with its values
    reason = re.sub(r' with value .*', '', reason, flags=re.S)
    context = getattr(exc, 'context', None)
    start = getattr(exc, 'context_mark', None)
    if context and start and 'end of stream' in reason:
        reason = f'{context}, but the file ends before it is complete'
        mark = start
    elif context and start and 'stream end' in reason:
        reason = f'{context}, but the file ends before the closing bracket'
        mark = start
    elif context and context.startswith('while parsing a flow') and start.line != mark.line:
        reason += f' ({context} that starts in line {start.line + 1})'
    if "'\\t'" in reason:
        reason = 'tabs cannot be used for indentation, use spaces'
    return ConfigSyntaxError(name, reason, mark.line + 1 if mark else None)


def _line_of(document, path):
    '''The line of a path such as `servers[0].port`, or of the closest section that has it.'''
    line = None
    node = document
    while path:
        if isinstance(node, CommentedSeq):
            match = re.match(r'\[(\d+)\]', path)
            key = int(match.group(1)) if match else None
            if key is None or key >= len(node):
                break
            path = path[match.end():]
        elif isinstance(node, CommentedMap):
            path = path[1:] if path.startswith('.') else path
            matches = [
                key for key in node
                if path.startswith(str(key)) and path[len(str(key)):][:1] in ('', '.', '[', ' ')
            ]
            if not matches:
                break
            key = max(matches, key=lambda key: len(str(key)))
            path = path[len(str(key)):]
        else:
            break
        position = (node.lc.data or {}).get(key)
        line = position[0] + 1 if position else line
        node = node[key]
    return line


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


def _read_top(parent, key):
    '''(end-of-line comment, lines above the first item) of a list or an empty value.'''
    item = parent.ca.items.get(key) or [None, None, None, None]
    eol, lines = '', []
    if isinstance(item[2], CommentToken):
        eol, _, below = item[2].value.partition('\n')
        lines = below.splitlines()
    tokens = list(item[3] or ())
    position = (parent.lc.data or {}).get(key)
    if tokens and position and getattr(tokens[0].start_mark, 'line', None) == position[0]:
        eol, _, below = tokens.pop(0).value.partition('\n')  # behind an anchor or tag
        lines += below.splitlines()
    return eol, lines + _token_lines(tokens)


def _write_top(parent, key, eol, lines):
    '''Like ruamel, keep the comments on the key and on the list.'''
    old = parent.ca.items.get(key) or [None, None, None, None]
    column = old[2].start_mark.column if isinstance(old[2], CommentToken) else 0
    if eol.strip():
        text = ''.join(line + '\n' for line in [eol, *lines])
        comments = [CommentToken(text, CommentMark(column)), None]
    else:
        comments = [None, _comment_tokens(lines) or None]
    parent.ca.items[key] = [*old[:2], *comments]
    if isinstance(parent[key], CommentedSeq):
        parent[key].ca.comment = comments if any(comments) else None


def _shift(lines, by):
    return [' ' * max(_indent(line) + by, 0) + line.strip() if line.strip() else '' for line in lines]


def _shift_column(token, eol, by):
    '''Keep the distance between a value and the comment behind it.'''
    if eol.strip() and isinstance(token, CommentToken):
        token.start_mark = CommentMark(max(token.start_mark.column + by, 0))


def _shift_comments(node, by):
    '''Indent the comments inside a value that moves to another depth.'''
    if not by or not isinstance(node, (CommentedMap, CommentedSeq)):
        return

    slot = 2 if isinstance(node, CommentedMap) else 0
    for key, item in node.ca.items.items():
        if item[1]:
            item[1] = _comment_tokens(_shift(_token_lines(item[1]), by))
        eol, below = _read_tail((node, key, slot))
        if below:
            _write_tail((node, key, slot), eol, _shift(below, by))
        _shift_column(item[slot], eol, by)
    for value in node.values() if isinstance(node, CommentedMap) else node:
        _shift_comments(value, by)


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
    if is_section(value):
        return _new_section(value)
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


def _new_section(section):
    '''A mapping for a section object that is not in the file yet.'''
    result = CommentedMap()
    env = origin(section).env
    for field in schema_fields(type(section)):
        value = getattr(section, field.name)
        if value is None or not field.path:
            continue
        if field.name in env and is_same(value, env[field.name]):
            continue
        if is_same(value, field.fallback()):
            continue  # defaults stay in the code
        node = result
        *parents, last = field.path.split('.')
        for part in parents:
            node = node.setdefault(part, CommentedMap())
        node[last] = _to_yaml(value)
    return result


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
        previous = MISSING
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
        if previous is not MISSING:
            return keys.index(previous) + 1
        neighbour = next((key for key in defaults if key in node), MISSING)
        if neighbour is MISSING:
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
        above += _shift(own, column - default_column)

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

    def fill(self, node, key, section, depth, following):
        '''Give an empty section content that does not come from the defaults.'''
        self._fill(node, CommentedMap(), key, section, depth, following, bool(node.fa.flow_style()))

    def append(self, node, key, value, item=None, following=False):
        '''Add a key at the end of a section, above the comments that end it.'''
        if node.fa.flow_style() and node:
            node[key] = _without_comments(value)
            return
        if not node:
            node.fa.set_block_style()
        addition = CommentedMap({key: value})
        if item:
            addition.ca.items[key] = [item[0], None, *item[2:]]
        keys = list(node)
        previous = keys[-1] if keys else MISSING
        self._insert(node, addition, key, previous, 0, 0, following, False)
        if item and item[1]:
            _prepend_lines(node, key, _token_lines(item[1]))

    def _take_deeper(self, following, column):
        '''Remove and return comments of an empty section, which ruamel keeps on the next key.'''
        if following is False:
            return []  # not known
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


# Windows cannot replace a file while a watcher in another thread reads it
FILE_LOCK = RLock()


class ConfigEditor:
    def __init__(
        self, config, schema, document, runtime_path, fields, indentation=(2, 2, 0), content=b'',
        env=None,
    ):
        self.config = config
        self.schema = schema
        self.document = document
        self.runtime_path = runtime_path
        self.indentation = indentation
        self.content = content  # the file as it was last read or written
        self.env = env or {}  # values of fields that the environment decides
        self.fields = {field.name: field for field in fields if field.path}
        self.field_paths = {name: field.path for name, field in self.fields.items()}
        self.path_fields = {path: name for name, path in self.field_paths.items()}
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
            value = self.fields[field_name].convert(value)

        existed = key in parent
        previous = parent.get(key)
        comments = parent.ca.items.get(key)
        value = _to_yaml(value, previous)
        if not parent and parent is not self.document:
            parent.fa.set_block_style()
        if position is not None:
            parent.insert(position, key, value)
        else:
            self._replace(parent, key, self._styled(previous, value))
        try:
            self._sync_fields(path)
        except ConfigValidationError:
            if existed:
                parent[key] = previous
                if comments:
                    parent.ca.items[key] = comments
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
            if name in self.env:
                if field_path != path:
                    continue
                del self.env[name]  # set by the program
            if not (
                f'{field_path}.'.startswith(f'{path}.') or f'{path}.'.startswith(f'{field_path}.')
            ):
                continue
            value = deep_get(self.document, field_path, MISSING)
            if value is MISSING:
                # as if the file was loaded without the key
                value = self._fallback(name)
                values[name] = None if value is MISSING else value
            else:
                if is_shared:
                    value = _independent(value)
                values[name] = self.fields[name].convert(value)
                self.removed_fields.discard(name)
        for name, value in values.items():
            current = getattr(self.config, name, None)
            if holds_sections(value) and is_same(current, value):
                continue  # the program may still hold these objects
            object.__setattr__(self.config, name, value)

    def _fallback(self, name):
        return self.fields[name].fallback()

    def _stays_removed(self, name, path, value):
        '''Whether a key was removed and its field was not set to something else since.'''
        return name in self.removed_fields and not self._exists(path) and value == self._fallback(name)

    def _is_unchanged(self, field, value):
        try:
            current = field.convert(self._get(field.path))
        except (KeyError, ConfigValidationError):
            return False
        return is_same(current, value)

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
        parts = self._parts(path)
        if self._exists(path):
            raise KeyError(f'Config key already exists: {path}')
        depth = next(
            (depth for depth in range(1, len(parts))
             if deep_get(self.document, '.'.join(parts[:depth])) is None),
            len(parts),
        )
        # sections that do not exist yet are added together with the key
        top = '.'.join(parts[:depth])
        self._separate(None if blank_lines_after else top)
        parent, key = self._parent(top)
        field_name = self.path_fields.get(path)
        if field_name:
            value = self.fields[field_name].convert(value)
        section = value
        for part in reversed(parts[depth:]):
            section = {part: section}
        self._store(top, section)
        if comment is not None:
            self._comment(parent, key, comment, blank_lines_before, blank_lines_after)
        else:
            self._blank_lines_before(parent, key, blank_lines_before)
        self._blank_lines_after(parent, key, blank_lines_after)
        return getattr(self.config, field_name) if field_name else self._get(path)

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
        self._remove(parent, key)
        self.removed_fields.update(
            name for name, field_path in self.field_paths.items()
            if f'{field_path}.'.startswith(f'{path}.')
        )
        self._sync_fields(path)
        return value

    def _remove(self, parent, key):
        '''Remove a key with its own comments, and keep those about something else.'''
        following = self._next_key(parent, key)
        parent_path = self._path_for_parent(parent)
        keys = list(parent)
        index = keys.index(key)

        # comments that describe something else stay in the file
        column = self._column(parent, key)
        _, below = _split_deeper(_read_tail(_last_leaf(parent, key))[1], column)
        above = _token_lines((parent.ca.items.get(key) or [None, None])[1])
        of_previous, above = _split_deeper(above, column)  # inside an empty section
        lines = of_previous + _split_attached(above)[0] + below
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
            else:
                self.document.ca.end = _comment_tokens(lines) + (self.document.ca.end or [])
                self.document.ca.comment = self.document.ca.comment or [None, []]  # or ruamel skips the end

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
    def move_key(self, path, new_path):
        '''Move or rename a key together with its value and comments.'''
        if not self._exists(path):
            raise KeyError(path)
        if path == new_path:
            return
        if self._exists(new_path):
            raise KeyError(f'Config key already exists: {new_path}')
        if f'{new_path}.'.startswith(f'{path}.'):
            raise ValueError('A key cannot be moved into itself')
        parts = self._parts(new_path)
        for index in range(1, len(parts)):
            section = deep_get(self.document, '.'.join(parts[:index]))
            if section is not None and not isinstance(section, Mapping):
                raise KeyError(new_path)
        field_name = self.path_fields.get(new_path)
        if field_name:
            self.fields[field_name].convert(self._get(path))

        self._separate()
        parent, key = self._parent(path)
        value = parent[key]
        if path.rpartition('.')[0] == new_path.rpartition('.')[0]:
            self._rename(parent, key, parts[-1])
        else:
            column = self._column(parent, key)
            item = parent.ca.items.get(key) or [None, None, None, None]
            above = _split_attached(_split_deeper(_token_lines(item[1]), column)[1])[1]
            header = self.document.ca.comment
            if parent is self.document and header and header[1] and next(iter(parent)) == key:
                # a comment below the file header belongs to the first key
                unrelated, attached = _split_attached(_token_lines(header[1]))
                if any(line.strip() for line in unrelated):
                    header[1] = _comment_tokens(unrelated)
                    above = attached + above
            leaf = _last_leaf(parent, key)
            comment = (parent.ca.items.get(key) or [None, None, None])[2]
            is_text = isinstance(value, (LiteralScalarString, FoldedScalarString))
            eol, inside = _read_tail((parent, key, 2)) if is_text else _read_top(parent, key)
            if leaf[0] is parent:
                inside = _split_deeper(inside, column)[0]  # the rest is about something else
            self._remove(parent, key)

            # sections that do not exist yet are added together with the key
            depth = 1
            while depth < len(parts) and isinstance(deep_get(self.document, '.'.join(parts[:depth])), Mapping):
                depth += 1
            target = deep_get(self.document, '.'.join(parts[:depth - 1])) if depth > 1 else self.document
            moved = CommentedMap({parts[-1]: value})
            by = self.indentation[0] * (len(parts) - 1) - column
            if leaf[0] is not parent:
                own_eol, below = _read_tail(leaf)
                _write_tail(leaf, own_eol, _split_deeper(below, column)[0])
            if eol.strip() or inside:
                if isinstance(value, CommentedSeq) and value and not value.fa.flow_style():
                    _write_top(moved, parts[-1], eol, _shift(inside, by))
                else:
                    _write_tail((moved, parts[-1], 2), eol, _shift(inside, by))
                new = moved.ca.items[parts[-1]][2]
                if isinstance(comment, CommentToken) and isinstance(new, CommentToken):
                    new.start_mark = CommentMark(comment.start_mark.column)
                    # the key can have another length
                    _shift_column(new, eol, by + len(str(parts[-1])) - len(str(key)))
            _shift_comments(value, by)
            if above:
                _prepend_lines(moved, parts[-1], _shift(above, by))
            for part in reversed(parts[depth - 1:-1]):
                moved = CommentedMap({part: moved})
            name = parts[depth - 1]
            following = self._following(target)
            merger = _DefaultsMerger(self.document, CommentedMap(), self.indentation)
            if name in target:
                # `section:` without content
                merger.fill(target, name, moved[name], depth - 1, following)
            else:
                merger.append(target, name, moved[name], moved.ca.items.get(name), following)
        for changed in (path, new_path):
            self._sync_fields(changed)

    def _following(self, node):
        '''What comes after a section: (container, key), or None at the end of the file.'''
        if node is self.document:
            return None
        path = self._path_for_parent(node)
        return self._next_key(self._parent('.'.join(map(str, path)))[0], path[-1])

    def _rename(self, parent, key, new_key):
        position = list(parent).index(key)
        value = parent[key]
        item = parent.ca.items.pop(key, None)
        place = (parent.lc.data or {}).pop(key, None)
        del parent[key]
        parent.insert(position, new_key, value)
        if item:
            parent.ca.items[new_key] = item
        if place:
            parent.lc.data[new_key] = place

    # section objects
    def _write(self, parent, key, value):
        '''Write a value, and change only what is different inside section objects.'''
        previous = parent[key] if key in parent else None
        if holds_sections(value):
            if is_section(value) and isinstance(previous, CommentedMap):
                self._write_section(previous, value)
                return
            if isinstance(value, Mapping) and isinstance(previous, CommentedMap):
                if self._write_sections(previous, value):
                    return
            if isinstance(value, list) and isinstance(previous, CommentedSeq):
                if previous and not previous.fa.flow_style() and all(map(is_section, value)):
                    self._write_list(parent, key, previous, value)
                    return
        if isinstance(value, list) and not value and self._is_block_of_sections(previous):
            self._write_list(parent, key, previous, [])
            return
        new = self._styled(previous, _to_yaml(value, previous))
        self._replace(parent, key, new)
        self._adopt(value, parent[key])

    def _replace(self, parent, key, new):
        '''Set a key, and keep the comments around its old value.'''
        previous = parent[key] if key in parent else None
        if new is previous or not isinstance(previous, CommentedSeq) or not isinstance(parent, CommentedMap):
            end = self._end_of(parent, key) if new is not previous else []
            parent[key] = new
        else:
            end = self._end_of(parent, key)
            eol, top = _read_top(parent, key)
            if isinstance(new, list) and new and not isinstance(new, CommentedSeq):
                new = CommentedSeq(new)
            parent[key] = new
            is_block = isinstance(new, CommentedSeq) and new and not new.fa.flow_style()
            if not previous.fa.flow_style() and previous:
                _write_top(parent, key, eol, top if is_block else [])
        if end and not _read_tail(_last_leaf(parent, key))[1]:
            self._append_after(parent, key, end)

    def _is_block_of_sections(self, node):
        return bool(
            isinstance(node, CommentedSeq) and not node.fa.flow_style()
            and all(isinstance(item, CommentedMap) for item in node)
        )

    def _end_of(self, parent, key):
        '''The lines behind a list or section that do not belong to it.'''
        if not isinstance(parent, CommentedMap) or not isinstance(parent.get(key), (CommentedMap, CommentedSeq)):
            return []
        leaf = _last_leaf(parent, key)
        if leaf[0] is parent:
            return []  # nothing inside that could hold them
        return _split_deeper(_read_tail(leaf)[1], self._column(parent, key))[1]

    def _adopt(self, value, node):
        '''Remember where new section objects are in the file.'''
        if is_section(value) and isinstance(node, CommentedMap):
            set_origin(value, node, origin(value).env)
        elif isinstance(value, list) and isinstance(node, list) and holds_sections(value):
            for item, child in zip(value, node):
                self._adopt(item, child)
        elif isinstance(value, Mapping) and isinstance(node, Mapping) and holds_sections(value):
            for name in value:
                self._adopt(value[name], node.get(name))

    def _append(self, node, key, value):
        _DefaultsMerger(self.document, CommentedMap(), self.indentation).append(node, key, value)

    def _write_section(self, node, section):
        env = origin(section).env
        for field in schema_fields(type(section)):
            value = getattr(section, field.name)
            if not field.path or (field.name in env and is_same(value, env[field.name])):
                continue
            current = deep_get(node, field.path, MISSING)
            if current is MISSING:
                if value is None or is_same(value, field.fallback()):
                    continue
            else:
                try:
                    if is_same(field.convert(current), value):
                        continue
                except ConfigValidationError:
                    pass
            target = node
            *parents, last = field.path.split('.')
            for part in parents:
                if not isinstance(target.get(part), Mapping):
                    self._replace_or_append(target, part, CommentedMap())
                target = target[part]
            if last in target:
                self._write(target, last, value)
            else:
                self._append(target, last, _to_yaml(value))
                self._adopt(value, target[last])
        set_origin(section, node, env)

    def _replace_or_append(self, node, key, value):
        if key in node:
            node[key] = value
        else:
            self._append(node, key, value)

    def _write_sections(self, node, sections):
        '''Write a mapping of names to section objects.'''
        if not all(type(name) in (str, int) for name in sections):
            return False
        for name in [name for name in node if name not in sections]:
            self._remove(node, name)
        for name, section in sections.items():
            if name in node:
                self._write(node, name, section)
            else:
                self._append(node, name, _to_yaml(section))
                self._adopt(section, node[name])
        return True

    def _write_list(self, parent, key, previous, sections):
        '''Write a list of section objects; each one keeps its comments when others change.'''
        nodes = list(previous)
        column = self.indentation[1]
        columns = previous.lc.data or {}
        # the comments above every item are stored behind the item before it
        header = (parent, key, 2) if isinstance(parent, CommentedMap) else ()
        eol, first = _read_top(parent, key) if header else ('', [])
        above = [first]
        for index, node in enumerate(nodes):
            leaf = _last_leaf(previous, index)
            own, below = _read_tail(leaf)
            column = columns[index][1] if index in columns else column
            inside, rest = _split_deeper(below, column - 1)
            if rest:
                _write_tail(leaf, own, inside)
            above.append(rest)
        end = above.pop()

        sources = self._match_items(nodes, sections)
        result, comments = [], []
        for section, source in zip(sections, sources):
            if source is not None:
                node = nodes[source]
                comments.append(above[source])
            else:
                old = origin(section).node
                node = _independent(old) if isinstance(old, CommentedMap) else None
                comments.append([])
            if node is None:
                node = _to_yaml(section)
                self._adopt(section, node)
            else:
                self._write_section(node, section)
                if source is None:
                    leaf = _last_leaf(CommentedMap({key: node}), key)
                    own, below = _read_tail(leaf)
                    if below:
                        _write_tail(leaf, own, _split_deeper(below, column - 1)[0])
            result.append(node)

        items = CommentedSeq(result)
        for attribute in (Format.attrib, Tag.attrib):
            if hasattr(previous, attribute):
                setattr(items, attribute, getattr(previous, attribute))
        for position, source in enumerate(sources):
            if source is not None and source in previous.ca.items:
                items.ca.items[position] = previous.ca.items[source]
        if not sections:
            parent[key] = CommentedSeq()
            if header:
                parent.ca.items.pop(key, None)
                if eol.strip() or end:
                    _write_tail(header, eol, end)
            return
        parent[key] = items
        if header:
            top = comments[0]
            if sources[0] != 0:
                top = [line for line in top if line.strip()]
            _write_top(parent, key, eol, top)
        for position, lines in enumerate([*comments[1:], end]):
            if lines:
                self._append_after(items, position, lines)

    def _match_items(self, nodes, sections):
        '''For every section object, the index of its mapping in the file or None.'''
        by_id = {id(node): index for index, node in enumerate(nodes)}
        free = set(range(len(nodes)))
        sources = []
        for section in sections:
            index = by_id.get(id(origin(section).node))
            sources.append(index if index in free else None)
            free.discard(index)
        for position, section in enumerate(sections):
            if sources[position] is None:
                for index in sorted(free):
                    if self._is_section_at(nodes[index], section):
                        sources[position] = index
                        free.discard(index)
                        break
        return sources

    def _is_section_at(self, node, section):
        try:
            return is_same(convert_value(node, type(section)), section)
        except ConfigValidationError:
            return False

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
        with FILE_LOCK:
            return self._save(overwrite)

    def _save(self, overwrite):
        '''
        Check and write the file.

        Raises ConfigChangedError if somebody else changed the file since it was
        read, unless overwrite is set.
        '''
        updates = []
        for name, path in self.field_paths.items():
            if not hasattr(self.config, name):
                continue
            field = self.fields[name]
            value = getattr(self.config, name)
            if name in self.env and is_same(value, self.env[name]):
                continue  # values of the environment do not belong in the file
            if value is None and not allows_none(field.annotation):
                raise ConfigValidationError(
                    path, type_name(field.annotation), value, 'missing required value'
                )
            if self._is_unchanged(field, value):
                continue  # leave untouched values exactly as written
            if self._stays_removed(name, path, value):
                continue
            has_default = field.key is not None and field.key.default is not MISSING
            if has_default and not self._exists(path) and is_same(value, field.fallback()):
                continue  # a default in the code can change with the next version
            if self._exists(path) or value is not None:
                updates.append((path, field.convert(value)))
        for path, value in updates:
            # objects are changed in place, also inside of lists
            self._separate(None if holds_sections(value) else path)
            parent, key = self._parent(path, create=True)
            self._write(parent, key, value)
        for path, _ in updates:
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
        with FILE_LOCK:
            fresh = loadConfig(self.schema, self.runtime_path)
            fresh._config_editor.config = self.config
            vars(self.config).update(vars(fresh))

    def with_yaml_paths(self, values):
        '''Add every field under its YAML path, next to its field name.'''
        tree = dict(values)
        created = {id(tree)}
        for name, path in sorted(self.field_paths.items(), key=lambda item: len(item[1])):
            if name not in values:
                continue  # secret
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
                node.setdefault(last, values[name])
        return tree


# versions
class ConfigFile(DataMap):
    '''
    The user's file as a migration sees it: the editing methods, without fields.

    The changes are written once every migration has run and the config is valid.
    '''
    def __init__(self, document, path, indentation):
        self._config_editor = ConfigEditor(self, None, document, path, (), indentation)

    def get(self, path, default=None):
        '''The value of a key, also if no field is declared for it.'''
        return deep_get(self._config_editor.document, path, default)

    def save(self, *, overwrite=False):
        raise TypeError('The file is saved after all migrations')

    def reload(self):
        raise TypeError('The file cannot be reloaded during a migration')


def _file_version(schema, document, is_new):
    '''(version of the file, version of the schema), or None if the schema has none.'''
    target = getattr(schema, '__config_version__', None)
    if target is None:
        return None
    if type(target) is not int or target < 1:
        raise ValueError('__config_version__ must be a positive integer')
    path = _version_path(schema)
    version = deep_get(document, path, MISSING)
    if version is MISSING:
        return (target if is_new or not document else 1), target
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ConfigValidationError(path, 'a version number', version)
    if version > target:
        raise ConfigValidationError(
            path, f'at most {target}', version,
            f'the file has version {version}, but this program only knows versions up to {target}',
        )
    return int(version), target


def _version_path(schema):
    return getattr(schema, '__version_key__', 'config-version')


def _migrate(schema, document, version, target, path, indentation):
    migrations = getattr(schema, '__migrations__', None) or {}
    file = ConfigFile(document, path, indentation)
    for step in range(version + 1, target + 1):
        migration = migrations.get(step)
        if isinstance(migration, Mapping):
            for old, new in migration.items():
                if file.hasKey(old) and not file.hasKey(new):
                    file.moveKey(old, new)
        elif migration is not None:
            getattr(migration, '__func__', migration)(file)  # a function or a staticmethod


def _set_version(schema, document, target, path, indentation):
    key = _version_path(schema)
    if deep_get(document, key, MISSING) == target:
        return
    file = ConfigFile(document, path, indentation)
    if file.hasKey(key):
        file.updateKey(key, target)
    else:
        file.addKey(key, target, comment='Version of this file, please do not change it')


# main loader
class LoadResult(NamedTuple):
    config: object
    warnings: list     # (path, line, suggestion) of keys that nothing uses
    version: object    # (version of the file, version of the schema) or None


def loadConfig(schema: Type[T], runtime_path: Optional[str] = None) -> T:
    '''
    Loads a config dataclass using:
    - schema.__user_config_path__ for runtime file
    - schema.__default_config_path__ for packaged default
    - schema.__replace_defaults__ for sections of the packaged default that the
      runtime file replaces as a whole
    - schema.__config_version__ and schema.__migrations__ to upgrade old files
    - schema.__unknown_keys__ for what happens to keys that nothing uses
    - dataclass defaults as YAML key paths, or key() (mode='config')
    - fallback values from a `fallbacks` class nested in the schema or defined
      in its module
    '''
    if runtime_path is None:
        runtime_path = getattr(schema, '__user_config_path__', 'config/config.yaml')
    runtime_path = os.fspath(runtime_path)
    abs_runtime = os.path.abspath(runtime_path)
    os.makedirs(os.path.dirname(abs_runtime), exist_ok=True)

    is_new = not os.path.exists(abs_runtime)
    if is_new:
        abs_default = _default_path(schema)
        if abs_default and os.path.exists(abs_default):
            shutil.copyfile(abs_default, abs_runtime)
        else:
            open(abs_runtime, 'a').close()  # create empty file

    config, unknown, version = read_config(schema, runtime_path, is_new)
    for path, line, suggestion in unknown:
        warnings.warn(
            f'{runtime_path}, line {line}: {path}: {_unknown_key(suggestion)}', ConfigWarning, stacklevel=2
        )
    if version and (version[0] < version[1] or is_new):
        try:
            if version[0] < version[1]:
                _back_up(abs_runtime, version[0])
            config.save()
        except OSError as exc:
            warnings.warn(f'{runtime_path} could not be upgraded: {exc}', ConfigWarning, stacklevel=2)
    return config


def _default_path(schema):
    '''The default config path inside the package.'''
    default_rel = getattr(schema, '__default_config_path__', None)
    if not default_rel:
        return None
    module = importlib.import_module(schema.__module__)
    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(module.__file__)))
    return os.path.join(package_dir, default_rel.lstrip('/'))


def _back_up(path, version):
    '''Keep a copy of a file before it is upgraded, with the same permissions.'''
    backup = f'{os.path.realpath(path)}.v{version}.bak'
    if not os.path.exists(backup):
        shutil.copy2(path, backup)


def _unknown_key(suggestion):
    return f'unknown key, did you mean {suggestion!r}?' if suggestion else 'unknown key'


_UNKNOWN_KEYS = ('suggest', 'warn', 'error', 'ignore')


def read_config(schema, runtime_path, is_new=False, unknown_mode=None):
    '''Read and check a config without writing anything.'''
    if getattr(schema, '__mode__', None) != 'config':
        raise TypeError(f'{schema.__name__} is not a config, declare it with @datamap.config')
    unknown_mode = unknown_mode or getattr(schema, '__unknown_keys__', 'suggest')
    if unknown_mode not in _UNKNOWN_KEYS:
        raise ValueError(f'__unknown_keys__ must be one of {", ".join(map(repr, _UNKNOWN_KEYS))}')

    # 1. Find the fallback class in the schema, or in the same module
    fallbacks = getattr(schema, 'fallbacks', None)
    if not isinstance(fallbacks, type):
        fallbacks = getattr(importlib.import_module(schema.__module__), 'fallbacks', None)
    schema_field_list = schema_fields(schema, fallbacks)

    # 2. Load the files
    abs_runtime = os.path.abspath(runtime_path)
    abs_default = _default_path(schema)
    with open(abs_runtime, 'rb') as f:
        # read before parsing: a change in between is then noticed by save()
        content = f.read()
    raw = load_yaml(abs_runtime, runtime_path)
    defaults = load_yaml(abs_default) if abs_default and os.path.exists(abs_default) else CommentedMap()
    indentation = _indentation(raw, defaults)

    # 3. Upgrade an old file
    problems = []
    version = None
    try:
        version = _file_version(schema, raw, is_new)
        if version:
            _migrate(schema, raw, *version, abs_runtime, indentation)
    except ConfigValidationError as exc:
        raise _located(exc.problems, abs_runtime, runtime_path)

    # 4. Find misspelled keys, before the defaults fill the gaps
    known = [_version_path(schema)] if version else []
    unknown = [] if unknown_mode == 'ignore' else [
        (path, suggestion) for path, suggestion in unknown_keys(schema_field_list, raw, defaults, known=known)
        if suggestion or unknown_mode != 'suggest'
    ]

    # 5. Add what only the packaged defaults have
    replaced = getattr(schema, '__replace_defaults__', ())
    merger = _DefaultsMerger(
        raw, _independent(defaults), indentation,
        replaced=[replaced] if isinstance(replaced, str) else replaced,
        nullable=[
            field.path for field in schema_field_list if field.path and accepts_none(field.annotation)
        ],
    )
    if not raw:
        raw = merger.defaults
    elif _has_merge(raw) or merger.is_needed():
        if _shared_nodes(raw):
            raw = merger.document = _independent(raw)
            _attach_comments(raw, set())
        merger.merge()
    if version:
        _set_version(schema, raw, version[1], abs_runtime, indentation)

    # 6. Map YAML → dataclass fields
    source = raw
    if _shared_nodes(raw):
        # an edit of one field must not reach another one
        source = _independent(raw)
    values, env, problems = read_fields(schema_field_list, source)
    if problems or (unknown and unknown_mode == 'error'):
        problems += [
            ConfigValidationError(path, 'a known key', None, _unknown_key(suggestion))
            for path, suggestion in unknown
        ]
        raise _located(problems, abs_runtime, runtime_path)

    # 7. Build config instance
    config = schema(**values)
    config.fallbacks = fallbacks
    config.raw = RawNamespace(raw, schema)
    config._config_editor = ConfigEditor(
        config, schema, raw, abs_runtime, schema_field_list, indentation, content, env
    )
    document = load_yaml(abs_runtime) if unknown else None
    return LoadResult(
        config, [(path, _line_of(document, path), suggestion) for path, suggestion in unknown], version
    )


def _located(problems, abs_runtime, runtime_path):
    '''The error for some problems, with the lines they are in.'''
    document = load_yaml(abs_runtime)  # the loaded one has changed since
    for problem in problems:
        problem.file = runtime_path
        problem.line = None if '(environment variable' in str(problem.path) else _line_of(document, problem.path)
    return ConfigValidationError.combine(problems, runtime_path)
