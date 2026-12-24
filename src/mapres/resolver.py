from typing import List

from .checker import Checker, TemplateProblem
from .tokenizer import DELIMITERS, Tokenizer
from .parser import Parser
from .evaluator import Evaluator
from .layers import LayerStack
from .cache import LRUCache
from .exceptions import MapResError


_SYNTAX_NAMES = [name for name, *_ in DELIMITERS]


def _check_syntaxes(syntaxes):
    if syntaxes is None:
        return None
    syntaxes = frozenset([syntaxes] if isinstance(syntaxes, str) else syntaxes)
    unknown = syntaxes.difference(_SYNTAX_NAMES)
    if unknown:
        raise ValueError(
            f'Unknown syntaxes: {", ".join(sorted(map(repr, unknown)))} '
            f'(choose from {", ".join(_SYNTAX_NAMES)})'
        )
    return syntaxes


class MapResolver:
    '''
    AST-based resolver for mapres.

    Pipeline:
        tokenize → parse → evaluate → return string

    Supports:
        - hierarchical identifiers
        - nested tokens (single argument)
        - multiple map layers
        - ctx fallback
        - caching of parsed templates (optional)
        - per-map missing-key modes via __missing_key__
    '''

    def __init__(self, layers=None, cache: bool = False, cache_size: int = 1024, syntaxes=None):
        '''
        syntaxes: names of the delimiters to treat as tokens, such as
            ['braces', 'angles']. Everything else is plain text. Default: all.
        '''
        self.syntaxes = _check_syntaxes(syntaxes)
        self.layers = layers or LayerStack()
        self.cache_enabled = cache
        self.cache = LRUCache(cache_size) if cache else None

    # public api
    def res(self, text: str, /, *, extra_maps=None, override_maps=None, **ctx) -> str:
        '''
        Resolve a template string using:
            - tokenizer
            - parser
            - evaluator
            - layerstack
            - ctx

        Missing-key behavior is controlled by:
            - datamap.__missing_key__ on any map in the layerstack
              ('error', 'silent', 'placeholder', 'raw')
        '''

        try:
            layerstack = self._build_layerstack(extra_maps, override_maps)

            # determine missing-key mode
            missing_mode = self._resolve_missing_key_mode(layerstack)

            ast = self._parse(text)

            # evaluate
            evaluator = Evaluator(
                layerstack, ctx, missing_key_mode=missing_mode, syntaxes=self.syntaxes
            )
            return evaluator.evaluate(ast)

        except MapResError:
            # propagate MapResError as-is
            raise

        except Exception as exc:
            # wrap any other exception
            raise MapResError(f'Resolver error: {exc}') from exc

    def check(self, text: str, /, *, extra_maps=None, override_maps=None, **ctx) -> List[TemplateProblem]:
        '''
        Find unknown keys and functions in a template without rendering it.

        Functions of callable maps are not called. Give the values that res() will get as well, or
        examples of them. Returns an empty list if nothing is wrong.
        '''
        try:
            node = self._parse(text)
        except MapResError as exc:
            return [TemplateProblem(text, str(exc))]
        layerstack = self._build_layerstack(extra_maps, override_maps)
        return Checker(layerstack, ctx, syntaxes=self.syntaxes).check(node)

    def _parse(self, text: str):
        # Parsing depends only on the text, so a cached template can never go
        # stale. Results can: maps, ctx and callables may change between calls.
        key = (text, self.syntaxes)
        ast = self.cache.get(key) if self.cache_enabled else None
        if ast is None:
            ast = Parser(Tokenizer(text, syntaxes=self.syntaxes).tokenize()).parse()
            if self.cache_enabled:
                self.cache.set(key, ast)
        return ast

    # layerstack building
    def _build_layerstack(self, extra_maps, override_maps):
        '''
        Build a temporary layerstack for this resolution call.
        Supports:
            - override maps (before every layer)
            - extra maps (after every layer)
            - normal layers (existing priorities)
        '''

        if override_maps is not None or extra_maps is not None:
            temp = self.layers.clone()
            priorities = [layer.priority for layer in temp.layers]
            if override_maps is not None:
                temp.add_layer(override_maps, priority=min(priorities, default=0) - 1)
            if extra_maps is not None:
                priorities = [layer.priority for layer in temp.layers]
                temp.add_layer(extra_maps, priority=max(priorities, default=0) + 1)
            return temp

        return self.layers

    def _resolve_missing_key_mode(self, layerstack: LayerStack) -> str:
        '''
        Determine missing-key mode from maps in the given layerstack.

        First map declared with missing_key=... wins.
        Defaults to 'error' if none are set.
        '''
        for m in layerstack.all_maps():
            mode = getattr(m, '__missing_key__', None)
            if mode is not None:
                return mode
        return 'error'


# simple global usage
_DEFAULT_RESOLVER = MapResolver()

def setGlobalMaps(*maps, priority=0, syntaxes=None):
    '''
    Register one or more global maps.
    Supports:
        - classes
        - instances
        - lists/tuples of maps

    syntaxes limits which delimiters res() and rprint() treat as tokens.
    '''
    if syntaxes is not None:
        _DEFAULT_RESOLVER.syntaxes = _check_syntaxes(syntaxes)

    flat = []

    # flatten lists/tuples
    for m in maps:
        if isinstance(m, (list, tuple)):
            flat.extend(m)
        else:
            flat.append(m)

    for m in flat:
        _DEFAULT_RESOLVER.layers.add_layer(m, priority=priority)


def res(text: str, /, **ctx) -> str:
    '''Simple global resolution.'''
    return _DEFAULT_RESOLVER.res(text, **ctx)

def rprint(*args, sep=' ', end='\n', file=None, flush=False, **ctx) -> None:
    '''Print like print(), resolving every string argument first.'''
    resolved = [res(arg, **ctx) if isinstance(arg, str) else arg for arg in args]
    print(*resolved, sep=sep, end=end, file=file, flush=flush)

res.setGlobalMaps = setGlobalMaps
rprint.setGlobalMaps = setGlobalMaps
