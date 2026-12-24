from mapres.datamap import datamap, lazy
from mapres.exceptions import MissingKeyError
from mapres.text import to_text

from .math import _as_decimal


_FALSE = ('', 'false', 'no', 'off', '0')
_TRUE = ('true', 'yes', 'on', '1')


def _is_true(value):
    # values from files are often text, where bool('false') would be True
    if isinstance(value, str):
        return value.strip().lower() not in _FALSE
    return bool(value)


def _as_number(value):
    try:
        return _as_decimal(value)
    except (TypeError, ValueError):
        return None


def _is_equal(left, right):
    if isinstance(right, bool):
        left, right = right, left
    if isinstance(left, bool):
        text = to_text(right).strip().lower()
        return text in (_TRUE if left else _FALSE)
    numbers = _as_number(left), _as_number(right)
    if None not in numbers:
        return numbers[0] == numbers[1]
    return to_text(left) == to_text(right)


@datamap.paren_dollars.callable(namespace='logic')
class LogicMap:
    '''Fallbacks, conditions and comparisons for callable templates.'''

    @lazy(handles_missing=True)
    def default(self, *values):
        '''The first value that exists and is not null.'''
        if not values:
            raise ValueError('default requires at least one argument')
        missing = None
        for value in values:
            try:
                result = value()
            except MissingKeyError as exc:
                missing = exc
                continue
            missing = None
            if result is not None:
                return result
        if missing is not None:
            raise missing
        return None

    @lazy(handles_missing=True)
    def exists(self, value):
        '''Whether a key exists and is not null.'''
        try:
            return value() is not None
        except MissingKeyError:
            return False

    @lazy
    def if_(self, condition, then, otherwise=lambda: ''):
        '''`then` if the condition is true, else `otherwise`. The other one is not evaluated.'''
        return then() if _is_true(condition()) else otherwise()

    @lazy
    def and_(self, *values):
        return all(_is_true(value()) for value in values)

    @lazy
    def or_(self, *values):
        return any(_is_true(value()) for value in values)

    def not_(self, value):
        return not _is_true(value)

    def eq(self, left, right):
        return _is_equal(left, right)

    def ne(self, left, right):
        return not _is_equal(left, right)

    def lt(self, left, right):
        return _as_decimal(left) < _as_decimal(right)

    def le(self, left, right):
        return _as_decimal(left) <= _as_decimal(right)

    def gt(self, left, right):
        return _as_decimal(left) > _as_decimal(right)

    def ge(self, left, right):
        return _as_decimal(left) >= _as_decimal(right)


logic = LogicMap()
