# Config

Loads a YAML file into a [datamap](datamaps.md), checks it, and writes changes back without
disturbing the rest of the file.

`config.yaml`:

```yaml
server:
  name: SMP
  port: 25565
```

```python
from typing import Optional

from mapres import datamap, loadConfig


@datamap.braces.config
class Config:
    name: str = 'server.name'            # the place of the value in the file
    port: int = 'server.port'
    motd: Optional[str] = 'server.motd'


config = loadConfig(Config, runtime_path='config.yaml')
config.port    # 25565
```

## Files

| Setting on the class | Meaning |
| --- | --- |
| `__user_config_path__` | the user's file; default `config/config.yaml`, or `loadConfig(runtime_path=...)` |
| `__default_config_path__` | a default file in your package, relative to the parent of the folder that contains the class's module |
| `__replace_defaults__` | paths of sections that are not combined with the default file, such as `['commands']` |
| `__unknown_keys__` | what happens to keys that nothing uses, see [Mistakes in the file](#mistakes-in-the-file) |
| `__config_version__`, `__migrations__` | see [Versions](#versions) |

With the class in `mybot/configs/main.py`, `__default_config_path__ = 'configs/default.yaml'` is
`mybot/configs/default.yaml`.

- If the user's file does not exist, the default is copied, or an empty file is created.
- Values of the user's file win over the default. Keys that only the default has are available at
  once, and are written to the user's file by the next `save()`. The order and comments of the user's
  file stay as they are.
- A section that is left empty, for example because all its keys are commented out, uses the default,
  unless a field for it accepts null.
- A key that the user removes comes back, because the default still has it. Name the section in
  `__replace_defaults__` if users can remove its keys, such as a list of commands. The section in the
  user's file then counts as it is, and the default is only used if the section is missing.
- Files are read and written as UTF-8.

## Fields

| Annotation | Accepts in the file |
| --- | --- |
| `str` | text |
| `int`, `float` | numbers, and text that contains one |
| `bool` | `true`, `false`, and the text `yes`, `no`, `on`, `off`, `1`, `0` |
| `Literal['a', 'b']` | exactly these values |
| an `Enum` | the value or the name of a member, in upper or lower case |
| `Path` | text |
| `List[X]`, `Dict[K, V]` | lists and mappings with checked items |
| `Optional[X]` | an `X`, null, or a missing key |
| `Union[X, Y]` | the type that already fits, else the first that can be converted |
| a dataclass | a [section](#sections) with fields of its own |
| `Any` | everything |

### More about a field: `key()`

`key()` stands in for the path when a field needs more than its type:

```python
from mapres import key


@datamap.braces.config
class Settings:
    slots: int = key('server.slots', default=20, min=1, max=1000)
    token: str = key('bot.token', default='', env='BOT_TOKEN', secret=True)


settings = loadConfig(Settings, runtime_path='config.yaml')
settings.slots     # 20
```

| Option | Meaning |
| --- | --- |
| `default` | the value if the key is missing. It is not written to the file. Lists and mappings are copied. |
| `min`, `max` | limits for a number, or for the length of a text, list or mapping |
| `env` | an environment variable that wins over the file. Its value is never written to the file. |
| `secret` | keeps the value out of templates, error messages and `print(config)` |

### Sections

A section can have a class of its own, an ordinary dataclass. Its field names are the keys, and
its defaults are normal defaults. Use it for lists of similar entries:

`servers.yaml`:

```yaml
servers:
  - host: eu.example.com  # Frankfurt
    max-players: 100
  - host: us.example.com
```

```python
from dataclasses import dataclass
from typing import List


@dataclass
class Server:
    host: str
    port: int = 25565
    slots: int = key('max-players', default=20, min=1)


@datamap.braces.config
class Network:
    servers: List[Server] = 'servers'


network = loadConfig(Network, runtime_path='servers.yaml')
network.servers[0].slots    # 100
network.servers[1].port     # 25565

network.servers.append(Server('asia.example.com'))
network.servers[1].slots = 50
network.save()
```

- Works as `Server`, `Optional[Server]`, `List[Server]`, `Dict[str, Server]`, and inside each other.
- Paths of `key()` in a section start at the section.
- Entries can be changed, added, removed and sorted. Comments and keys without a field stay with
  their entry.
- Templates read them like any other value: `{{servers.0.host}}`.

### Fallback values

```python
@datamap.braces.config
class WithFallbacks:
    name: str = 'server.name'
    slots: int = 'server.slots'

    class fallbacks:
        slots = 20


loadConfig(WithFallbacks, runtime_path='config.yaml').slots   # 20
```

A fallback is used when the key is missing from the file. The class can also stand next to
the schema in the same module. Unlike a default of `key()`, `save()` writes it to the file.

## Mistakes in the file

`loadConfig()` checks everything before it reports, so users can fix all mistakes at once:

```text
config.yaml has 3 problems:
  line 2  server.port: expected int, got 'many' (str)
  line 3  server.slots: expected at least 1, got 0 (int)
          bot.token: missing required value
```

| Error | When | Has |
| --- | --- | --- |
| `ConfigSyntaxError` | the file is not valid YAML or not UTF-8 | `file`, `line`, `reason` |
| `ConfigValidationError` | values are missing or do not fit | `path`, `expected`, `actual`, `line` of the first problem, and `problems` with all of them |

Both are a `ConfigError`.

Keys that no field uses are often typos. `__unknown_keys__` on the class decides what happens:

| Value | Meaning |
| --- | --- |
| `'suggest'` | a `ConfigWarning` if the key looks like a misspelled field (default) |
| `'warn'` | a `ConfigWarning` for every unknown key |
| `'error'` | every unknown key is a problem |
| `'ignore'` | nothing |

`ConfigWarning` is an ordinary Python warning. Keys that the packaged default has are always known.

### Checking from the command line

```bash
mapres check config.yaml --schema mybot.config:Config
```

This checks a file without changing it, and lists every unknown key. Without a file name it uses the
path that the class declares. The exit code is 0 if the file is valid, 1 if it is not, and 2 if the
check could not run. `--strict` also fails on unknown keys. `python -m mapres check` does the same.
The command imports your module, so the module must not start your program when it is imported.

## Using values

```python
from mapres import MapResolver

resolver = MapResolver()
resolver.layers.add_layer(config)

resolver.res('{{port}} {{server.port}}')   # '25565 25565'
config.raw.get('server.name')              # 'SMP'
```

Templates reach a field by its name and by its path in the file. Only declared fields can be reached.
`config.raw` reads any key of the file without checks.

Declare the class with `@datamap.braces.config(recursive=True)` if the file contains templates.

## Editing

Set a field, or use paths. Nothing is written before `save()`.

| Method | Does |
| --- | --- |
| `updateKey(path, value)` | changes an existing key |
| `addKey(path, value, comment=None)` | adds a new key at the end of its section, and the section if it is missing |
| `insertKey(path, value, before=..., after=..., comment=None)` | adds a new key next to another one |
| `moveKey(path, new_path)` | renames or moves a key with its value and comments |
| `removeKey(path)` | removes a key and returns its value |
| `hasKey(path)` | whether the config has the key, also without a field |
| `addComment(path, text)` | adds a comment above a key |
| `insertComment(text, before=..., after=...)` | adds a comment next to a key |
| `removeComment(path, text=None)` | removes matching comments, or without `text` all comments of the key |
| `save(overwrite=False)` | checks and writes the file |
| `reload()` | reads the file again into the same object |
| `watch(on_change=None, on_error=None, interval=1.0)` | reloads by itself, see [below](#reloading-automatically) |

Methods that add something accept `blank_lines_before` and `blank_lines_after`.

```python
config.name = 'Survival'
config.addKey('server.motd', 'Hello', comment='Shown in the server list')
config.insertKey('server.region', 'EU', before='server.port')
config.save()

config.motd    # 'Hello'
```

- Comments, quotes, key order, indentation and line endings are preserved, and values you did not
  change stay exactly as written.
- Anchors, aliases and `<<` are preserved until you edit a shared block, remove a key, or insert or
  remove a comment. The shared blocks are then written out in full, so an edit only changes the
  place it names. This also happens when keys of a packaged default file are added to the config.
- A field with a fallback goes back to it when its key is removed, and the key stays out of the file
  until you set the field to something else.
- Saving replaces the file in one step, so a crash cannot leave half a file. Without changes, nothing
  is written.
- If the file was changed by somebody else since it was read, `save()` raises `ConfigChangedError`
  and writes nothing. Call `reload()` and make your change again, or `save(overwrite=True)` to replace
  the file. This also applies to two config objects that use the same file.
- `reload()` discards unsaved changes. If the file is invalid it raises an error and the current
  values stay.

## Reloading automatically

```python
watcher = config.watch(on_change=lambda config: print('new name:', config.name))
watcher.stop()
```

The file is checked every `interval` seconds in a background thread. When somebody else changes it,
the config is reloaded and `on_change(config)` is called.

- If the new file is invalid, the current values stay and `on_error(error)` is called. Without
  `on_error`, the problem is logged as a warning of the logger `mapres`.
- Both functions run in the background thread. In an `asyncio` program, pass work on with
  `loop.call_soon_threadsafe()`.
- Your own `save()` does not count as a change.
- A reload discards changes that were not saved.
- `watch()` also works in a `with` block, which stops it at the end.

## Versions

When a new version of your program renames or moves keys, the files of your users can upgrade
themselves:

`old.yaml`:

```yaml
# Shown in the server list
motd: Hello
slots: 20
```

```python
def split_slots(file):
    file.addKey('server.slots.total', file.removeKey('slots'))


@datamap.braces.config
class Versioned:
    __config_version__ = 3
    __migrations__ = {
        2: {'motd': 'server.motd'},    # to version 2: old path, new path
        3: split_slots,                # to version 3: a function
    }

    motd: str = 'server.motd'
    slots: int = 'server.slots.total'


upgraded = loadConfig(Versioned, runtime_path='old.yaml')
upgraded.motd                         # 'Hello'
upgraded.raw.get('config-version')    # 3
```

- The version is kept in the file as `config-version`; `__version_key__` changes the name. A file
  without it has version 1.
- `loadConfig()` runs every step the file still needs, then checks and writes it. The old file is
  kept next to it as `old.yaml.v1.bak`. If the result is not valid, nothing is written.
- Renamed keys keep their comments. A key that the user does not have is skipped.
- A function gets the file with the editing methods above, and `get(path, default=None)`.
- A file with a newer version than the program knows raises `ConfigValidationError`.

## Type checkers

MapRes is typed. `loadConfig(Config)` returns a `Config`, so editors know its fields. Two things help
mypy and Pyright:

```python
from mapres import DataMap


@datamap.braces.config
class Typed(DataMap):                         # knows save(), reload(), raw, ...
    port: int = key('server.port')            # the plain path would be a str, not an int
```
