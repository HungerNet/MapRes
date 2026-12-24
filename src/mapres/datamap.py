from dataclasses import dataclass, fields, is_dataclass
from types import FunctionType
from typing import ClassVar, Optional

# syntax identifiers
class syntax:
    braces         = 'braces'           # {{value}}
    dollars        = 'dollars'          # ${value}
    angles         = 'angles'           # <value>
    percents       = 'percents'         # %value%
    pipes          = 'pipes'            # |value|
    colons         = 'colons'           # :value:
    at_tags        = 'at_tags'          # @value@
    paren_dollars  = 'paren_dollars'    # $(value)


# base datamap class
@dataclass
class DataMap:
    '''
    Core datamap class for mapres 3.

    Responsibilities:
        - hold fields
        - optionally evaluate dynamic providers
        - return a dict via as_map()

    Syntax metadata (__syntax__) determines which delimiters
    this map responds to (angle, brace, colon, percent, pipe, etc).

    Mode metadata (__mode__) controls behavior:
        - None: plain static map
        - 'dynamic': values may be provided by callables/providers
        - 'config': config-style maps (no dynamic evaluation)
        - 'callable': map exposes callable methods for nested calls
    '''
    # ClassVar keeps the metadata out of the generated __init__
    __syntax__: ClassVar[Optional[str]] = None
    __mode__: ClassVar[Optional[str]] = None  # 'dynamic', 'config', 'callable', or None
    __namespace__: ClassVar[Optional[str]] = None
    __missing_key__: ClassVar[Optional[str]] = None  # 'error', 'silent', 'placeholder', 'raw', or None (not declared)
    __recursive__: ClassVar[bool] = False
    __max_depth__: ClassVar[int] = 10

    def _get_config_editor(self):
        editor = getattr(self, '_config_editor', None)
        if editor is None:
            raise TypeError('Config editing methods are only available on loaded config datamaps')
        return editor

    def updateKey(self, path, value):
        return self._get_config_editor().update_key(path, value)

    def addKey(self, path, value, *, comment=None, blank_lines_before=0, blank_lines_after=0):
        return self._get_config_editor().add_key(
            path, value, comment, blank_lines_before, blank_lines_after
        )

    def insertKey(
        self, path, value, *, before=None, after=None, comment=None,
        blank_lines_before=0, blank_lines_after=0,
    ):
        return self._get_config_editor().insert_key(
            path, value, before, after, comment, blank_lines_before, blank_lines_after
        )

    def removeKey(self, path):
        return self._get_config_editor().remove_key(path)

    def addComment(self, path, text, *, blank_lines_before=0, blank_lines_after=0):
        return self._get_config_editor().add_comment(
            path, text, blank_lines_before, blank_lines_after
        )

    def insertComment(
        self, text, *, before=None, after=None,
        blank_lines_before=0, blank_lines_after=0,
    ):
        return self._get_config_editor().insert_comment(
            text, before, after, blank_lines_before, blank_lines_after
        )

    def removeComment(self, path, text=None):
        return self._get_config_editor().remove_comment(path, text)

    def save(self, *, overwrite=False):
        '''
        Check and write the config file.

        Raises ConfigChangedError if the file was changed by somebody else since it
        was read. overwrite=True replaces it anyway.
        '''
        return self._get_config_editor().save(overwrite)

    def reload(self):
        '''Read the config file again. Unsaved changes are discarded.'''
        self._get_config_editor().reload()

    def as_map(self):
        '''
        Convert datamap fields into a dictionary, without private (_name) ones.
        If mode='dynamic', evaluate provider functions.

        Callable mode does NOT change as_map() behavior; methods are
        used by the evaluator, not exported as map entries.
        '''
        result = {}
        providers = getattr(self, 'providers', None) if self.__mode__ == 'dynamic' else None

        # dataclass fields
        for f in fields(self):
            if not f.init or f.name.startswith('_'):
                continue

            val = getattr(self, f.name)

            # dynamic provider support
            if self.__mode__ == 'dynamic':
                if isinstance(providers, dict) and f.name in providers:
                    val = providers[f.name]
                if callable(val):
                    val = val()

            result[f.name] = val

        # nested classes > nested dicts
        for cls in reversed(type(self).__mro__):
            for name, obj in vars(cls).items():
                if name == 'fallbacks' and self.__mode__ == 'config':
                    continue  # values for loadConfig(), not keys
                if isinstance(obj, type) and not name.startswith('_'):
                    result[name] = self._class_to_dict(obj)

        return result

    def _class_to_dict(self, cls):
        out = {}

        if is_dataclass(cls):
            dummy = cls()
            for f in fields(dummy):
                if not f.init or f.name.startswith('_'):
                    continue
                out[f.name] = getattr(dummy, f.name)

        for name, obj in cls.__dict__.items():
            if name.startswith('_'):
                continue
            if isinstance(obj, type):
                out[name] = self._class_to_dict(obj)
            elif not is_dataclass(cls) and not callable(obj) and not hasattr(obj, '__get__'):
                # plain nested class: its attributes are the values
                out[name] = obj

        return out


