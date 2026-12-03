from .tokenizer import Tokenizer
from .parser import Parser
from .evaluator import Evaluator
from .layers import LayerStack
from .cache import LRUCache
from .exceptions import MapResError
from collections.abc import Mapping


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
        - caching (optional)
        - per-map missing-key modes via __missing_key__
    '''

    def __init__(self, layers=None, cache: bool = False, cache_size: int = 1024):
        self.layers = layers or LayerStack()
        self.cache_enabled = cache
        self.cache = LRUCache(cache_size) if cache else None

    # public api
    def res(self, text: str, *, extra_maps=None, override_maps=None, **ctx) -> str:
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

            # caching
            cache_key = None
            if self.cache_enabled:
                map_signature = self._cache_map_signature(layerstack)
                if map_signature is not None:
                    cache_key = (text, self._freeze(ctx), map_signature)
                    cached = self.cache.get(cache_key)
                    if cached is not None:
                        return cached

            # build working layerstack
            # determine missing-key mode
            missing_mode = self._resolve_missing_key_mode(layerstack)

            # tokenize
            tokens = Tokenizer(text).tokenize()

            # parse
            ast = Parser(tokens).parse()

            # evaluate
            evaluator = Evaluator(layerstack, ctx, missing_key_mode=missing_mode)
            result = evaluator.evaluate(ast)

            # store cache
            if self.cache_enabled and cache_key is not None:
                self.cache.set(cache_key, result)

            return result

        except MapResError as exc:
            # propagate MapResError as-is
            raise

        except Exception as exc:
            # wrap any other exception
            raise MapResError(f'Resolver error: {exc}') from exc

    def _freeze(self, value):
        if isinstance(value, Mapping):
            items = []
            for key, item in value.items():
                frozen_key = self._freeze(key)
                frozen_item = self._freeze(item)
                if frozen_key is None or frozen_item is None:
                    return None
                items.append((frozen_key, frozen_item))
            return ('mapping', tuple(sorted(items, key=repr)))
        if isinstance(value, (list, tuple)):
            items = tuple(self._freeze(item) for item in value)
            if any(item is None for item in items):
                return None
            return (type(value).__name__, items)
        if isinstance(value, (set, frozenset)):
            items = tuple(self._freeze(item) for item in value)
            if any(item is None for item in items):
                return None
            return (type(value).__name__, tuple(sorted(items, key=repr)))
        if value is None:
            return ('NoneType',)
        if type(value) in (str, int, float, bool, bytes):
            return (type(value).__qualname__, value)
        return None

    def _cache_map_signature(self, layerstack):
        signature = []
        for map_ in layerstack.all_maps():
            if getattr(map_, '__mode__', None) == 'dynamic':
                return None
            if hasattr(map_, 'as_map'):
                data = map_.as_map()
            elif isinstance(map_, Mapping):
                data = map_
            else:
                return None
            metadata = (
                getattr(map_, '__syntax__', None),
                getattr(map_, '__missing_key__', None),
                getattr(map_, '__recursive__', None),
                getattr(map_, '__max_depth__', None),
            )
            frozen_data = self._freeze(data)
            if frozen_data is None:
                return None
            signature.append((metadata, frozen_data))
        return tuple(signature)

    # layerstack building
    def _build_layerstack(self, extra_maps, override_maps):
        '''
        Build a temporary layerstack for this resolution call.
        Supports:
            - override maps (priority 0)
            - extra maps (priority 999)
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

        First map that defines __missing_key__ wins.
        Defaults to 'error' if none are set.
        '''
        for m in layerstack.all_maps():
            mode = getattr(m, '__missing_key__', None)
            if mode is not None:
                return mode
        return 'error'


# simple global usage
_DEFAULT_RESOLVER = MapResolver()

def setGlobalMaps(*maps, priority=0):
    '''
    Register one or more global maps.
    Supports:
        - classes
        - instances
        - lists/tuples of maps
    '''

    flat = []

    # flatten lists/tuples
    for m in maps:
        if isinstance(m, (list, tuple)):
            flat.extend(m)
        else:
            flat.append(m)

    for m in flat:
        _DEFAULT_RESOLVER.layers.add_layer(m, priority=priority)


def res(text: str, **ctx) -> str:
    '''Simple global resolution.'''
    return _DEFAULT_RESOLVER.res(text, **ctx)

def rprint(text: str, *args, sep=' ', end='\n', file=None, flush=False, **ctx) -> None:
    '''Simple global resolution and print.'''
    print(res(text, **ctx), *args, sep=sep, end=end, file=file, flush=flush)

res.setGlobalMaps = setGlobalMaps
rprint.setGlobalMaps = setGlobalMaps
