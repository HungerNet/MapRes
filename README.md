# MapRes
A powerful string-mapping utility for many use cases.

## Installation
```bash
pip install mapres
```

## Configuration
`loadConfig(schema)` copies the packaged default to the configured runtime path when it does not exist. Use `loadConfig(schema, write_default=False)` to avoid creating a runtime copy; the packaged default is loaded directly and an existing runtime file is recursively merged over it as an optional override.