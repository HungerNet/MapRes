# Datamaps

A datamap is a map written as a class. It is a dataclass, so annotated fields are its keys.

```python
from mapres import MapResolver, datamap


@datamap.braces
class Server:
    name: str = 'Survival'

    class links:
        discord = 'discord.example.com'


resolver = MapResolver()
resolver.layers.add_layer(Server(name='SMP'))
resolver.res('{{name}}: {{links.discord}}')   # 'SMP: discord.example.com'
```

## The decorator

| Written as | Answers to |
| --- | --- |
| `@datamap` | every delimiter |
| `@datamap.braces`, `.dollars`, `.paren_dollars`, `.angles`, `.pipes`, `.percents`, `.at_tags`, `.colons` | that delimiter |

`@datamap.braces` is short for `@datamap(syntax=syntax.braces)`. Add the kind of map with
`.dynamic`, `.callable` or `.config`, such as `@datamap.braces.dynamic`.

| Option | Default | Meaning |
| --- | --- | --- |
| `recursive` | `False` | values are templates, see [below](#recursive-maps) |
| `max_depth` | `10` | how deep they are resolved |
| `missing_key` | not declared | see [Missing keys](templates.md#missing-keys) |
| `namespace` | none | full name of a callable map's functions |

A plain dictionary answers to every delimiter and is never recursive.

- Datamaps can inherit from each other and from ordinary classes.
- `as_map()` returns the keys and values as a dictionary.
- Names that start with `_` are not keys.
- For type checkers, write `class Server(DataMap)`. mypy and Pyright then know the arguments of
  `Server(name=...)`.

## Dynamic maps

`providers` returns a function for each field that is calculated:

```python
@datamap.braces.dynamic
class Live:
    online: int = 0
    motd: str = 'Hello'

    @property
    def providers(self):
        return {'online': lambda: 3}


resolver.res('{{online}} {{motd}}', extra_maps=Live)   # '3 Hello'
```

All providers of the map run once per `res()`, when the first token needs the map. Every token in
the template sees the same values. A field without a provider keeps its normal value.

## Callable maps

Public methods are functions for templates:

```python
from mapres import lazy


@datamap.braces.callable(namespace='text')
class Text:
    def repeat(self, value, times=2):
        return value * times

    @lazy
    def unless(self, condition, value):
        return '' if condition() else value()


resolver.layers.add_layer(Text)
resolver.res("{{repeat('ab')}} {{text.repeat('-', times=3)}}")   # 'abab ---'
resolver.res("{{unless(closed, 'open')}}", closed=False)         # 'open'
```

- Arguments keep their type. The result is converted to text at the end; `None` prints nothing.
- `@lazy` passes every argument as a function without parameters. Calling it returns the value, or
  raises `MissingKeyError`. If the method handles that error, write `@lazy(handles_missing=True)`, so
  that [`check()`](templates.md#checking-templates) accepts missing keys there.
- Methods inherited from another callable datamap are functions too. Methods of any other base class,
  and names that start with `_`, cannot be called.
- A trailing underscore makes Python keywords usable: `def if_` is called as `if(...)`.
- Maps declared `paren_dollars` answer in `{{...}}` as well.

## Recursive maps

Values of a map declared with `recursive=True` are templates:

```python
@datamap.braces(recursive=True)
class Messages:
    prefix: str = '[SMP]'
    welcome: str = '{{prefix}} Hello {{player}}'


resolver.res('{{welcome}}', extra_maps=Messages, player='{{prefix}}')   # '[SMP] Hello {{prefix}}'
```

Text from keyword arguments, other maps and functions is inserted as it is, so tokens typed by a
user are never resolved. Values that need each other raise an error that names the keys. Tokens
deeper than `max_depth` stay as text.
