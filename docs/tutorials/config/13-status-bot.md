# 13 · Capstone: status bot

This brings together every track: templates (01–05), datamaps (06–09) and config (10–12).

## What you will build

A status bot whose texts all live in a config file. The owner can rewrite them, with
functions and conditions, and reload them while the bot is running.

```text
[12:34:56] SMP is online with 1 player: Alex
[12:34:56] SMP is offline
-- config changed --
[12:34:56] SMP: online (1/20)
```

## Step 1: let the config hold templates

`bot.yaml`:

```yaml
name: SMP
prefix: '[%hh%:%mm%:%ss%] {{name}}'
status: "{{prefix}} is {{if(online, 'online', 'offline')}}"
```

```python
from mapres import MapResolver, datamap, loadConfig, maps


@datamap.braces.config(recursive=True)
class Config:
    name: str = 'name'
    prefix: str = 'prefix'
    status: str = 'status'


config = loadConfig(Config, runtime_path='bot.yaml')
resolver = MapResolver(syntaxes=['braces', 'percents'])
resolver.layers.add_layer([config, maps.logic, maps.time()])

print(resolver.res('{{status}}', online=True))
```

`recursive=True` makes the values templates ([09](../datamaps/09-recursive-maps.md)). They may
use the time map and all functions you load.

## Step 2: reload

```python
with open('bot.yaml', 'a', encoding='utf-8') as file:
    file.write('# edited by the owner\n')

config.reload()
```

`reload()` reads the file again **into the same object**. The resolver holds that object, so
it uses the new texts at once. An invalid file raises an error and the bot keeps its old texts.

## Complete program

`bot.yaml`:

```yaml
# Texts of the bot. Available: name, online, players, slots
name: SMP
prefix: '[%hh%:%mm%:%ss%] {{name}}'
status: "{{prefix}} is {{if(online, 'online with {{plural(players)}}', 'offline')}}"
```

`bot.py`:

```python
from mapres import ConfigValidationError, MapResolver, datamap, loadConfig, maps


@datamap.braces.config(recursive=True)
class Config:
    name: str = 'name'
    prefix: str = 'prefix'
    status: str = 'status'


@datamap.braces.callable
class BotFunctions:
    def plural(self, players):
        return f'{len(players)} player{"" if len(players) == 1 else "s"}: {", ".join(players)}'

    def count(self, items):
        return len(items)


class Bot:
    def __init__(self, path):
        self.config = loadConfig(Config, runtime_path=path)
        self.resolver = MapResolver(syntaxes=['braces', 'percents'])
        self.resolver.layers.add_layer([self.config, BotFunctions, maps.logic, maps.time()])

    def post(self, **state):
        print(self.resolver.res('{{status}}', **state))      # send to a chat channel instead

    def reload(self):
        try:
            self.config.reload()
        except ConfigValidationError as e:
            print(f'keeping the old texts: {e}')


bot = Bot('bot.yaml')
bot.post(online=True, players=['Alex'], slots=20)
bot.post(online=False, players=[], slots=20)

# the owner edits the file; here the bot does it
print('-- config changed --')
editor = loadConfig(Config, runtime_path='bot.yaml')
editor.status = "{{prefix}}: {{if(online, 'online ({{count(players)}}/{{slots}})', 'offline')}}"
editor.save()

bot.reload()
bot.post(online=True, players=['Alex'], slots=20)
```

## How it works

```
bot.yaml ─► Config (recursive) ──┐
            BotFunctions, logic ─┼─► MapResolver ─► '{{status}}' ─► chat message
            time ────────────────┤
            online, players ─────┘ keyword arguments: inserted as text
```

- **Your code knows one token, `{{status}}`.** What it says is up to the config, and your
  functions are its vocabulary.
- **Player names stay harmless.** They arrive as keyword arguments, so a player called
  `{{prefix}}` is just a strange name.
- **The edit keeps the owner's comment** at the top of the file, because the bot saves
  through the config object ([12](12-editing-and-saving.md)).
- `MapResolver(cache=True)` keeps parsed templates, which helps when a bot posts the same
  few templates all day. Values are always looked up again.

## Where to go from here

- Reference: [Templates](../../templates.md), [Functions](../../functions.md),
  [Datamaps](../../datamaps.md), [Config](../../config.md).
- Call `bot.reload()` from a chat command, or when the file's modification time changes.
