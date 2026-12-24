from decimal import Decimal
from difflib import get_close_matches
from enum import Enum


def to_text(value) -> str:
    '''How a value is written into a template.'''
    if value is None:
        return ''
    if isinstance(value, Enum):
        return to_text(value.value)
    # str() would switch to scientific notation for values such as 1E+3 or 1E-7
    if isinstance(value, Decimal) and value.is_finite() and abs(value.adjusted()) <= 10_000:
        return format(value, 'f')
    return str(value)


def closest(name, options):
    '''The option a misspelled name probably means, or None.'''
    lowered = {str(option).lower(): str(option) for option in options}
    match = get_close_matches(str(name).lower(), lowered, n=1, cutoff=0.7)
    return lowered[match[0]] if match else None
