import inspect
from dataclasses import dataclass

from .ast import CallNode, IdentNode, TextNode
from .evaluator import _NOT_FOUND, EvaluationError, Evaluator
from .parser import Parser
from .text import closest
from .tokenizer import Tokenizer


@dataclass(frozen=True)
class TemplateProblem:
    '''Something in a template that would fail.'''
    token: str     # the token as it is written
    message: str

    def __str__(self):
        return f'{self.token}: {self.message}'


class Checker(Evaluator):
    '''Finds unknown keys and functions in a template without calling any function.'''
    def check(self, node):
        self._problems = []
        self._token = None
        self._missing_is_fine = False
        self._check_children(node)
        return list(dict.fromkeys(self._problems))

    def _report(self, message):
        self._problems.append(TemplateProblem(self._token, message))

    def _check_children(self, template):
        for child in template.children:
            if isinstance(child, TextNode):
                continue
            outer, self._token = self._token, self._token or child.raw
            self._check_token(child)
            self._token = outer

    def _check_token(self, node):
        if isinstance(node, IdentNode):
            self._check_key(node.name, node.syntax)
        elif isinstance(node, CallNode):
            self._check_call(node)

    def _check_key(self, key, syntax):
        parts = key.split('.')
        for map_ in [self.ctx, *self.layerstack.all_maps()]:
            if getattr(map_, '__syntax__', None) not in (None, syntax):
                continue
            value = self._lookup_hierarchical(self.ctx if map_ is self.ctx else self._map_to_dict(map_), parts)
            if value is not _NOT_FOUND and value is not None:
                self._check_value(map_, key, value)
                return
            if value is None:
                return
        if not self._missing_is_fine:
            self._report(f'unknown key {key!r}{self._suggest(key, self._names(parts, syntax))}')

    def _names(self, parts, syntax):
        '''Keys that exist next to a missing one.'''
        prefix = ''.join(part + '.' for part in parts[:-1])
        for map_ in [self.ctx, *self.layerstack.all_maps()]:
            if getattr(map_, '__syntax__', None) in (None, syntax):
                root = self.ctx if map_ is self.ctx else self._map_to_dict(map_)
                section = self._lookup_hierarchical(root, parts[:-1])
                if isinstance(section, dict):
                    yield from (prefix + str(name) for name in section)

    def _suggest(self, name, options):
        match = closest(name, options)
        return f', did you mean {match!r}?' if match else ''

    def _check_value(self, map_, key, value):
        '''Values of recursive maps are templates as well.'''
        if getattr(map_, '__recursive__', False) is not True:
            return
        entry = (id(map_), key)
        if entry in self._expanding:
            self._report(f'{key!r} needs its own value')
            return
        if len(self._expanding) >= getattr(map_, '__max_depth__', 10):
            return
        self._expanding.append(entry)
        try:
            self._check_strings(value)
        finally:
            self._expanding.pop()

    def _check_strings(self, value):
        if isinstance(value, str):
            self._check_children(Parser(Tokenizer(value, syntaxes=self._value_syntaxes()).tokenize()).parse())
        elif isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                self._check_strings(item)

    def _check_call(self, node):
        method = self._find_callable(node)
        if method is None:
            self._check_lookup(node)
            return
        try:
            arguments, keywords = self._call_arguments(node)
        except EvaluationError as exc:
            self._report(str(exc))
            return
        try:
            inspect.signature(method).bind(*arguments, **keywords)
        except TypeError as exc:
            self._report(f'{node.name}(): {exc}')
        except ValueError:
            pass  # a builtin without a signature
        outer = self._missing_is_fine
        self._missing_is_fine = outer or getattr(method, '__handles_missing__', False)
        try:
            for argument in [*arguments, *keywords.values()]:
                self._check_argument(*argument.args)
        finally:
            self._missing_is_fine = outer

    def _check_lookup(self, node):
        '''What is not a function looks its argument up in the named map.'''
        self._check_children(node.arg)
        parts = node.name.split('.')
        if not self._exists(parts, node.syntax):
            self._report(f'unknown function {node.name!r}{self._suggest(node.name, self._functions(node))}')
        elif all(isinstance(child, TextNode) for child in node.arg.children):
            argument = ''.join(child.text for child in node.arg.children)
            if not self._exists([*parts, argument], node.syntax) and not self._missing_is_fine:
                names = [name.rpartition('.')[2] for name in self._names([*parts, argument], node.syntax)]
                self._report(f'unknown key {argument!r} in {node.name!r}{self._suggest(argument, names)}')

    def _exists(self, parts, syntax):
        return any(
            self._lookup_hierarchical(self.ctx if map_ is self.ctx else self._map_to_dict(map_), parts)
            is not _NOT_FOUND
            for map_ in [self.ctx, *self.layerstack.all_maps()]
            if getattr(map_, '__syntax__', None) in (None, syntax)
        )

    def _functions(self, node):
        namespace = node.name.rpartition('.')[0]
        for map_ in self.layerstack.all_maps():
            if getattr(map_, '__mode__', None) != 'callable':
                continue
            if namespace and getattr(map_, '__namespace__', None) != namespace:
                continue
            for name in dir(type(map_)):
                if not name.startswith('_') and self._exposes(type(map_), name):
                    yield (namespace + '.' if namespace else '') + name.rstrip('_')

    def _check_argument(self, items, syntax):
        '''The same cases as _argument_value().'''
        nested = [item for item in items if not isinstance(item, str)]
        for item in nested:
            self._check_token(item)
        first = items[0]
        if len(items) == 1 and nested:
            return
        try:
            if first in ('\'', '"'):
                literal = ''.join(item if isinstance(item, str) else '' for item in items)
                self._parse_literal(literal)
                return
            call = self._bare_call(items, syntax)
            if call is not None:
                self._check_call(call)
            elif not nested:
                self._parse_argument(''.join(items), syntax)
        except EvaluationError as exc:
            self._report(str(exc))

    def _lookup(self, key, parts, syntax):
        # reached from _parse_argument() for keys
        self._check_key(key, syntax)
