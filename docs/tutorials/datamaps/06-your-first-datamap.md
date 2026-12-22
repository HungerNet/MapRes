# 06 · Your first datamap

This builds on [02](../templates/02-maps-and-layers.md): you can load maps into layers.

## What you will build

A theme for your messages, written as a class, and a second theme that changes only what
is different.

```text
» Survival | support: discord.example.com
★ Survival | support: discord.example.com
```

## Step 1: write a map as a class

```python
from mapres import MapResolver, datamap


@datamap.angles
class Theme:
    prefix: str = '»'
    separator: str = '|'


resolver = MapResolver()
resolver.layers.add_layer(Theme)
resolver.res('<prefix> Hello')   # '» Hello'
```

A **datamap** is a dataclass whose fields are the keys. `datamap.angles` binds it to
`<key>` tokens: the same name in `{{braces}}` does not reach it. `datamap.braces`,
`datamap.percents` and the others work alike, and plain `@datamap` answers to all of them.

## Step 2: group keys

```python
@datamap.braces
class Links:
    website: str = 'example.com'

    class support:
        discord = 'discord.example.com'
        email = 'help@example.com'


resolver.layers.add_layer(Links)
resolver.res('{{website}} or {{support.email}}')   # 'example.com or help@example.com'
```

A nested class is a group of keys.

## Step 3: create variants

```python
Theme(prefix='>').prefix      # '>'


@datamap.angles
class EventTheme(Theme):
    prefix: str = '★'


EventTheme().separator        # '|'
```

Pass values for a one-off variant, or inherit to build a reusable one.

## Complete program

```python
from mapres import MapResolver, datamap


@datamap.angles
class Theme:
    prefix: str = '»'
    separator: str = '|'


@datamap.angles
class EventTheme(Theme):
    prefix: str = '★'


@datamap.braces
class Links:
    class support:
        discord = 'discord.example.com'


resolver = MapResolver(syntaxes=['braces', 'angles'])
resolver.layers.add_layer(Links)

FOOTER = '<prefix> {{server}} <separator> support: {{support.discord}}'
for theme in (Theme(), EventTheme()):
    print(resolver.res(FOOTER, extra_maps=theme, server='Survival'))
```

## How it works

```
@datamap.angles class Theme  ──►  dataclass Theme(DataMap)  ──►  Theme().as_map()
                                  bound to <key> tokens          {'prefix': '»', 'separator': '|'}
```

- **Fields need a type annotation,** like in every dataclass. An attribute without one is an
  ordinary class attribute and not a key, except inside a nested class.
- `add_layer()` accepts the class or an instance. A class is created without arguments.
- **Instances are live.** Change `theme.prefix` and the next `res()` uses the new value.
- The delimiter keeps maps apart: `<red>` can be a color while `{{red}}` is a team.

## Next

[07 · Dynamic maps](07-dynamic-maps.md): values that are calculated when they are needed.
