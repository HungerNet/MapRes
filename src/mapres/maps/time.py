from datetime import datetime, tzinfo
from typing import Optional, Union
from zoneinfo import ZoneInfo
from mapres.datamap import datamap


def _zone(tz):
    if tz is None or isinstance(tz, tzinfo):
        return tz
    try:
        return ZoneInfo(tz)
    except (KeyError, ValueError, OSError) as exc:
        raise ValueError(
            f'Unknown time zone {tz!r}. Use a name such as "Europe/Berlin"; '
            'if the name is right, install the tzdata package'
        ) from exc


@datamap.percents.dynamic
class TimeMap:
    hh: Optional[str] = None
    h: Optional[str] = None
    h12: Optional[str] = None
    hh12: Optional[str] = None
    ampm: Optional[str] = None
    mm: Optional[str] = None
    m: Optional[str] = None
    ss: Optional[str] = None
    s: Optional[str] = None
    ms: Optional[str] = None
    YYYY: Optional[str] = None
    MM: Optional[str] = None
    DD: Optional[str] = None
    weekday: Optional[str] = None

    def __init__(self, tz: Optional[Union[str, tzinfo]] = None):
        '''tz: time zone name or tzinfo. Default: the time zone of the system.'''
        self.TZ = _zone(tz)

    @property
    def providers(self):
        now = datetime.now(self.TZ)  # one moment for every field

        return {
            # 24-hour formats
            'hh':   lambda: f'{now.hour:02d}',   # 00–23 padded
            'h':    lambda: str(now.hour),       # 0–23 no pad

            # 12-hour formats
            'h12':  lambda: str((now.hour % 12) or 12),              # 1–12 no pad
            'hh12': lambda: f'{(now.hour % 12) or 12:02d}',          # 01–12 padded
            'ampm': lambda: now.strftime('%p'),                      # AM / PM

            # minutes
            'mm':   lambda: f'{now.minute:02d}',  # 00–59 padded
            'm':    lambda: str(now.minute),      # 0–59 no pad

            # seconds
            'ss':   lambda: f'{now.second:02d}',  # 00–59 padded
            's':    lambda: str(now.second),      # 0–59 no pad

            # milliseconds
            'ms':   lambda: f'{int(now.microsecond / 1000):03d}',

            # date
            'YYYY': lambda: str(now.year),
            'MM':   lambda: f'{now.month:02d}',
            'DD':   lambda: f'{now.day:02d}',

            # weekday
            'weekday': lambda: now.strftime('%A'),
        }


# proxy map
time = TimeMap
