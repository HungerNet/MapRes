from datetime import date, datetime, time, timedelta, timezone, tzinfo
from decimal import Decimal
from typing import Optional, Union

from mapres.datamap import datamap

from .math import _as_decimal, _as_digits
from .time import _zone


_UNITS = (('d', 86400), ('h', 3600), ('m', 60), ('s', 1))


@datamap.paren_dollars.callable(namespace='dates')
class DateMap:
    '''Durations, and dates other than the current one, for callable templates.'''

    def __init__(self, tz: Optional[Union[str, tzinfo]] = None):
        '''tz: time zone name or tzinfo that dates are shown in. Default: that of the system.'''
        self._tz = _zone(tz)

    def duration(self, seconds, units=2):
        '''Seconds as `3h 12m`. units: how many units to show at most.'''
        if isinstance(seconds, timedelta):
            seconds = seconds.total_seconds()
        units = _as_digits(units)
        if units < 1:
            raise ValueError('units must be at least 1')
        number = _as_decimal(seconds)
        rest = int(abs(number))
        parts = []
        for name, size in _UNITS:
            amount, rest = divmod(rest, size)
            if amount or parts:
                parts.append((amount, name))
        text = ' '.join(f'{amount}{name}' for amount, name in parts[:units] if amount)
        return ('-' if number < 0 else '') + text if text else '0s'

    def date(self, value, pattern='%Y-%m-%d'):
        '''A date, an ISO text such as 2026-01-31T18:00, or seconds since 1970, in a strftime pattern.'''
        return self._as_datetime(value).strftime(str(pattern))

    def _as_datetime(self, value):
        if isinstance(value, str):
            text = value.strip()
            try:
                value = datetime.fromisoformat(text[:-1] + '+00:00' if text[-1:] in ('Z', 'z') else text)
            except ValueError:
                try:
                    value = Decimal(text)
                except ArithmeticError:
                    raise ValueError(f'{text!r} is not a date') from None
        if isinstance(value, datetime):
            # a time without a zone is shown as it was written
            return value if value.tzinfo is None else self._local(value)
        if isinstance(value, date):
            return datetime.combine(value, time())
        return self._local(datetime.fromtimestamp(float(_as_decimal(value)), tz=timezone.utc))

    def _local(self, value):
        return datetime.fromtimestamp(value.timestamp(), tz=timezone.utc).astimezone(self._tz)


dates = DateMap
