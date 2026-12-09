import ast
import re

from decimal import Decimal, InvalidOperation

from .ast import TemplateNode, TextNode, IdentNode, CallNode
from .tokenizer import Tokenizer
from .parser import Parser
from .exceptions import MapResError, MissingKeyError


class EvaluationError(MapResError):
    pass


class Evaluator:
    def __init__(self, layerstack, ctx=None, missing_key_mode: str = 'error', recursive_resolution: bool = True):
        '''
        layerstack: LayerStack instance
        ctx:        dict used as highest-priority map
        missing_key_mode:
            - 'error'       → raise MissingKeyError
            - 'silent'      → return raw token unchanged
            - 'placeholder' → return <missing:key>
            - 'raw'         → return raw token unchanged (alias of 'silent' at token level)
        '''
        self.layerstack = layerstack
        self.ctx = ctx or {}
        self._seen = set()  # cycle detection
        self.missing_key_mode = missing_key_mode
        self.recursive_resolution = recursive_resolution

    # public api
    def evaluate(self, node):
        return self._eval(node)

    # internal dispatch
    def _eval(self, node):
        if isinstance(node, TemplateNode):
            return self._eval_template(node)

        if isinstance(node, TextNode):
            return node.text

        if isinstance(node, IdentNode):
            return self._eval_ident(node)

        if isinstance(node, CallNode):
            return self._eval_call(node)

        raise EvaluationError(f'Unknown AST node: {node}')

    # re-resolve
    def _re_resolve(self, text: str, syntaxes) -> str:
        tokens = Tokenizer(text, syntaxes=syntaxes).tokenize()
        ast = Parser(tokens).parse()
        evaluator = Evaluator(
            self.layerstack,
            self.ctx,
            missing_key_mode=self.missing_key_mode,
            recursive_resolution=False,
        )
        return evaluator.evaluate(ast)

    # template
    def _eval_template(self, node: TemplateNode):
        parts = []
        for child in node.children:
            parts.append(self._eval(child))
        out = ''.join(parts)

        if not self.recursive_resolution:
            return out

        # per-map recursion (syntax-scoped)
        recursive_maps = [
            m for m in self.layerstack.all_maps()
            if getattr(m, '__recursive__', False) is True
        ]

        if not recursive_maps:
            return out

        max_depth = max(getattr(m, '__max_depth__', 10) for m in recursive_maps)
        resolution_syntaxes = {
            getattr(map_, '__syntax__', None)
            for map_ in self.layerstack.all_maps()
        }
        if None in resolution_syntaxes:
            resolution_syntaxes = None

        seen = set()
        depth = 0

        while depth < max_depth:
            new_out = self._re_resolve(out, resolution_syntaxes)

            if new_out == out:
                break

            if new_out in seen:
                raise EvaluationError('Cycle detected in recursive map resolution')

            seen.add(new_out)
            out = new_out
            depth += 1

        return out

    # identifier
    def _eval_ident(self, node: IdentNode):
        name = node.name

        # cycle detection
        if name in self._seen:
            raise EvaluationError(f'Cycle detected in identifier \'{name}\'')
        self._seen.add(name)
        try:
            val = self._lookup_ident(node)
            if val is not None:
                return str(val)
            return self._handle_missing_ident(node)
        finally:
            self._seen.remove(name)

    def _lookup_ident(self, node: IdentNode):
        parts = node.name.split('.')

        # 1. ctx first
        val = self._lookup_hierarchical(self.ctx, parts)
        if val is not None:
            return val

        # 2. syntax-bound maps
        for m in self.layerstack.all_maps():
            if getattr(m, '__syntax__', None) not in (None, node.syntax):
                continue

            d = self._map_to_dict(m)
            val = self._lookup_hierarchical(d, parts)
            if val is not None:
                return val

        return None

    def _find_callable(self, node: CallNode):
        if '.' in node.name:
            namespace, method_name = node.name.rsplit('.', 1)
        else:
            namespace, method_name = None, node.name

        if not method_name or method_name.startswith('_'):
            return None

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
            if method_name not in type(map_).__dict__:
                continue

            method = getattr(map_, method_name, None)
            if callable(method):
                return method
        return None

    def _split_call_arguments(self, node: CallNode):
        if not isinstance(node.arg, TemplateNode):
            raise EvaluationError('Callable arguments must be literals or map keys/paths')
        if not node.arg.children:
            return []

        text_parts = []
        for child in node.arg.children:
            if isinstance(child, TextNode):
                text_parts.append(child.text)
            elif isinstance(child, (IdentNode, CallNode)):
                text_parts.append(str(self._eval(child)))
            elif isinstance(child, TemplateNode):
                text_parts.append(str(self._eval(child)))
            else:
                raise EvaluationError('Unsupported callable argument expression')
        text = ''.join(text_parts)
        arguments = []
        start = 0
        quote = None
        escaped = False
        for index, character in enumerate(text):
            if quote is not None:
                if escaped:
                    escaped = False
                elif character == '\\':
                    escaped = True
                elif character == quote:
                    quote = None
            elif character in ('\'', '"'):
                quote = character
            elif character == ',':
                arguments.append(text[start:index].strip())
                start = index + 1

        if quote is not None:
            raise EvaluationError('Unterminated string literal in callable arguments')

        arguments.append(text[start:].strip())
        if any(not argument for argument in arguments):
            raise EvaluationError('Callable arguments cannot be empty')
        return arguments

    def _resolve_call_arguments(self, node: CallNode):
        arguments = []
        keywords = {}
        for argument in self._split_call_arguments(node):
            if '=' in argument:
                name, raw_value = argument.split('=', 1)
                name = name.strip()
                raw_value = raw_value.strip()
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
                    raise EvaluationError(f'Invalid callable keyword name {name!r}')
                if raw_value not in ('True', 'False', 'true', 'false'):
                    raise EvaluationError(
                        f'Callable keyword {name!r} must be a boolean literal'
                    )
                keywords[name] = raw_value in ('True', 'true')
                continue

            if argument in ('True', 'False', 'true', 'false'):
                arguments.append(argument in ('True', 'true'))
                continue

            if argument[0] in ('\'', '"'):
                try:
                    value = ast.literal_eval(argument)
                except (SyntaxError, ValueError) as exc:
                    raise EvaluationError(f'Invalid string literal {argument!r}') from exc
                if not isinstance(value, str):
                    raise EvaluationError('Only quoted string literals are supported')
                arguments.append(value)
                continue

            if re.fullmatch(r'[+-]?\d+', argument):
                arguments.append(int(argument))
                continue

            if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', argument):
                try:
                    arguments.append(Decimal(argument))
                except InvalidOperation as exc:
                    raise EvaluationError(f'Invalid numeric literal {argument!r}') from exc
                continue

            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._]*', argument):
                raise EvaluationError(
                    f'Callable argument {argument!r} must be a string/number literal or map key/path'
                )

            ident = IdentNode(name=argument, syntax=node.syntax)
            value = self._lookup_ident(ident)
            if value is None:
                value = self._handle_missing_ident(ident)
            arguments.append(value)
        return arguments, keywords

    # call (nested token)
    def _eval_call(self, node: CallNode):
        outer = node.name

        if outer in self._seen:
            raise EvaluationError(f'Cycle detected in call \'{outer}\'')
        self._seen.add(outer)
        try:
            method = self._find_callable(node)
            if method is not None:
                arguments, keywords = self._resolve_call_arguments(node)
                try:
                    return str(method(*arguments, **keywords))
                except MapResError:
                    raise
                except Exception as exc:
                    raise EvaluationError(f'Callable {outer!r} failed: {exc}') from exc

            arg_value = self._eval(node.arg)
            parts = [outer, arg_value]

            val = self._lookup_hierarchical(self.ctx, parts)
            if val is not None:
                return str(val)

            for m in self.layerstack.all_maps():
                if getattr(m, '__syntax__', None) not in (None, node.syntax):
                    continue

                d = self._map_to_dict(m)
                val = self._lookup_hierarchical(d, parts)
                if val is not None:
                    return str(val)

            return self._handle_missing_call(node, arg_value)
        finally:
            self._seen.remove(outer)

    # helpers
    def _map_to_dict(self, m):
        if hasattr(m, 'as_map'):
            return m.as_map()
        if isinstance(m, dict):
            return m
        raise EvaluationError(f'Invalid map object: {m}')

    def _lookup_hierarchical(self, root, parts):
        cur = root
        for p in parts:
            if not isinstance(cur, dict):
                return None
            if p not in cur:
                return None
            cur = cur[p]
        return cur

    # missing-key handling (token-level)
    def _delims_for_syntax(self, syntax_name: str):
        table = {
            'angles': ('<', '>'),
            'braces': ('{{', '}}'),
            'dollars': ('${', '}'),
            'paren_dollars': ('$(', ')'),
            'percents': ('%', '%'),
            'pipes': ('|', '|'),
            'at_tags': ('@', '@'),
            'colons': (':', ':'),
        }
        return table.get(syntax_name, ('<', '>'))

    def _handle_missing_ident(self, node: IdentNode):
        name = node.name
        open_, close_ = self._delims_for_syntax(node.syntax)
        raw_token = f'{open_}{name}{close_}'

        mode = self.missing_key_mode or 'error'

        if mode in ('silent', 'raw'):
            # token-level fallback: leave the unresolved token as-is
            return raw_token

        if mode == 'placeholder':
            return f'<missing:{name}>'

        # default: error
        raise MissingKeyError(name, token=raw_token)

    def _handle_missing_call(self, node: CallNode, arg_value: str):
        outer = node.name
        open_, close_ = self._delims_for_syntax(node.syntax)
        raw_token = f'{open_}{outer}({arg_value}){close_}'
        key_repr = f'{outer}({arg_value})'

        mode = self.missing_key_mode or 'error'

        if mode in ('silent', 'raw'):
            return raw_token

        if mode == 'placeholder':
            return f'<missing:{key_repr}>'

        raise MissingKeyError(key_repr, token=raw_token)
