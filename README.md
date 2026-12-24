# MapRes

A powerful string-mapping utility for many use cases.

MapRes fills templates with your data: dictionaries, classes, live values and YAML config
files. Templates can call functions, fall back and decide, but never run Python, so people
can edit them safely.

```python
from mapres import MapResolver, maps

resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer([
    {'server': {'name': 'smp', 'tps': '19.56'}, 'players': ['Alex', 'Sam']},
    maps.strings, maps.math, maps.logic,
])

resolver.res('{{upper(server.name)}} runs at {{round(server.tps, 1)}} TPS')    # 'SMP runs at 19.6 TPS'
resolver.res("{{if(ge(server.tps, 18), 'healthy', 'lagging')}}")               # 'healthy'
resolver.res("First in: {{default(players.0, 'nobody')}}")                     # 'First in: Alex'
```

## Installation

```bash
pip install --pre mapres
```

Python 3.9+. Version 3 is in beta: without `--pre`, pip installs the older 2.4, which this
documentation does not describe.

## Features

| Area | What you can do |
| --- | --- |
| **Templates** | Nested keys, list items, eight delimiters (`{{x}}`, `${x}`, `$(x)`, `<x>`, `%x%`, ...), escaping, caching |
| **Functions** | Fallbacks, conditions, comparisons, text, math, dates and durations, nested in each other |
| **Checking** | Find unknown keys and functions in a template before it is used |
| **Layers** | Stack maps by priority, override or add maps for a single call |
| **Datamaps** | Maps as classes: with nested keys, live values, your own functions, or values that are templates |
| **Ready-made maps** | `logic`, `strings`, `math`, `time`, `dates`, and colors for terminals and Minecraft |
| **Config** | YAML files checked against type annotations, with packaged defaults, lists of sections, secrets, automatic reloading, upgrades of old files, and edits that keep comments and formatting |
| **Safety** | Inserted values are never resolved again, so tokens typed by users stay text |

## Quick tour

### Your own maps

```python
from mapres import datamap


@datamap.braces.callable(namespace='format')
class Format:
    def bar(self, part, total, size=10):
        filled = size * part // total
        return '█' * filled + '░' * (size - filled)


resolver.layers.add_layer(Format)
resolver.res('{{bar(online, 20)}} {{online}}', online=14)   # '███████░░░ 14'
```

### Time and colors

```python
from mapres import rprint, setGlobalMaps

setGlobalMaps(maps.time('Europe/Berlin'), maps.ascii_colors, syntaxes=['percents', 'angles'])
rprint('%hh%:%mm% <green>Server started<reset>')
```

### Config files

`config.yaml`:

```yaml
server:
  name: Survival  # shown in the lobby
  mode: creative
```

```python
from typing import Literal

from mapres import key, loadConfig


@datamap.braces.config
class Config:
    name: str = 'server.name'
    mode: Literal['survival', 'creative'] = 'server.mode'
    slots: int = key('server.slots', default=20, min=1)


config = loadConfig(Config, runtime_path='config.yaml')
config.mode                        # 'creative'

config.name = 'Hub'
config.addKey('server.region', 'EU', comment='EU or US')
config.save()                      # the user's comments and formatting stay
```

A broken file is explained in one go, also on the command line with `mapres check`:

```text
config.yaml has 2 problems:
  line 3  server.mode: expected one of 'survival', 'creative', got 'hardcore' (str)
  line 4  server.slots: expected at least 1, got 0 (int)
```

### Checking templates

```python
resolver.check('Hi {{server.nmae}}')[0].message   # "unknown key 'server.nmae', did you mean 'server.name'?"
```

### Missing keys

A missing key raises an error by default. A datamap can choose otherwise:

```python
@datamap.braces(missing_key='silent')     # or 'placeholder', 'error'
class Messages:
    hello: str = 'Hello'


resolver.res('{{nobody}}')                                    # raises MissingKeyError
resolver.res('{{hello}} {{nobody}}', extra_maps=Messages)     # 'Hello {{nobody}}'
```

## Documentation

- **[Tutorials](docs/tutorials/README.md)**: 13 tutorials in three tracks (templates, datamaps, config)
- **[Reference guides](docs/README.md)**: [Templates](docs/templates.md),
  [Functions](docs/functions.md), [Datamaps](docs/datamaps.md), [Config](docs/config.md)

## Development

```bash
pip install -e .[dev]
pytest
```

The tests also run the code in this README and in `docs/`, and compare the results with
what the pages say.

## License

GPL-3.0, see [LICENSE](LICENSE).
