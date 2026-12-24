from collections.abc import Mapping

from mapres.datamap import datamap
from mapres.text import to_text

from .math import _as_decimal


_ALIGN = {'left': '<', 'right': '>', 'center': '^'}

# templates can be written by users; refuse to build texts that fill the memory
_MAX_LENGTH = 1_000_000


def _as_int(value, name, minimum=0, maximum=_MAX_LENGTH):
    number = _as_decimal(value)
    if number != number.to_integral_value():
        raise ValueError(f'{name} must be a whole number')
    if not minimum <= number <= maximum:
        raise ValueError(f'{name} must be between {minimum} and {maximum}')
    return int(number)


def _limited(length):
    if length > _MAX_LENGTH:
        raise ValueError('The text is too long')


@datamap.paren_dollars.callable(namespace='strings')
class StringMap:
    def upper(self, value: str) -> str:
        return to_text(value).upper()

    def lower(self, value: str) -> str:
        return to_text(value).lower()

    def title(self, value: str) -> str:
        return to_text(value).title()

    def capitalize(self, value: str) -> str:
        return to_text(value).capitalize()

    def trim(self, value: str) -> str:
        return to_text(value).strip()

    def replace(self, value, old, new='') -> str:
        text, old, new = to_text(value), to_text(old), to_text(new)
        if not old:
            raise ValueError('replace needs a text to look for')
        _limited(len(text) + text.count(old) * (len(new) - len(old)))
        return text.replace(old, new)

    def join(self, values, separator=', ') -> str:
        '''The items of a list, or the names of a mapping, as one text.'''
        if not isinstance(values, (list, tuple, Mapping)):
            raise TypeError('join needs a list')
        items, separator = [to_text(value) for value in values], to_text(separator)
        _limited(sum(map(len, items)) + len(separator) * len(items))
        return separator.join(items)

    def length(self, value) -> int:
        '''The number of items of a list or mapping, or of characters.'''
        return len(value) if isinstance(value, (list, tuple, Mapping)) else len(to_text(value))

    def truncate(self, value, length, end='…') -> str:
        '''At most `length` characters, with `end` in place of what is cut off.'''
        text, length, end = to_text(value), _as_int(length, 'length'), to_text(end)
        if len(text) <= length:
            return text
        return (text[:max(length - len(end), 0)].rstrip() + end)[:length]

    def pad(self, value, width, align='left', fill=' ') -> str:
        text, width, fill = to_text(value), _as_int(width, 'width', maximum=1000), to_text(fill)
        if len(fill) != 1:
            raise ValueError('fill must be one character')
        if align not in _ALIGN:
            raise ValueError('align must be left, right or center')
        return format(text, f'{fill}{_ALIGN[align]}{width}') if width else text

    def plural(self, count, one, many=None) -> str:
        '''`one` if the count is 1, else `many`, or `one` with an s.'''
        if _as_decimal(count) == 1:
            return to_text(one)
        return to_text(one) + 's' if many is None else to_text(many)


strings = StringMap()
