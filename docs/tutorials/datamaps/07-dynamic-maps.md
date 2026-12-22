# 07 · Dynamic maps

This builds on [06](06-your-first-datamap.md): you can write a datamap.

## What you will build

A log line with the current time and live player numbers. The template stays the same while
the values change.

```text
[12:34:56] 1 online: Alex
[12:34:56] 2 online: Alex, Sam
```

## Step 1: use the time map

```python
from mapres import MapResolver, maps

resolver = MapResolver(syntaxes=['braces', 'percents'])
resolver.layers.add_layer(maps.time('Europe/Berlin'))

print(resolver.res('It is %hh%:%mm% on a %weekday%'))
```

`maps.time()` answers to `%percent%` tokens such as `%hh%`, `%mm%`, `%ss%` and `%YYYY%`.
Without a name it uses the time zone of the system. An unknown name raises an error:

```python
maps.time('Europe/Berln')   # raises ValueError
```

## Step 2: provide your own values

```python
from mapres import datamap

players = ['Alex']


@datamap.braces.dynamic
class Live:
    online: int = 0
    names: str = ''

    @property
    def providers(self):
        return {
            'online': lambda: len(players),
            'names': lambda: ', '.join(players),
        }


resolver.layers.add_layer(Live)
resolver.res('{{online}} online: {{names}}')   # '1 online: Alex'
```

A **dynamic** datamap has `providers`: one function per field, called when a template is
resolved.

## Step 3: see it change

```python
players.append('Sam')
resolver.res('{{online}} online: {{names}}')   # '2 online: Alex, Sam'
```

## Complete program

```python
from mapres import MapResolver, datamap, maps


@datamap.braces.dynamic
class Live:
    online: int = 0
    names: str = ''

    def __post_init__(self):
        self.players = []

    @property
    def providers(self):
        return {
            'online': lambda: len(self.players),
            'names': lambda: ', '.join(self.players),
        }


live = Live()
resolver = MapResolver(syntaxes=['braces', 'percents'])
resolver.layers.add_layer([live, maps.time()])

for name in ('Alex', 'Sam'):
    live.players.append(name)
    print(resolver.res('[%hh%:%mm%:%ss%] {{online}} online: {{names}}'))
```

## How it works

```
res() ──► first token that needs the map ──► every provider runs once ──► snapshot
      └─► every other token of this map  ───────────────────────────────►  same snapshot
```

- **One `res()` call sees one moment.** `%hh%:%mm%:%ss%` can never mix 12:59 and 13:00, and
  a provider that is slow runs once, however many tokens use it.
- **All providers of a map run together,** even if the template needs only one of them. Put
  expensive values, such as a web request, into a map of their own.
- A map that no token asks for is not read at all.
- `__post_init__` is the place for your own attributes. They are not keys, because only
  annotated fields are.

## Next

[08 · Callable maps](08-callable-maps.md): your own functions in templates.
