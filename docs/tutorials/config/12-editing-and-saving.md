# 12 · Editing and saving

This builds on [11](11-validating-values.md): you can load and check a config.

## What you will build

A new version of a program that renames a key. The user's file upgrades itself, and everything
else in it stays exactly as it was.

```text
# My server, please keep my notes!
server:
    name: 'Survival'  # shown in the lobby
    # Highest number of players
    max-players: 60

    # Never below 5
    view-distance: 8
# Version of this file, please do not change it
config-version: 2
```

## Step 1: change a value

`config.yaml`:

```yaml
server:
  name: 'Survival'  # shown in the lobby
  slots: 50
```

```python
from typing import Optional

from mapres import datamap, loadConfig


@datamap.braces.config
class Config:
    name: str = 'server.name'
    slots: Optional[int] = 'server.slots'


config = loadConfig(Config, runtime_path='config.yaml')
config.name = 'Creative'                    # a field
config.updateKey('server.slots', 60)        # or any key by its path
config.save()

print(open('config.yaml').read().splitlines()[1].strip())   # name: 'Creative'  # shown in the lobby
```

Nothing is written before `save()`. A value of the wrong type raises
`ConfigValidationError` and changes nothing.

## Step 2: add, move and remove keys

```python
config.addKey('server.motd', 'Hello', comment='Shown in the server list')
config.insertKey('server.region', 'EU', after='server.name', blank_lines_before=1)
config.removeKey('server.slots')            # 60

config.slots                                # None

config.moveKey('server.motd', 'messages.motd')
config.hasKey('server.motd')                # False
```

Fields follow along: `slots` is gone from the file, so the field is `None`. `moveKey()` renames or
moves a key and takes its value and comments with it.

## Step 3: work with comments

```python
config.addComment('server.region', 'EU or US')
config.removeComment('messages.motd', 'Shown in the server list')
config.insertComment('End of file', after='messages.motd')
config.save()
```

A comment belongs to the key below it. Removing or moving a key never touches the comments
of its neighbours.

## Step 4: upgrade old files

`old.yaml`:

```yaml
slots: 50  # was enough so far
```

```python
@datamap.braces.config
class Versioned:
    __config_version__ = 2
    __migrations__ = {2: {'slots': 'server.max-players'}}    # to version 2: old path, new path

    max_players: int = 'server.max-players'


loadConfig(Versioned, runtime_path='old.yaml').max_players    # 50
```

`loadConfig()` runs the steps a file still needs, writes the result, and keeps the old file as
`old.yaml.v1.bak`. A step can also be a function that uses the methods above.

## Complete program

`config.yaml`:

```yaml
# My server, please keep my notes!
server:
    name: 'Survival'  # shown in the lobby
    slots: 60

    # Never below 5
    view-distance: 8
```

`bot.py`:

```python
from mapres import datamap, loadConfig


def rename_slots(file):
    if file.hasKey('server.slots'):
        file.moveKey('server.slots', 'server.max-players')
        file.addComment('server.max-players', 'Highest number of players')


@datamap.braces.config
class Config:
    __config_version__ = 2
    __migrations__ = {2: rename_slots}

    name: str = 'server.name'
    max_players: int = 'server.max-players'


loadConfig(Config, runtime_path='config.yaml')

with open('config.yaml', encoding='utf-8') as file:
    print(file.read(), end='')
```

## How it works

```
config.save() ─► changed values are checked ─► temporary file ─► replaces config.yaml
                 unchanged ones keep their exact spelling         in one step
```

- **The file keeps its style:** comments, quotes, key order, indentation, line endings, and
  spellings such as `1.50` or `0x10`.
- **Saving is atomic.** If the program stops halfway, the old file is still complete.
- **Changes of others are safe.** If somebody edited the file since it was read, `save()` raises
  `ConfigChangedError`. Call `reload()` and make your change again.
- **A file without a version has version 1.** Users never need to write the number themselves, and
  steps that a file already went through do not run again.
- `updateKey()` changes an existing key and `addKey()` creates a new one, with its section if that
  is missing. Mixing them up raises `KeyError`.
- Paths work for whole sections too: `config.removeKey('server')`.

## Next

[13 · Capstone: status bot](13-status-bot.md): everything together.
