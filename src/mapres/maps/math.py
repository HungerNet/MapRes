from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from mapres.datamap import datamap


def _as_decimal(value):
    if isinstance(value, bool):
        raise TypeError('Boolean values are not numeric arguments')
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, (int, float, str)):
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f'{value!r} is not a valid number') from exc
    else:
        raise TypeError(f'{type(value).__name__} is not a supported numeric argument')

    if not number.is_finite():
        raise ValueError('Numeric arguments must be finite')
    return number


def _as_digits(value):
    number = _as_decimal(value)
    integral = number.to_integral_value()
    if number != integral:
        raise ValueError('Rounding digits must be an integer')
    return int(integral)


@datamap.paren_dollars.callable(namespace='math')
class MathMap:
    '''Decimal-based numeric operations for callable templates.'''

    def round(self, value, digits=0, trim_zeros=False):
        number = _as_decimal(value)
        digits = _as_digits(digits)
        quantum = Decimal(1).scaleb(-digits)
        rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)

        if not trim_zeros:
            return rounded

        text = format(rounded, 'f')
        if '.' in text:
            text = text.rstrip('0').rstrip('.')
        if text in ('-0', ''):
            text = '0'
        return text

    def abs(self, value):
        return abs(_as_decimal(value))

    def floor(self, value):
        return int(_as_decimal(value).to_integral_value(rounding=ROUND_FLOOR))

    def ceil(self, value):
        return int(_as_decimal(value).to_integral_value(rounding=ROUND_CEILING))

    def min(self, *values):
        if not values:
            raise ValueError('min requires at least one argument')
        return min(_as_decimal(value) for value in values)

    def max(self, *values):
        if not values:
            raise ValueError('max requires at least one argument')
        return max(_as_decimal(value) for value in values)


math = MathMap()