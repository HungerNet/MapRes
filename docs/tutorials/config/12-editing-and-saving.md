# 12 · Editing and saving

This builds on [11](11-validating-values.md): you can load and check a config.

## What you will build

A migration that renames a key, adds a new one with a comment, and leaves everything else in
the user's file exactly as it was.

```text
# My server, please keep my notes!
server:
    name: 'Survival'  # shown in the lobby
    # Highest number of players
    max-players: 60

    # Never below 5
    view-distance: 8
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
```

Fields follow along: `slots` is gone from the file, so the field is `None`.

## Step 3: work with comments

```python
config.addComment('server.region', 'EU or US')
config.removeComment('server.motd', 'Shown in the server list')
config.insertComment('End of file', after='server.motd')
config.save()
```

A comment belongs to the key below it. Removing or moving a key never touches the comments
of its neighbours.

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

`migrate.py`:

```python
from typing import Optional

from mapres import datamap, loadConfig


@datamap.braces.config
class Config:
    name: str = 'server.name'
    slots: Optional[int] = 'server.slots'
    max_players: Optional[int] = 'server.max-players'


config = loadConfig(Config, runtime_path='config.yaml')

if config.slots is not None:
    config.insertKey(
        'server.max-players', config.slots, after='server.slots',
        comment='Highest number of players',
    )
    config.removeKey('server.slots')
    config.save()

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
- `updateKey()` changes an existing key and `addKey()` creates a new one. Mixing them up
  raises `KeyError`, so a typo cannot create a stray key.
- Paths work for whole sections too: `config.removeKey('server')`.

## Next

[13 · Capstone: status bot](13-status-bot.md): everything together.
