# 13 · Capstone: status bot

This brings together every track: templates (01–05), datamaps (06–09) and config (10–12).

## What you will build

A status bot whose texts all live in a config file. The owner can rewrite them, with
functions and conditions, and the running bot picks up the changes by itself.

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

`watch()` does this by itself whenever the file changes:

```python
watcher = config.watch(on_change=lambda config: print('new texts'))
watcher.stop()
```

## Step 3: check the texts

A typo in a text is not an error of the file. `check()` finds it before the text is posted:

```python
config.status = '{{prefix}} is {{onlin}}'
[problem.message for problem in resolver.check('{{status}}', online=True)]   # ["unknown key 'onlin', did you mean 'online'?"]
```

## Complete program

`bot.yaml`:

```yaml
# Texts of the bot. Available: name, online, count, players, slots
name: SMP
prefix: '[%hh%:%mm%:%ss%] {{name}}'
status: "{{prefix}} is {{if(online, 'online with {{count}} {{plural(count, 'player')}}: {{join(players)}}', 'offline')}}"
```

`bot.py`:

```python
from threading import Event

from mapres import MapResolver, datamap, loadConfig, maps


@datamap.braces.config(recursive=True)
class Config:
    name: str = 'name'
    prefix: str = 'prefix'
    status: str = 'status'


class Bot:
    def __init__(self, path):
        self.config = loadConfig(Config, runtime_path=path)
        self.resolver = MapResolver(syntaxes=['braces', 'percents'])
        self.resolver.layers.add_layer([self.config, maps.logic, maps.strings, maps.time()])
        self.changed = Event()
        self.watcher = self.config.watch(self.on_change, self.on_error, interval=0.2)

    def post(self, online, players, slots=20):
        state = {'online': online, 'players': players, 'count': len(players), 'slots': slots}
        print(self.resolver.res('{{status}}', **state))      # send to a chat channel instead

    def on_change(self, config):
        for problem in self.resolver.check('{{status}}', online=True, players=[], count=0, slots=0):
            print(f'mistake in the texts: {problem.message}')
        self.changed.set()

    def on_error(self, error):
        print(f'keeping the old texts: {error}')


bot = Bot('bot.yaml')
bot.post(online=True, players=['Alex'])
bot.post(online=False, players=[])

# the owner edits the file; here the bot does it
print('-- config changed --')
editor = loadConfig(Config, runtime_path='bot.yaml')
editor.status = "{{prefix}}: {{if(online, 'online ({{count}}/{{slots}})', 'offline')}}"
editor.save()

bot.changed.wait(timeout=10)      # a real bot just keeps running
bot.post(online=True, players=['Alex'])
bot.watcher.stop()
```

## How it works

```
bot.yaml ─► Config (recursive) ──┐
            logic, strings ──────┼─► MapResolver ─► '{{status}}' ─► chat message
            time ────────────────┤
            online, players ─────┘ keyword arguments: inserted as text
```

- **Your code knows one token, `{{status}}`.** What it says is up to the config, and the
  functions you load are its vocabulary. Add your own with a [callable map](../datamaps/08-callable-maps.md).
- **Player names stay harmless.** They arrive as keyword arguments, so a player called
  `{{prefix}}` is just a strange name.
- **The edit keeps the owner's comment** at the top of the file, because the bot saves
  through the config object ([12](12-editing-and-saving.md)).
- `MapResolver(cache=True)` keeps parsed templates, which helps when a bot posts the same
  few templates all day. Values are always looked up again.

## Where to go from here

- Reference: [Templates](../../templates.md), [Functions](../../functions.md),
  [Datamaps](../../datamaps.md), [Config](../../config.md).
- `on_change` runs in a background thread. In an `asyncio` bot, pass work on with
  `loop.call_soon_threadsafe()`.
