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
| `Any` | everything |

A value that is missing or does not fit raises `ConfigValidationError` with `path`, `expected` and
`actual`.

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
the schema in the same module.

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
| `addKey(path, value, comment=None)` | adds a new key at the end of its section |
| `insertKey(path, value, before=..., after=..., comment=None)` | adds a new key next to another one |
| `removeKey(path)` | removes a key and returns its value |
| `addComment(path, text)` | adds a comment above a key |
| `insertComment(text, before=..., after=...)` | adds a comment next to a key |
| `removeComment(path, text=None)` | removes matching comments, or without `text` all comments of the key |
| `save(overwrite=False)` | checks and writes the file |
| `reload()` | reads the file again into the same object |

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
