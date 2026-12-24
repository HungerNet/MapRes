# Functions

Built-in functions for `{{...}}` and `$(...)` tokens. Load the maps you want:

```python
from mapres import MapResolver, maps

resolver = MapResolver(syntaxes=['braces', 'percents', 'angles'])
resolver.layers.add_layer([maps.logic, maps.strings, maps.math, maps.dates('Europe/Berlin')])
```

To write your own, see [Callable maps](datamaps.md#callable-maps).

## Logic

`maps.logic`, full names `logic.<function>`.

| Function | Returns |
| --- | --- |
| `default(a, b, ...)` | the first argument that exists and is not null |
| `if(condition, then, otherwise)` | `then` or `otherwise`; nothing if `otherwise` is left out |
| `exists(key)` | whether the key exists and is not null |
| `and(a, b, ...)`, `or(a, b, ...)`, `not(a)` | `True` or `False` |
| `eq(a, b)`, `ne(a, b)` | equal, not equal |
| `lt(a, b)`, `le(a, b)`, `gt(a, b)`, `ge(a, b)` | `<`, `<=`, `>`, `>=` for numbers |

```python
resolver.res("{{default(nick, name, 'Guest')}}", nick=None)               # 'Guest'
resolver.res("{{if(ge(tps, 18), 'fine', 'lagging')}}", tps='19.5')        # 'fine'
resolver.res("{{if(or(vip, eq(rank, 'admin')), '*')}}", vip=False, rank='admin')   # '*'
```

- The text `false`, `no`, `off`, `0` and empty text count as false, in any case.
- `eq` and `ne` compare numbers as numbers (`'1.0'` equals `1`), everything else as text.
- `lt`, `le`, `gt` and `ge` raise an error if an argument is not a number.
- `default`, `if`, `exists`, `and` and `or` evaluate only the arguments they need.
- A missing key in a condition is an error. Wrap it in `default()` or `exists()` if it is optional.

## Strings

`maps.strings`, full names `strings.<function>`.

| Function | Example | Result |
| --- | --- | --- |
| `upper(value)` | `upper('smp one')` | `SMP ONE` |
| `lower(value)` | `lower('SMP One')` | `smp one` |
| `title(value)` | `title('smp one')` | `Smp One` |
| `capitalize(value)` | `capitalize('smp one')` | `Smp one` |
| `trim(value)` | `trim('  smp  ')` | `smp` |
| `replace(value, old, new='')` | `replace('a_b', '_', ' ')` | `a b` |
| `truncate(value, length, end='…')` | `truncate('Hello world', 8)` | `Hello w…` |
| `pad(value, width, align='left', fill=' ')` | `pad(7, 3, 'right', '0')` | `007` |
| `join(values, separator=', ')` | `join(players)` | `Alex, Sam` |
| `length(value)` | `length(players)` | `2` |
| `plural(count, one, many=None)` | `plural(2, 'player')` | `players` |

```python
resolver.res("{{length(players)}} {{plural(length(players), 'player')}}: {{join(players)}}",
             players=['Alex', 'Sam'])                    # '2 players: Alex, Sam'
resolver.res("{{n}} {{plural(n, 'child', 'children')}}", n=1)   # '1 child'
```

- `length` counts the items of a list or mapping, and the characters of everything else.
- `join` takes a list, or a mapping to join its keys.
- `truncate` never returns more than `length` characters, `end` included.
- `align` is `left`, `right` or `center`.
- `plural` returns only the word. Without `many`, it adds an `s`.

## Math

`maps.math`, full names `math.<function>`. Arguments are numbers, or text that contains one.

| Function | Example | Result |
| --- | --- | --- |
| `round(value, digits=0, trim_zeros=False)` | `round(4.256, 2)` | `4.26` |
| `abs(value)` | `abs(-2.5)` | `2.5` |
| `floor(value)`, `ceil(value)` | `floor(2.7)`, `ceil(2.1)` | `2`, `3` |
| `min(a, b, ...)`, `max(a, b, ...)` | `max(1, 2.5)` | `2.5` |
| `add(a, b, ...)`, `sub(a, b)` | `add(0.1, 0.2)` | `0.3` |
| `mul(a, b, ...)`, `div(a, b)` | `div(10, 4)` | `2.5` |
| `percent(part, total, digits=0)` | `percent(3, 8, 1)` | `37.5` |

```python
resolver.res('{{percent(online, slots)}}% full, {{sub(slots, online)}} free', online=15, slots=20)
# '75% full, 5 free'
```

Sums and products are exact. `div()` keeps 28 digits, so combine it with `round()`. Dividing by zero
is an error.

`round()` rounds halves up and keeps the digits you ask for. `trim_zeros=True` drops zeros at
the end:

```python
resolver.res('{{round(2.5)}}')                       # '3'
resolver.res('{{round(20, 2)}}')                     # '20.00'
resolver.res('{{round(20, 2, trim_zeros=True)}}')    # '20'
```

## Time

`maps.time(tz=None)` answers to `%percent%` tokens. `tz` is a name such as `'Europe/Berlin'` or a
`tzinfo`; without it, the time zone of the system is used. An unknown name raises `ValueError`.

| Token | Example | Token | Example |
| --- | --- | --- | --- |
| `%hh%`, `%h%` | `09`, `9` | `%ms%` | `042` |
| `%hh12%`, `%h12%` | `09`, `9` | `%YYYY%` | `2026` |
| `%ampm%` | `AM` | `%MM%` | `01` |
| `%mm%`, `%m%` | `05`, `5` | `%DD%` | `31` |
| `%ss%`, `%s%` | `07`, `7` | `%weekday%` | `Saturday` |

```python
from datetime import timezone

resolver.layers.add_layer(maps.time(timezone.utc))
print(resolver.res('%YYYY%-%MM%-%DD% %hh%:%mm%'))
```

## Dates and durations

`maps.dates(tz=None)`, full names `dates.<function>`. `tz` works as in `maps.time`.

| Function | Example | Result |
| --- | --- | --- |
| `duration(seconds, units=2)` | `duration(11520)` | `3h 12m` |
| `date(value, pattern='%Y-%m-%d')` | `date('2026-01-31T18:00:00Z', '%d.%m.%Y %H:%M')` | `31.01.2026 19:00` |

```python
from datetime import timedelta

resolver.res('{{duration(90061)}} or {{duration(90061, units=4)}}')   # '1d 1h or 1d 1h 1m 1s'
resolver.res('{{duration(left)}}', left=timedelta(minutes=5))         # '5m'
resolver.res("{{date(joined, '%d %B %Y')}}", joined=1767225600)       # '01 January 2026'
```

- `duration` shows days, hours, minutes and seconds, and leaves out parts that are zero. `units`
  is the number of units, counted from the largest one. The rest is cut off, not rounded.
- `date` takes a `datetime` or `date`, an ISO text, or seconds since 1970. The pattern is that of
  Python's [`strftime`](https://docs.python.org/3/library/datetime.html#format-codes).
- Dates with a time zone are converted to `tz`. Dates without one are shown as they are.

## Colors

Three maps with the same `<angle>` tokens: `maps.ascii_colors` (terminal), `maps.mc_colors`
(Minecraft `§` codes) and `maps.strip_colors` (removes them).

```python
resolver.res('<red><bold>Stop<reset>', extra_maps=maps.mc_colors)      # '§c§lStop§r'
resolver.res('<red><bold>Stop<reset>', extra_maps=maps.strip_colors)   # 'Stop'
```

- Everywhere: `black`, `dark_blue`, `dark_green`, `dark_aqua`, `dark_red`, `dark_purple`, `gold`,
  `gray`, `dark_gray`, `blue`, `green`, `aqua`, `red`, `light_purple`, `yellow`, `white`, `reset`,
  `bold`, `italic`
- Terminal only, nothing in Minecraft: `orange`, `pink`, `light_blue`, `light_green`, `purple`,
  `brown`, `lime`, `teal`, `violet`

`maps.ColorMap` is the class behind them. `maps.ColorMap(red='[r]')` creates your own set; the names you
leave out keep their terminal codes.
