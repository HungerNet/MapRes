# 02 · Maps and layers

This builds on [01](01-first-template.md): you can resolve a template with a `MapResolver`.

## What you will build

A message catalog with defaults, where one server overrides the messages it wants to
change, printed once for Minecraft and once for a console without colors.

```text
Survival  §6Welcome!§r
Lobby     §bWelcome to the hub!§r
Lobby     Welcome to the hub! (plain)
```

## Step 1: stack maps

```python
from mapres import MapResolver

resolver = MapResolver()
resolver.layers.add_layer({'motd': 'My server', 'region': 'EU'}, priority=10)   # defaults
resolver.layers.add_layer({'motd': 'Lobby'}, priority=0)

resolver.res('{{motd}} ({{region}})')   # 'Lobby (EU)'
```

Maps are searched in order of `priority`, **lowest first**. The first map that has a value
wins, so defaults get a high number.

## Step 2: change one call

```python
resolver.res('{{motd}}', override_maps={'motd': 'Closed'})   # 'Closed'
resolver.res('{{news}}', extra_maps={'news': 'None today'})  # 'None today'
resolver.res('{{motd}}')                                     # 'Lobby'
```

`override_maps` go before every layer and `extra_maps` after, for this call only.

## Step 3: add colors

```python
from mapres import maps

resolver.layers.add_layer(maps.mc_colors)
resolver.res('<gold>{{motd}}<reset>')   # '§6Lobby§r'
```

MapRes ships ready-made maps in `maps`. The color maps answer to `<angle>` tokens:

| Map | `<red>` becomes |
| --- | --- |
| `maps.mc_colors` | Minecraft's `§c` |
| `maps.ascii_colors` | the terminal escape code |
| `maps.strip_colors` | nothing |

## Complete program

```python
from mapres import MapResolver, maps

DEFAULTS = {'welcome': '<gold>Welcome!<reset>'}
SERVERS = {
    'Survival': {},
    'Lobby': {'welcome': '<aqua>Welcome to the hub!<reset>'},
}


def message(server, key, colors):
    resolver = MapResolver()
    resolver.layers.add_layer(SERVERS[server], priority=0)
    resolver.layers.add_layer(DEFAULTS, priority=10)
    text = resolver.res(f'{{{{{key}}}}}')              # the message itself
    return resolver.res(text, extra_maps=colors)       # then its colors


for name in SERVERS:
    print(f'{name:9} {message(name, "welcome", maps.mc_colors)}')
print(f'{"Lobby":9} {message("Lobby", "welcome", maps.strip_colors)} (plain)')
```

## How it works

```
keyword arguments ─► override_maps ─► layers by priority (0, 10, ...) ─► extra_maps
   searched first                                                        searched last
```

- **The message is resolved twice** on purpose. A value is inserted exactly as it is, so
  the `<gold>` inside `welcome` is still text after the first pass. MapRes never resolves
  tokens in inserted values by itself, because they may come from players.
  [09](../datamaps/09-recursive-maps.md) shows how to declare a map whose values are templates.
- **A null value does not hide a real one.** If a map has `None` for a key, the search goes
  on, and nothing is printed only if no other map has a value.
- `add_layer()` takes one map or a list of maps. Maps in one list keep their order.

## Next

[03 · Calling functions](03-calling-functions.md): format values inside the template.
