# 01 · First template

This is the starting point: you need Python 3.9+.

## What you will build

A script that greets players with a message that is filled in from your server's data.

```text
Welcome Alex to Survival!
2 of 50 players online, first in was Sam
```

## Step 1: install and resolve

```bash
pip install --pre mapres
```

These tutorials are for version 3, which is in beta. `--pre` allows pip to install it.

```python
from mapres import res

res('Welcome {{name}}!', name='Alex')   # 'Welcome Alex!'
```

`res()` takes a **template** and returns text. `{{name}}` is a **token**: MapRes looks up
the key `name` and puts its value there. Keyword arguments are the quickest way to pass
values.

## Step 2: reach into nested data

```python
server = {'name': 'Survival', 'slots': {'max-players': 50}, 'players': ['Sam', 'Alex']}

res('{{server.name}}', server=server)                # 'Survival'
res('{{server.slots.max-players}}', server=server)   # '50'
res('{{server.players.0}}', server=server)           # 'Sam'
```

Dots walk through dictionaries, and numbers pick list items, counting from 0.

## Step 3: keep your data in a resolver

Passing everything to every call gets old. A `MapResolver` remembers its data:

```python
from mapres import MapResolver

resolver = MapResolver()
resolver.layers.add_layer({'server': server})

resolver.res('{{name}} joined {{server.name}}', name='Alex')   # 'Alex joined Survival'
```

Any dictionary works as a **map**. Keyword arguments still work, and win over maps.

## Complete program

```python
from mapres import MapResolver

SERVER = {
    'name': 'Survival',
    'online': 2,
    'slots': {'max-players': 50},
    'players': ['Sam', 'Alex'],
}

resolver = MapResolver()
resolver.layers.add_layer({'server': SERVER})

print(resolver.res('Welcome {{player}} to {{server.name}}!', player='Alex'))
print(resolver.res(
    '{{server.online}} of {{server.slots.max-players}} players online, '
    'first in was {{server.players.0}}'
))
```

## How it works

```
'Welcome {{player}}!' ──► tokenizer ──► parser ──► evaluator ──► 'Welcome Alex!'
                          finds tokens   a tree     looks up keys: keyword arguments,
                                                    then every map in order
```

- **A template is data, not code.** Tokens look up keys and call functions you allow.
  They cannot run Python or read attributes of your objects.
- **A missing key is an error**, not an empty string: `res('{{nmae}}')` raises
  `MissingKeyError`, so typos show up at once. [05](05-delimiters-and-missing-keys.md)
  shows the other options.
- **A null value prints nothing.** `None` means "known, but empty".
- The module-level `res()` uses one shared resolver. Fill it with `setGlobalMaps()`, or
  create your own `MapResolver` to keep data separate.

## Next

[02 · Maps and layers](02-maps-and-layers.md): defaults, overrides and colors.