def lazy(method):
    '''
    Let a method of a callable map decide which arguments are evaluated.

    Every argument arrives as a function: call it to get the value. It raises
    MissingKeyError if the argument refers to a key that does not exist.
    '''
    method.__lazy__ = True
    return method


def _rebind_super(namespace, old_cls, new_cls):
    '''Point zero-argument super() in copied methods at the class that replaced theirs.'''
    for obj in namespace.values():
        if isinstance(obj, property):
            candidates = (obj.fget, obj.fset, obj.fdel)
        else:
            candidates = (getattr(obj, '__func__', obj),)
        for func in candidates:
            func = getattr(func, '__wrapped__', func)
            if not isinstance(func, FunctionType):
                continue
            for name, cell in zip(func.__code__.co_freevars, func.__closure__ or ()):
                if name == '__class__' and cell.cell_contents is old_cls:
                    cell.cell_contents = new_cls


def datamap(
    _cls=None, *, syntax=None, mode=None, missing_key=None,
    recursive=None, max_depth=None, namespace=None,
):
    def wrap(cls):
        map_namespace = namespace if namespace is not None else getattr(cls, '__namespace__', None)
        class_namespace = dict(vars(cls))
        # these belong to the original class and must be recreated by the new one
        class_namespace.pop('__dict__', None)
        class_namespace.pop('__weakref__', None)
        class_namespace.update(
            __qualname__=cls.__qualname__,
            __syntax__=syntax,
            __mode__=mode,
            __namespace__=map_namespace,
            __missing_key__=missing_key,
            __recursive__=recursive or False,
            __max_depth__=max_depth or 10,
        )

        bases = tuple(base for base in cls.__bases__ if base is not object)
        if not issubclass(cls, DataMap):
            bases += (DataMap,)

        new_cls = type(cls.__name__, bases, class_namespace)
        _rebind_super(class_namespace, cls, new_cls)
        return dataclass(frozen=False)(new_cls)

    if _cls is not None and isinstance(_cls, type):
        return wrap(_cls)

    return wrap


# syntax-bound decorator factories
class _SyntaxFactory:
    def __init__(self, syntax_name):
        self._syntax = syntax_name

    def __call__(self, _cls=None, **kwargs):
        return datamap(_cls, syntax=self._syntax, **kwargs)

    def config(self, _cls=None, **kwargs):
        return datamap(_cls, syntax=self._syntax, mode='config', **kwargs)

    def dynamic(self, _cls=None, **kwargs):
        return datamap(_cls, syntax=self._syntax, mode='dynamic', **kwargs)

    def callable(self, _cls=None, **kwargs):
        return datamap(_cls, syntax=self._syntax, mode='callable', **kwargs)


datamap.braces        = _SyntaxFactory(syntax.braces)
datamap.dollars       = _SyntaxFactory(syntax.dollars)
datamap.angles        = _SyntaxFactory(syntax.angles)
datamap.percents      = _SyntaxFactory(syntax.percents)
datamap.pipes         = _SyntaxFactory(syntax.pipes)
datamap.colons        = _SyntaxFactory(syntax.colons)
datamap.at_tags       = _SyntaxFactory(syntax.at_tags)

datamap.paren_dollars = _SyntaxFactory(syntax.paren_dollars)

_any_syntax = _SyntaxFactory(None)
datamap.config   = _any_syntax.config
datamap.dynamic  = _any_syntax.dynamic
datamap.callable = _any_syntax.callable
