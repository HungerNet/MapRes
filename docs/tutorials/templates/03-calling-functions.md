# 03 · Calling functions

This builds on [02](02-maps-and-layers.md): you can load ready-made maps.

## What you will build

A performance line that calculates, rounds and formats raw measurements in the template, so your code
only has to deliver the numbers.

```text
SURVIVAL  TPS 19.6  MSPT 12.35  RAM 47%  up 3h 12m
LOBBY  TPS 20  MSPT 3.1  RAM 9%  up 45m
```

## Step 1: call a function

```python
from mapres import MapResolver, maps

resolver = MapResolver()
resolver.layers.add_layer([{'name': 'smp', 'tps': '19.5612', 'offset': -2.5}, maps.strings, maps.math])

resolver.res('{{upper(name)}}')      # 'SMP'
resolver.res('{{round(tps, 1)}}')    # '19.6'
```

`maps.strings` and `maps.math` are **callable maps**: their functions become available once
the map is loaded. Inside the parentheses a bare word is a key, `'text'` is text, and
numbers are numbers. Numbers stored as text work too.

## Step 2: name your arguments

```python
resolver.res('{{round(tps, digits=2)}}')                        # '19.56'
resolver.res('{{round(20.0, digits=1, trim_zeros=True)}}')      # '20'
```

## Step 3: put calls inside calls

```python
resolver.res('{{round(abs(offset))}}')                 # '3'
resolver.res('{{upper(default_name)}}', default_name='lobby')   # 'LOBBY'
resolver.res("{{upper('hi {{name}}')}}")               # 'HI SMP'
```

An inner call needs no delimiters of its own. Inside a quoted string it does, because
everything there is text except tokens written in the call's own delimiter.

## Step 4: calculate and count

```python
resolver.layers.add_layer([maps.dates(), {'players': ['Alex', 'Sam'], 'slots': 20}])

resolver.res('{{percent(length(players), slots)}}% full')       # '10% full'
resolver.res("{{length(players)}} {{plural(length(players), 'player')}}: {{join(players)}}")   # '2 players: Alex, Sam'
resolver.res('up {{duration(11520)}}')                          # 'up 3h 12m'
```

`maps.dates()` has functions for durations and dates. Dates are shown in the time zone of the system,
or in one you choose: `maps.dates('Europe/Berlin')`.

## Complete program

```python
from mapres import MapResolver, maps

SAMPLES = [
    {'name': 'survival', 'tps': '19.5612', 'mspt': 12.3456, 'ram': {'used': 3850, 'total': 8192}, 'uptime': 11520},
    {'name': 'lobby', 'tps': '20.0', 'mspt': 3.1, 'ram': {'used': 380, 'total': 4096}, 'uptime': 2700},
]
LINE = (
    '{{upper(name)}}  TPS {{round(tps, 1, trim_zeros=True)}}  '
    'MSPT {{round(mspt, 2, trim_zeros=True)}}  RAM {{percent(ram.used, ram.total)}}%  '
    'up {{duration(uptime)}}'
)

resolver = MapResolver()
resolver.layers.add_layer([maps.strings, maps.math, maps.dates()])

for sample in SAMPLES:
    print(resolver.res(LINE, **sample))
```

## How it works

```
{{round(abs(offset), 1)}}
   │      │     └─ key    ──► looked up like any token: -2.5
   │      └─ inner call   ──► 2.5, handed over as a number
   └─ outer call          ──► 2.5, written as text
```

- **Values are passed as values.** The result of an inner call or token is never read as
  template source again, so a name such as `Hello, World` is one argument, not two.
- **Short or full name:** `upper(...)` finds the first loaded map with that function,
  `strings.upper(...)` names the map. Use the full name when two maps share a function.
- `round()` rounds halves up (`2.5` becomes `3`) and calculates with decimals, so there are
  no surprises such as `0.30000000000000004`.
- The built-in functions answer to `{{...}}` and `$(...)`.
  [Functions](../../functions.md) lists all of them.

## Next

[04 · Fallbacks and conditions](04-fallbacks-and-conditions.md): templates that react to the data.
