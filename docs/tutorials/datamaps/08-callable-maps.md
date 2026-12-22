# 08 · Callable maps

This builds on [07](07-dynamic-maps.md) and on calling functions from [03](../templates/03-calling-functions.md).

## What you will build

A `format` map with functions that fit your project: a duration, a plural, and a list that
handles being empty.

```text
up 3h 12m, 1 player: Alex
up 45m, 0 players: nobody
```

## Step 1: write a function

```python
from mapres import MapResolver, datamap


@datamap.braces.callable(namespace='format')
class Format:
    def duration(self, seconds):
        minutes = int(seconds) // 60
        hours, minutes = divmod(minutes, 60)
        return f'{hours}h {minutes}m' if hours else f'{minutes}m'


resolver = MapResolver()
resolver.layers.add_layer([Format(), {'uptime': 11520}])

resolver.res('{{duration(uptime)}}')          # '3h 12m'
resolver.res('{{format.duration(90)}}')       # '1m'
```

Every public method of a **callable** datamap is a function. `namespace` is its full name.

## Step 2: decide what to evaluate

Normally all arguments are evaluated before your method runs. With `@lazy` you get functions
instead, and call the ones you need:

```python
from mapres import MissingKeyError, lazy


@datamap.braces.callable
class Safe:
    @lazy
    def attempt(self, value, fallback):
        try:
            return value()
        except MissingKeyError:
            return fallback()


resolver.layers.add_layer(Safe)
resolver.res("{{attempt(nothing, 'fallback')}}")   # 'fallback'
```

This is how the built-in `default()` and `if()` work.

## Step 3: extend a built-in map

```python
from mapres import maps


@datamap.braces.callable(namespace='strings')
class MoreStrings(maps.StringMap):
    def shout(self, value):
        return self.upper(value) + '!'


resolver.layers.add_layer(MoreStrings)
resolver.res("{{shout('hi')}} {{upper('hi')}}")   # 'HI! HI'
```

## Complete program

```python
from mapres import MapResolver, datamap


@datamap.braces.callable(namespace='format')
class Format:
    def duration(self, seconds):
        minutes = int(seconds) // 60
        hours, minutes = divmod(minutes, 60)
        return f'{hours}h {minutes}m' if hours else f'{minutes}m'

    def plural(self, count, word):
        return f'{count} {word}' if count == 1 else f'{count} {word}s'

    def join(self, items, empty=''):
        return ', '.join(items) or empty


resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(Format)

LINE = "up {{duration(uptime)}}, {{plural(count, 'player')}}: {{join(players, empty='nobody')}}"
print(resolver.res(LINE, uptime=11520, count=1, players=['Alex']))
print(resolver.res(LINE, uptime=2700, count=0, players=[]))
```

## How it works

```
{{plural(count, 'player')}}
    │       │        └─ literal ──► 'player'
    │       └─ key ──► 1 (an int: arguments keep their type)
    └─ method of the first loaded callable map that has it
```

- **Arguments keep their type.** A list from your data arrives as a list, so `join()` works.
- **Only methods you wrote for templates are reachable:** public ones on the callable map and
  on callable maps it inherits from. Methods of other base classes, and names that start
  with `_`, are not.
- **Python keywords get an underscore.** A method called `if_` is used as `if(...)`.
- An exception in your method becomes an `EvaluationError` that names the function.
- Results are inserted as text and not searched for tokens, like every other value.

## Next

[09 · Recursive maps](09-recursive-maps.md): values that are templates themselves.
