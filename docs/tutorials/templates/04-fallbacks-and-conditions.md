# 04 · Fallbacks and conditions

This builds on [03](03-calling-functions.md): you can call functions with keys, literals and other calls.

## What you will build

A status line that copes with missing data and says what the numbers mean, without a single
`if` in your code.

```text
Survival is up, healthy (Hosted by Alex)
Creative is up, lagging (Hosted by the team)
Lobby is down
```

## Step 1: fall back

```python
from mapres import MapResolver, maps

resolver = MapResolver()
resolver.layers.add_layer([{'name': 'Alex', 'nickname': None, 'online': True, 'tps': 12.5}, maps.logic])

resolver.res("{{default(owner, 'the team')}}")     # 'the team'
resolver.res('{{default(nickname, name)}}')        # 'Alex'
```

`default()` returns its first argument that exists and is not null. Give it as many as you
like.

## Step 2: decide

```python
resolver.res("{{if(online, 'up', 'down')}}")       # 'up'
resolver.res("{{if(lt(tps, 15), 'lagging')}}")     # 'lagging'
```

`if(condition, then, otherwise)` picks one of two values. Without the third argument it
prints nothing when the condition is false. Conditions are functions as well: `eq`, `ne`,
`lt`, `le`, `gt`, `ge`, `and`, `or`, `not` and `exists`.

## Step 3: combine them

```python
resolver.res("{{if(and(online, ge(tps, 15)), 'healthy', 'check me')}}")   # 'check me'
resolver.res("{{if(exists(owner), 'owned', 'free')}}")                    # 'free'
resolver.res("{{if(eq(name, 'Alex'), 'admin', 'player')}}")               # 'admin'
```

## Complete program

```python
from mapres import MapResolver, maps

SERVERS = [
    {'name': 'Survival', 'online': True, 'tps': '19.8', 'owner': 'Alex'},
    {'name': 'Creative', 'online': 'true', 'tps': '11.2'},
    {'name': 'Lobby', 'online': 'false'},
]
LINE = (
    "{{name}} is {{if(online, 'up', 'down')}}"
    "{{if(online, if(lt(tps, 15), ', lagging', ', healthy'))}}"
    "{{if(online, ' (Hosted by {{default(owner, 'the team')}})')}}"
)

resolver = MapResolver()
resolver.layers.add_layer(maps.logic)

for server in SERVERS:
    print(resolver.res(LINE, **server))
```

## How it works

```
if(online, if(lt(tps, 15), ...))
   │          └─ only evaluated when online is true
   └─ 'false' ──► prints nothing, and the missing tps of Lobby never matters
```

- **Only the chosen branch is evaluated.** `Lobby` has no `tps`, but nothing asks for it.
  `and` and `or` also stop as soon as the answer is known.
- **Text counts as you would expect.** Files often deliver `'false'` as text. The words
  `false`, `no`, `off`, `0` and empty text are false, all other text is true.
- **Numbers compare as numbers,** also when they are text: `eq('19.50', 19.5)` is true.
  Ordering something that is not a number raises an error.
- **A missing condition is still an error.** `if(onlin, ...)` with a typo does not quietly
  choose the second branch. Write `if(default(online, False), ...)` if the key is optional.

## Next

[05 · Delimiters and missing keys](05-delimiters-and-missing-keys.md): text that looks like a token.
