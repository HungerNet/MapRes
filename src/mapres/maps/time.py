from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from mapres.datamap import datamap


def safe_zoneinfo(tz: str):
    try:
        return ZoneInfo(tz)
    except Exception:
        return timezone.utc


@datamap.percents.dynamic
class TimeMap:
    _default_tz = safe_zoneinfo("America/Chicago")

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

    def __init__(self, tz: Optional[str] = None):
        self.TZ = safe_zoneinfo(tz) if tz else self._default_tz

    @property
    def providers(self):
        now = lambda: datetime.now(self.TZ)

        return {
            # 24-hour formats
            'hh':   lambda: f'{now().hour:02d}',   # 00–23 padded
            'h':    lambda: str(now().hour),       # 0–23 no pad

            # 12-hour formats
            'h12':  lambda: str((now().hour % 12) or 12),              # 1–12 no pad
            'hh12': lambda: f'{(now().hour % 12) or 12:02d}',          # 01–12 padded
            'ampm': lambda: now().strftime('%p'),                      # AM / PM

            # minutes
            'mm':   lambda: f'{now().minute:02d}',  # 00–59 padded
            'm':    lambda: str(now().minute),      # 0–59 no pad

            # seconds
            'ss':   lambda: f'{now().second:02d}',  # 00–59 padded
            's':    lambda: str(now().second),      # 0–59 no pad

            # milliseconds
            'ms':   lambda: f'{int(now().microsecond / 1000):03d}',

            # date
            'YYYY': lambda: str(now().year),
            'MM':   lambda: f'{now().month:02d}',
            'DD':   lambda: f'{now().day:02d}',

            # weekday
            'weekday': lambda: now().strftime('%A'),
        }


# proxy map
time = TimeMap
