# 11 · Validating values

This builds on [10](10-first-config.md): you can load a config.

## What you will build

A config checker that accepts sensible spellings and explains every mistake in words a
server owner understands.

```text
ok: Mode.CREATIVE, 20 slots, ops: Alex, Sam, worlds: main, nether
bad config: broken.yaml has 3 problems:
  line 2  server.mode: expected one of 'survival', 'creative', got 'hardcore' (str)
  line 4  server.slots: expected 1 to 100, got 500 (int)
  line 7  worlds[1].name: missing required value
```

## Step 1: pick types

```python
from mapres import ConfigValidationError
from mapres.configloader import convert_value

convert_value('25565', int, 'server.port')       # 25565
convert_value('yes', bool, 'server.pvp')         # True
convert_value('many', int, 'server.slots')       # raises ConfigValidationError
```

`loadConfig()` runs this check for every field. Users write `'25565'` or `yes`, and your code
still gets an `int` or a `bool`.

## Step 2: limit the choices

```python
from enum import Enum
from typing import Literal


class Mode(Enum):
    SURVIVAL = 'survival'
    CREATIVE = 'creative'


convert_value('creative', Mode, 'server.mode') is Mode.CREATIVE    # True
convert_value('info', Literal['info', 'debug'], 'log.level')       # 'info'
convert_value('loud', Literal['info', 'debug'], 'log.level')       # raises ConfigValidationError
```

An `Enum` accepts the value or the name of a member, in upper or lower case. `Literal` is the
short form for a few fixed values.

## Step 3: nest types

```python
from pathlib import Path
from typing import Dict, List, Optional

convert_value(['a', 'b'], List[str], 'server.ops')              # ['a', 'b']
convert_value({'spawn': '16'}, Dict[str, int], 'server.radius') # {'spawn': 16}
convert_value('worlds/main', Path, 'server.world').name         # 'main'
```

## Step 4: set limits and describe sections

`servers.yaml`:

```yaml
servers:
  - host: eu.example.com
    slots: 50
  - host: us.example.com
```

```python
from dataclasses import dataclass

from mapres import datamap, key, loadConfig


@dataclass
class Server:
    host: str
    slots: int = key('slots', default=20, min=1, max=100)


@datamap.braces.config
class Network:
    servers: List[Server] = 'servers'


network = loadConfig(Network, runtime_path='servers.yaml')
network.servers[0].slots    # 50
network.servers[1].slots    # 20
```

`min` and `max` limit numbers, and the length of texts and lists. An ordinary dataclass describes a
section: its field names are the keys, and its defaults are real defaults.

## Complete program

`config.yaml`:

```yaml
server:
  mode: Creative
  ops: [Alex, Sam]
worlds:
  - name: main
  - name: nether
    path: worlds/nether
```

`broken.yaml`:

```yaml
server:
  mode: hardcore
  ops: []
  slots: 500
worlds:
  - name: main
  - path: worlds/nether
```

`check.py`:

```python
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import List, Optional

from mapres import ConfigError, datamap, key, loadConfig


class Mode(Enum):
    SURVIVAL = 'survival'
    CREATIVE = 'creative'


@dataclass
class World:
    name: str
    path: Optional[Path] = None


@datamap.braces.config
class Config:
    mode: Mode = 'server.mode'
    ops: List[str] = 'server.ops'
    slots: int = key('server.slots', default=20, min=1, max=100)
    worlds: List[World] = 'worlds'


for path in ('config.yaml', 'broken.yaml'):
    try:
        config = loadConfig(Config, runtime_path=path)
        worlds = ', '.join(world.name for world in config.worlds)
        print(f'ok: {config.mode}, {config.slots} slots, ops: {", ".join(config.ops)}, worlds: {worlds}')
    except ConfigError as e:
        print(f'bad config: {e}')
```

## How it works

| Annotation | Accepts in the file |
| --- | --- |
| `str` | text only: `port: 1` is not a `str` |
| `int`, `float` | numbers, and text that contains one |
| `bool` | `true`/`false`, and the text `yes`, `no`, `on`, `off`, `1`, `0` |
| `Literal[...]` | exactly the listed values |
| an `Enum` | the value or the name of a member |
| `Path` | text |
| `List[X]`, `Dict[K, V]` | lists and mappings, every item is checked |
| `Optional[X]` | an `X`, null, or nothing at all |
| `Union[X, Y]` | the type that already fits, else the first one that can be converted |
| a dataclass | a section with keys of its own |

- **Quotes decide in a `Union`.** With `Union[int, str]`, `'0123'` stays text and `123` is a number.
- Everything that is wrong is reported at once. `ConfigValidationError.problems` has one error for
  each problem, with `path`, `expected`, `actual` and `line` for your own messages.
- `ConfigError` also covers `ConfigSyntaxError`, for a file that is not valid YAML.
- **Typos are noticed.** A key such as `slotz` that looks like a misspelled field causes a warning.
- **Owners can check a file themselves:** `mapres check config.yaml --schema mybot.config:Config`
  prints the same report without starting your program.
  See [Config](../../config.md#checking-from-the-command-line).
- In templates an `Enum` prints its value: `{{server.mode}}` is `creative`.
- The same check runs when your program changes a value, which comes next.

## Next

[12 · Editing and saving](12-editing-and-saving.md): change the file without ruining it.
