# 11 · Validating values

This builds on [10](10-first-config.md): you can load a config.

## What you will build

A config checker that accepts sensible spellings and explains every mistake in words a
server owner understands.

```text
ok: Mode.CREATIVE, world in worlds/main, ops: Alex, Sam
bad config: Invalid configuration at 'server.mode': expected one of 'survival', 'creative', got 'hardcore' (str) (broken.yaml, line 2)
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

## Complete program

`config.yaml`:

```yaml
server:
  mode: Creative
  world: worlds/main
  ops: [Alex, Sam]
```

`broken.yaml`:

```yaml
server:
  mode: hardcore
  world: worlds/main
  ops: []
```

`check.py`:

```python
from enum import Enum
from pathlib import Path
from typing import List

from mapres import ConfigValidationError, datamap, loadConfig


class Mode(Enum):
    SURVIVAL = 'survival'
    CREATIVE = 'creative'


@datamap.braces.config
class Config:
    mode: Mode = 'server.mode'
    world: Path = 'server.world'
    ops: List[str] = 'server.ops'


for path in ('config.yaml', 'broken.yaml'):
    try:
        config = loadConfig(Config, runtime_path=path)
        print(f'ok: {config.mode}, world in {config.world.as_posix()}, ops: {", ".join(config.ops)}')
    except ConfigValidationError as e:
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

- **Quotes decide in a `Union`.** With `Union[int, str]`, `'0123'` stays text and `123` is a number.
- Everything that is wrong is reported at once. `ConfigValidationError.problems` has one error for
  each problem, with `path`, `expected`, `actual` and `line` for your own messages.
- Limits such as a lowest and highest number, default values and lists of sections are described in
  [Config](../../config.md#more-about-a-field-key).
- In templates an `Enum` prints its value: `{{server.mode}}` is `creative`.
- The same check runs when your program changes a value, which comes next.

## Next

[12 · Editing and saving](12-editing-and-saving.md): change the file without ruining it.
