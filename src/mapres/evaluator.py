import ast
import keyword
import re

from functools import partial
from decimal import Decimal, InvalidOperation

from .ast import TemplateNode, TextNode, IdentNode, CallNode
from .tokenizer import Tokenizer
from .parser import Parser
from .exceptions import MapResError, MissingKeyError
from .text import to_text


_NOT_FOUND = object()
_KEY = re.compile(r'[^\W\d_][\w.-]*|[^\W_][\w.]*')


class EvaluationError(MapResError):
    pass


class _Unresolved(Exception):
    '''A key inside a token has no value; the outermost token decides what to do.'''
    def __init__(self, key):
        super().__init__(key)
        self.key = key


class _MissingArgument(MissingKeyError):
    '''What a @lazy function sees when it reads an argument that is missing.'''


class Evaluator:
    def __init__(self, layerstack, ctx=None, missing_key_mode: str = 'error', syntaxes=None):
        '''
        layerstack: LayerStack instance
        ctx:        dict used as highest-priority map
        missing_key_mode:
            - 'error'       → raise MissingKeyError
            - 'silent'      → leave the token as written in the template
            - 'placeholder' → return <missing:key>
            - 'raw'         → alias of 'silent'
        syntaxes:   delimiters recognized in values of recursive maps, or None
                    for those the loaded maps use
        '''
        self.layerstack = layerstack
        self.ctx = ctx or {}
        self.missing_key_mode = missing_key_mode
        self.syntaxes = syntaxes
        self._snapshots = {}    # id(map) -> its values during this evaluation
        self._expanding = []    # recursive values being resolved, outermost first
        self._call_depth = 0

    # public api
    def evaluate(self, node):
        return self._eval(node)

    # internal dispatch
    def _eval(self, node):
        if isinstance(node, TemplateNode):
            return self._eval_template(node)

        if isinstance(node, TextNode):
            return node.text

        if isinstance(node, (IdentNode, CallNode)):
            return self._eval_token(node)

        raise EvaluationError(f'Unknown AST node: {node}')

    # template
    def _eval_template(self, node: TemplateNode):
        return ''.join(self._eval(child) for child in node.children)

    # tokens
    def _eval_token(self, node):
        try:
            return to_text(self._resolve(node))
        except _Unresolved as missing:
            if self._call_depth:
                raise  # part of an argument: the whole call is unresolved
            return self._handle_missing(node, missing.key)

    def _resolve(self, node):
        '''Value of a token, raising _Unresolved if any key inside it is missing.'''
        if isinstance(node, IdentNode):
            return self._lookup(node.name, node.name.split('.'), node.syntax)

        method = self._find_callable(node)
        if method is None:
            # not a function: look the argument up inside the named map
            arg = self._in_call(lambda: ''.join(map(self._piece_text, node.arg.children)))
            return self._lookup(f'{node.name}({arg})', [*node.name.split('.'), arg], node.syntax)

        arguments, keywords = self._call_arguments(node)
        read = self._lazy_argument if getattr(method, '__lazy__', False) else self._in_call
        arguments = [read(argument) for argument in arguments]
        keywords = {name: read(argument) for name, argument in keywords.items()}
        try:
            return method(*arguments, **keywords)
        except _MissingArgument as missing:
            raise _Unresolved(missing.key) from None
        except MapResError:
            raise
        except Exception as exc:
            raise EvaluationError(f'Callable {node.name!r} failed: {exc}') from exc

    def _in_call(self, evaluate):
        self._call_depth += 1
        try:
            return evaluate()
        finally:
            self._call_depth -= 1

    def _lazy_argument(self, evaluate):
        def value():
            try:
                return self._in_call(evaluate)
            except _Unresolved as missing:
                raise _MissingArgument(missing.key) from None
        return value

    def _lookup(self, key: str, parts, syntax: str):
        # a null value is only used when no other map has something better
        is_null = False

        # 1. ctx first
        val = self._lookup_hierarchical(self.ctx, parts)
        if val is None:
            is_null = True
        elif val is not _NOT_FOUND:
            return val

        # 2. syntax-bound maps
        for m in self.layerstack.all_maps():
            if getattr(m, '__syntax__', None) not in (None, syntax):
                continue

            val = self._lookup_hierarchical(self._map_to_dict(m), parts)
            if val is None:
                is_null = True
            elif val is not _NOT_FOUND:
                return self._expand(m, key, val)

        if is_null:
            return None
        raise _Unresolved(key)

    # recursive maps
    def _expand(self, map_, key: str, value):
        '''
        Resolve tokens inside a value of a recursive map.

        Only these values are read as templates. Text from ctx, other maps and
        calls may come from users, so it is inserted exactly as it is.
        '''
        if getattr(map_, '__recursive__', False) is not True:
            return value
        if len(self._expanding) >= getattr(map_, '__max_depth__', 10):
            return value

        entry = (id(map_), key)
        if entry in self._expanding:
            chain = [name for _, name in self._expanding[self._expanding.index(entry):]]
            raise EvaluationError(
                'Cycle detected in recursive map resolution: ' + ' -> '.join([*chain, key])
            )

        self._expanding.append(entry)
        try:
            return self._expand_strings(value)
        finally:
            self._expanding.pop()

    def _expand_strings(self, value):
        if isinstance(value, str):
            tokens = Tokenizer(value, syntaxes=self._value_syntaxes()).tokenize()
            return self._eval(Parser(tokens).parse())
        if isinstance(value, dict):
            return {key: self._expand_strings(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._expand_strings(item) for item in value]
        return value

    def _value_syntaxes(self):
        if self.syntaxes is not None:
            return self.syntaxes
        used = {getattr(map_, '__syntax__', None) for map_ in self.layerstack.all_maps()}
        return None if None in used else used

    def _find_callable(self, node: CallNode):
        if '.' in node.name:
            namespace, method_name = node.name.rsplit('.', 1)
        else:
            namespace, method_name = None, node.name

        if not method_name or method_name.startswith('_'):
            return None
        if keyword.iskeyword(method_name):
            method_name += '_'  # `if` cannot be a method name, `if_` can

        for map_ in self.layerstack.all_maps():
            if getattr(map_, '__mode__', None) != 'callable':
                continue
            map_syntax = getattr(map_, '__syntax__', None)
            syntax_compatible = map_syntax in (None, node.syntax)
            if map_syntax == 'paren_dollars' and node.syntax in ('braces', 'paren_dollars'):
                syntax_compatible = True
            if not syntax_compatible:
                continue
            if namespace is not None and getattr(map_, '__namespace__', None) != namespace:
                continue
            if not self._exposes(type(map_), method_name):
                continue

            method = getattr(map_, method_name, None)
            if callable(method):
                return method
        return None

    def _exposes(self, cls, method_name: str) -> bool:
        # only callable maps publish methods; other base classes stay private
        return any(
            method_name in vars(klass)
            for klass in cls.__mro__
            if klass is cls or vars(klass).get('__mode__') == 'callable'
        )

    # call arguments
    #
    # An argument list is handled as a flat list of items: characters written in
    # the template, and nodes for nested tokens. Nodes are only resolved when an
    # argument is read, so commas or quotes in their values are never syntax.
    def _syntax_characters(self, items):
        '''Yield (index, character, parenthesis depth), skipping quoted strings.'''
        quote = None
        escaped = False
        depth = 0
        for index, item in enumerate(items):
            if not isinstance(item, str):
                continue
            if quote is not None:
                if escaped:
                    escaped = False
                elif item == '\\':
                    escaped = True
                elif item == quote:
                    quote = None
            elif item in '\'"':
                quote = item
            else:
                depth -= item == ')'
                yield index, item, depth
                depth += item == '('

    def _call_arguments(self, node: CallNode):
        '''Split a call into (arguments, keywords) of functions that evaluate them.'''
        items = []
        for child in node.arg.children:
            if isinstance(child, TextNode):
                items.extend(child.text)
            else:
                items.append(child)
        if not items:
            return [], {}

        commas = [
            index for index, character, depth in self._syntax_characters(items)
            if character == ',' and depth == 0
        ]
        arguments = []
        keywords = {}
        for start, end in zip([-1, *commas], [*commas, len(items)]):
            name, value = self._split_keyword(self._strip(items[start + 1:end]))
            if not value:
                raise EvaluationError('Callable arguments cannot be empty')
            evaluate = partial(self._argument_value, value, node.syntax)
            if name is None:
                arguments.append(evaluate)
            elif name in keywords:
                raise EvaluationError(f'Callable keyword {name!r} is given twice')
            else:
                keywords[name] = evaluate
        return arguments, keywords

    def _strip(self, items):
        start, end = 0, len(items)
        while start < end and isinstance(items[start], str) and items[start].isspace():
            start += 1
        while end > start and isinstance(items[end - 1], str) and items[end - 1].isspace():
            end -= 1
        return items[start:end]

    def _split_keyword(self, items):
        for index, character, depth in self._syntax_characters(items):
            if character == '=' and depth == 0:
                name = ''.join(map(self._source, items[:index])).strip()
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
                    raise EvaluationError(f'Invalid callable keyword name {name!r}')
                return name, self._strip(items[index + 1:])
        return None, items

    def _source(self, item) -> str:
        return item if isinstance(item, str) else item.raw

    def _piece_text(self, node) -> str:
        return node.text if isinstance(node, TextNode) else to_text(self._resolve(node))

    def _argument_value(self, items, syntax: str):
        first = items[0]
        if len(items) == 1 and not isinstance(first, str):
            # a nested token is already a value, not source to parse again
            return self._resolve(first)
        if first in ('\'', '"'):
            return self._parse_string(items)

        call = self._bare_call(items, syntax)
        if call is not None:
            return self._resolve(call)

        text = ''.join(
            item if isinstance(item, str) else to_text(self._resolve(item)) for item in items
        )
        return self._parse_argument(text, syntax)

    def _bare_call(self, items, syntax: str):
        '''Read `abs(x)` written as an argument, without delimiters of its own.'''
        opening = closing = None
        for index, character, depth in self._syntax_characters(items):
            if depth == 0 and character == '(' and opening is None:
                opening = index
            elif depth == 0 and character == ')' and closing is None:
                closing = index
        if opening is None or closing != len(items) - 1:
            return None
        name = ''.join(map(self._source, items[:opening]))
        if not _KEY.fullmatch(name):
            return None

        children = []
        for item in items[opening + 1:closing]:
            if not isinstance(item, str):
                children.append(item)
            elif children and isinstance(children[-1], TextNode):
                children[-1].text += item
            else:
                children.append(TextNode(item))
        raw = ''.join(map(self._source, items))
        return CallNode(name=name, arg=TemplateNode(children), syntax=syntax, raw=raw)

    def _parse_string(self, items) -> str:
        quote = items[0]
        result = []
        literal = ''
        for item in items:
            if isinstance(item, str):
                literal += item
                continue
            # a nested token interrupts the string: close it here, reopen it after
            result.append(self._parse_literal(literal + quote))
            result.append(to_text(self._resolve(item)))
            literal = quote
        result.append(self._parse_literal(literal))
        return ''.join(result)

    def _parse_literal(self, literal: str) -> str:
        try:
            value = ast.literal_eval(literal)
        except (SyntaxError, ValueError) as exc:
            raise EvaluationError(f'Invalid string literal {literal!r}') from exc
        if not isinstance(value, str):
            raise EvaluationError('Only quoted string literals are supported')
        return value

    def _parse_argument(self, argument: str, syntax: str):
        if argument in ('True', 'False', 'true', 'false'):
            return argument in ('True', 'true')

        if re.fullmatch(r'[+-]?\d+', argument):
            return int(argument)

        if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', argument):
            try:
                return Decimal(argument)
            except InvalidOperation as exc:
                raise EvaluationError(f'Invalid numeric literal {argument!r}') from exc

        if not _KEY.fullmatch(argument):
            raise EvaluationError(
                f'Callable argument {argument!r} must be a string/number literal, map key/path or call'
            )

        return self._lookup(argument, argument.split('.'), syntax)

    # helpers
    def _map_to_dict(self, m):
        # read each map once, so every token in a template sees the same moment
        if id(m) not in self._snapshots:
            if hasattr(m, 'as_map'):
                values = m.as_map()
                editor = getattr(m, '_config_editor', None)
                if editor is not None:
                    values = editor.with_yaml_paths(values)
                self._snapshots[id(m)] = values
            elif isinstance(m, dict):
                self._snapshots[id(m)] = m
            else:
                raise EvaluationError(f'Invalid map object: {m}')
        return self._snapshots[id(m)]

    def _lookup_hierarchical(self, root, parts):
        cur = root
        for p in parts:
            if isinstance(cur, dict) and p in cur:
                cur = cur[p]
            elif isinstance(cur, (list, tuple)) and p.isdecimal() and int(p) < len(cur):
                cur = cur[int(p)]
            else:
                return _NOT_FOUND
        return cur

    # missing-key handling (token-level)
    def _handle_missing(self, node, key: str) -> str:
        mode = self.missing_key_mode or 'error'

        if mode in ('silent', 'raw'):
            # leave the whole token exactly as it was written
            return node.raw

        if mode == 'placeholder':
            return f'<missing:{key}>'

        # default: error
        raise MissingKeyError(key, token=node.raw)
