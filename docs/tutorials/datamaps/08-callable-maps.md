# 08 · Callable maps

This builds on [07](07-dynamic-maps.md) and on calling functions from [03](../templates/03-calling-functions.md).

## What you will build

A `format` map with functions that fit your project: a progress bar, a signed number, and a
list of names that stays short.

```text
███████░░░ +3 today: Alex, Sam and 5 more
░░░░░░░░░░ -2 today: nobody
```

## Step 1: write a function

```python
from mapres import MapResolver, datamap


@datamap.braces.callable(namespace='format')
class Format:
    def bar(self, part, total, size=10):
        filled = size * part // total
        return '█' * filled + '░' * (size - filled)


resolver = MapResolver()
resolver.layers.add_layer([Format(), {'online': 14, 'slots': 20}])

resolver.res('{{bar(online, slots)}}')              # '███████░░░'
resolver.res('{{format.bar(1, 2, size=4)}}')        # '██░░'
```

Every public method of a **callable** datamap is a function. `namespace` is its full name. Look at
the [built-in functions](../../functions.md) first: text, math, dates and conditions are covered.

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

This is how the built-in `default()` and `if()` work. With `@lazy(handles_missing=True)`,
`resolver.check()` knows that a missing key is fine there.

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
    def bar(self, part, total, size=10):
        filled = size * part // total
        return '█' * filled + '░' * (size - filled)

    def signed(self, number):
        return f'{number:+}'

    def names(self, items, limit=2, empty='nobody'):
        text = ', '.join(items[:limit]) or empty
        return f'{text} and {len(items) - limit} more' if len(items) > limit else text


resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(Format)

LINE = '{{bar(online, 10)}} {{signed(change)}} today: {{names(players, limit=2)}}'
players = ['Alex', 'Sam', 'Kim', 'Lee', 'Max', 'Noa', 'Pia']
print(resolver.res(LINE, online=len(players), change=3, players=players))
print(resolver.res(LINE, online=0, change=-2, players=[]))
```

## How it works

```
{{names(players, limit=2)}}
    │      │           └─ literal ──► 2
    │      └─ key ──► ['Alex', 'Sam', ...] (a list: arguments keep their type)
    └─ method of the first loaded callable map that has it
```

- **Arguments keep their type.** A list from your data arrives as a list, so `names()` can count it.
- **Only methods you wrote for templates are reachable:** public ones on the callable map and
  on callable maps it inherits from. Methods of other base classes, and names that start
  with `_`, are not.
- **Python keywords get an underscore.** A method called `if_` is used as `if(...)`.
- An exception in your method becomes an `EvaluationError` that names the function.
- Results are inserted as text and not searched for tokens, like every other value.

## Next

[09 · Recursive maps](09-recursive-maps.md): values that are templates themselves.
