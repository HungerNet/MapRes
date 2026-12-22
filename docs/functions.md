# Functions

Built-in functions for `{{...}}` and `$(...)` tokens. Load the maps you want:

```python
from mapres import MapResolver, maps

resolver = MapResolver(syntaxes=['braces', 'percents', 'angles'])
resolver.layers.add_layer([maps.logic, maps.strings, maps.math])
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

## Math

`maps.math`, full names `math.<function>`. Arguments are numbers, or text that contains one.

| Function | Example | Result |
| --- | --- | --- |
| `round(value, digits=0, trim_zeros=False)` | `round(4.256, 2)` | `4.26` |
| `abs(value)` | `abs(-2.5)` | `2.5` |
| `floor(value)`, `ceil(value)` | `floor(2.7)`, `ceil(2.1)` | `2`, `3` |
| `min(a, b, ...)`, `max(a, b, ...)` | `max(1, 2.5)` | `2.5` |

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
