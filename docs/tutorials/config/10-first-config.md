# 10 · First config

This builds on [06](../datamaps/06-your-first-datamap.md): you can write a datamap.

## What you will build

A bot that reads its settings from `config.yaml` and uses them in Python and in templates.

```text
connecting to play.example.com:25565
[Survival] Bot started
```

## Step 1: describe the file

`config.yaml`:

```yaml
# Connection
server:
  host: play.example.com
  port: 25565

messages:
  prefix: '[Survival]'
```

```python
from typing import Optional

from mapres import datamap, loadConfig


@datamap.braces.config
class Config:
    host: str = 'server.host'
    port: int = 'server.port'
    prefix: str = 'messages.prefix'
    channel: Optional[int] = 'messages.channel'
```

In a **config** datamap the text after `=` is not a default value. It is the place of the
value in the YAML file, written with dots.

## Step 2: load it

```python
config = loadConfig(Config, runtime_path='config.yaml')

config.host         # 'play.example.com'
config.port + 1     # 25566
config.channel      # None
```

`Optional` fields may be missing. Every other field is required, and a missing one raises
`ConfigValidationError` with its path. `key()` gives a field a default value instead:

```python
from mapres import key


@datamap.braces.config
class WithDefault:
    slots: int = key('server.slots', default=20)


loadConfig(WithDefault, runtime_path='config.yaml').slots   # 20
```

## Step 3: use it in templates

```python
from mapres import MapResolver

resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(config)

resolver.res('{{prefix}} on port {{server.port}}')   # '[Survival] on port 25565'
```

Both names work: the field name and the path in the file.

## Complete program

`config.yaml`:

```yaml
# Connection
server:
  host: play.example.com
  port: 25565

messages:
  prefix: '[Survival]'
```

`bot.py`:

```python
from mapres import MapResolver, datamap, loadConfig


@datamap.braces.config
class Config:
    host: str = 'server.host'
    port: int = 'server.port'
    prefix: str = 'messages.prefix'


config = loadConfig(Config, runtime_path='config.yaml')
resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(config)

print(f'connecting to {config.host}:{config.port}')
print(resolver.res('{{messages.prefix}} Bot started'))
```

## How it works

```
packaged default.yaml ──┐
                        ├─► merged ──► checked against the field types ──► config.host, config.port
config.yaml (runtime) ──┘   the runtime file wins
```

- **You can ship a default file** with your package. Set `__default_config_path__` on the
  class and MapRes copies it to the runtime path on the first start. After an update, keys
  that are new in the default are added while the user's own values, order and comments stay.
- **Defaults of `key()` stay in your code.** They are not written to the file, so you can change them
  with the next version.
- **Secrets do not have to be in the file.** `key('bot.token', env='BOT_TOKEN', secret=True)` reads an
  environment variable first, and keeps the value out of templates and error messages.
- `config.raw` reads the file's values without conversion, also for keys without a field:
  `config.raw.get('server.host')`.
- Files are read as UTF-8, so `§` and emoji are fine.

## Next

[11 · Validating values](11-validating-values.md): catch mistakes in the file at the start.
