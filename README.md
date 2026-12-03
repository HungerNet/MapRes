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