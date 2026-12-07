# MapRes
A powerful string-mapping utility for many use cases.

## Installation
```bash
pip install mapres
```

## Configuration
`loadConfig(schema)` copies the packaged default to the configured runtime path when it does not exist, then recursively merges runtime values over packaged defaults. Existing runtime files retain their overrides while receiving defaults for newly added keys. Config fields use their string defaults as dotted YAML paths; missing non-optional fields and values that fail type validation raise `ConfigValidationError` with the YAML path. Schema-backed edits and `save()` apply the same type checks, and saving uses an atomic replacement.

Loaded config datamaps support editing by dotted YAML path. `updateKey` changes an existing key, `addKey` appends a missing key to its mapping, and `insertKey` places one before or after an existing sibling. `removeKey` removes a key. `addComment` attaches a comment above a key, while `insertComment` places a comment relative to an existing key. `removeComment` removes matching comments (or all comments attached to a key when no text is given). Key and comment operations accept `blank_lines_before` and `blank_lines_after` to control separation. `save()` writes edits to the runtime config file and preserves YAML comments, quotes, and key order.

```python
config.updateKey('information.name', 'new_example_name')
config.addKey('information.description', 'Example config', comment='Shown in the panel')
config.insertKey('information.version', 1, before='information.name')
config.addComment('information.name', 'Human-readable server name')
config.removeComment('information.name', 'Human-readable server name')
config.save()
```

## Callable Maps

Callable datamaps expose public methods defined on the map class. Calls accept comma-separated bare map keys/paths, numeric literals, or quoted string literals. Bare names resolve through the active maps; quoted strings and numbers are parsed as literals. Calls do not evaluate Python expressions or attribute access, and nested calls are not supported.

```python
from mapres import MapResolver, maps

resolver = MapResolver()
resolver.layers.add_layer([
	{'server': {'id': 'smp'}, 'tps': '19.56'},
	maps.strings,
	maps.math,
])

resolver.res('{{strings.upper(server.id)}}')  # 'SMP'
resolver.res('{{upper(server.id)}}')          # short alias
resolver.res("{{strings.upper('text')}}")    # string literal
resolver.res('{{math.round(tps, 1)}}')         # '19.6'
resolver.res('{{round(4.25629, 2)}}')          # '4.26'
resolver.res('{{round(1.01, 1, trim_zeros=True)}}') # '1'
```

The built-in `maps.strings` callable map provides `upper`, `lower`, `title`, `capitalize`, and `trim`. `maps.math` provides `round`, `abs`, `floor`, `ceil`, `min`, and `max`; math operations accept numeric literals, numeric values, and numeric strings resolved from maps. `round` uses decimal half-up behavior, so `2.5` rounds to `3`. Pass `trim_zeros=True` to remove trailing fractional zeroes and the decimal point; the default is `False`. Callable keywords use boolean literals: `True` or `False`. Namespaced calls use `strings.<function>` or `math.<function>`; unqualified calls resolve to the first matching callable in map-layer priority order.