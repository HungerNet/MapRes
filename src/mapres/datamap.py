from dataclasses import dataclass, fields, is_dataclass
from functools import partial
from types import FunctionType
from typing import TYPE_CHECKING, Any, Callable, ClassVar, Dict, Optional, Type, TypeVar, overload

from .schema import Key, safe_repr, to_plain

if TYPE_CHECKING:
    from typing_extensions import dataclass_transform

    from .watcher import ConfigWatcher
else:
    def dataclass_transform():
        return lambda cls: cls


T = TypeVar('T')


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
@dataclass_transform()  # tells type checkers what classes based on it accept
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

    if TYPE_CHECKING:
        raw: ClassVar[Any]  # the YAML of a loaded config; not a field

    def _get_config_editor(self):
        editor = getattr(self, '_config_editor', None)
        if editor is None:
            raise TypeError('Config editing methods are only available on loaded config datamaps')
        return editor

    def updateKey(self, path: str, value: Any) -> Any:
        return self._get_config_editor().update_key(path, value)

    def addKey(
        self, path: str, value: Any, *, comment: Optional[str] = None,
        blank_lines_before: int = 0, blank_lines_after: int = 0,
    ) -> Any:
        return self._get_config_editor().add_key(
            path, value, comment, blank_lines_before, blank_lines_after
        )

    def insertKey(
        self, path: str, value: Any, *, before: Optional[str] = None, after: Optional[str] = None,
        comment: Optional[str] = None, blank_lines_before: int = 0, blank_lines_after: int = 0,
    ) -> Any:
        return self._get_config_editor().insert_key(
            path, value, before, after, comment, blank_lines_before, blank_lines_after
        )

    def moveKey(self, path: str, new_path: str) -> None:
        '''Move or rename a key together with its value and comments.'''
        return self._get_config_editor().move_key(path, new_path)

    def hasKey(self, path: str) -> bool:
        '''Whether the config has a key, also if no field is declared for it.'''
        return self._get_config_editor()._exists(path)

    def removeKey(self, path: str) -> Any:
        return self._get_config_editor().remove_key(path)

    def addComment(
        self, path: str, text: str, *, blank_lines_before: int = 0, blank_lines_after: int = 0,
    ) -> None:
        return self._get_config_editor().add_comment(
            path, text, blank_lines_before, blank_lines_after
        )

    def insertComment(
        self, text: str, *, before: Optional[str] = None, after: Optional[str] = None,
        blank_lines_before: int = 0, blank_lines_after: int = 0,
    ) -> None:
        return self._get_config_editor().insert_comment(
            text, before, after, blank_lines_before, blank_lines_after
        )

    def removeComment(self, path: str, text: Optional[str] = None) -> None:
        return self._get_config_editor().remove_comment(path, text)

    def save(self, *, overwrite: bool = False) -> str:
        '''
        Check and write the config file.

        Raises ConfigChangedError if the file was changed by somebody else since it
        was read. overwrite=True replaces it anyway.
        '''
        return self._get_config_editor().save(overwrite)

    def reload(self) -> None:
        '''Read the config file again. Unsaved changes are discarded.'''
        self._get_config_editor().reload()

    def watch(
        self, on_change: Optional[Callable[[Any], Any]] = None,
        on_error: Optional[Callable[[Exception], Any]] = None, *, interval: float = 1.0,
    ) -> 'ConfigWatcher':
        '''
        Reload the config whenever somebody else changes the file.

        on_change(config) is called after a reload, on_error(error) if the file is
        invalid; the current values then stay. Both run in the watching thread.
        Returns a ConfigWatcher; call its stop() to end it.
        '''
        from .watcher import ConfigWatcher
        self._get_config_editor()
        return ConfigWatcher(self, on_change, on_error, interval)

    def as_map(self) -> Dict[str, Any]:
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

            if self.__mode__ == 'config':
                if isinstance(f.default, Key) and f.default.secret:
                    continue
                val = to_plain(val)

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
                if self.__mode__ == 'config' and is_dataclass(obj):
                    continue  # the type of a section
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


def lazy(method=None, *, handles_missing=False):
    '''
    Let a method of a callable map decide which arguments are evaluated.

    Every argument arrives as a function: call it to get the value. It raises
    MissingKeyError if the argument refers to a key that does not exist.

    handles_missing: the method deals with that error, so MapResolver.check() does
    not report missing keys in its arguments.
    '''
    if method is None:
        return partial(lazy, handles_missing=handles_missing)
    method.__lazy__ = True
    method.__handles_missing__ = handles_missing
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


def _datamap(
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

        if mode == 'config':
            class_namespace.setdefault('__repr__', safe_repr)

        bases = tuple(base for base in cls.__bases__ if base is not object)
        if not issubclass(cls, DataMap):
            bases += (DataMap,)

        new_cls = type(cls.__name__, bases, class_namespace)
        _rebind_super(class_namespace, cls, new_cls)
        return dataclass(frozen=False)(new_cls)

    if _cls is not None and isinstance(_cls, type):
        return wrap(_cls)

    return wrap


class _Decorator:
    '''datamap() with some options already chosen.'''
    def __init__(self, **options):
        self._options = options

    @overload
    def __call__(self, _cls: Type[T], /) -> Type[T]: ...

    @overload
    def __call__(
        self, _cls: None = None, /, *, syntax: Optional[str] = ..., mode: Optional[str] = ...,
        missing_key: Optional[str] = ..., recursive: Optional[bool] = ...,
        max_depth: Optional[int] = ..., namespace: Optional[str] = ...,
    ) -> Callable[[Type[T]], Type[T]]: ...

    def __call__(self, _cls: Any = None, /, **options: Any) -> Any:
        return _datamap(_cls, **{**self._options, **options})


class _SyntaxDecorator(_Decorator):
    def __init__(self, **options):
        super().__init__(**options)
        self.config = _Decorator(**options, mode='config')
        self.dynamic = _Decorator(**options, mode='dynamic')
        self.callable = _Decorator(**options, mode='callable')


class _DataMapDecorator(_SyntaxDecorator):
    def __init__(self):
        super().__init__()
        self.braces        = _SyntaxDecorator(syntax=syntax.braces)
        self.dollars       = _SyntaxDecorator(syntax=syntax.dollars)
        self.angles        = _SyntaxDecorator(syntax=syntax.angles)
        self.percents      = _SyntaxDecorator(syntax=syntax.percents)
        self.pipes         = _SyntaxDecorator(syntax=syntax.pipes)
        self.colons        = _SyntaxDecorator(syntax=syntax.colons)
        self.at_tags       = _SyntaxDecorator(syntax=syntax.at_tags)
        self.paren_dollars = _SyntaxDecorator(syntax=syntax.paren_dollars)


datamap = _DataMapDecorator()
