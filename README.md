# MapRes
A powerful string-mapping utility for many use cases.

## Installation
```bash
pip install mapres
```

## Configuration
`loadConfig(schema)` copies the packaged default to the configured runtime path when it does not exist, then recursively merges runtime values over packaged defaults. Existing runtime files retain their overrides while receiving defaults for newly added keys.