# 09 · Recursive maps

This builds on [06](06-your-first-datamap.md) and on trusted and untrusted text from [05](../templates/05-delimiters-and-missing-keys.md).

## What you will build

Messages that are built from other messages, so the server name and the prefix are written
in one place only.

```text
[Hub] Welcome Alex! Need help? Visit hub.example.com/help
[Hub] Sam said: {{help}}
```

## Step 1: put tokens into values

```python
from mapres import MapResolver, datamap


@datamap.braces(recursive=True)
class Messages:
    domain: str = 'hub.example.com'
    help: str = 'Visit {{domain}}/help'


resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(Messages)
resolver.res('{{help}}')   # 'Visit hub.example.com/help'
```

`recursive=True` says: the values of this map are templates. They can use every key and
function that your templates can.

## Step 2: mix them with untrusted text

```python
resolver.res('{{text}}', text='{{help}}')   # '{{help}}'
```

The keyword argument is not part of the recursive map, so it is inserted as it is.

## Step 3: catch loops

```python
@datamap.braces(recursive=True)
class Loop:
    a: str = 'see {{b}}'
    b: str = 'see {{a}}'


resolver.res('{{a}}', extra_maps=Loop)   # raises EvaluationError: a -> b -> a
```

## Complete program

```python
from mapres import MapResolver, datamap


@datamap.braces(recursive=True)
class Messages:
    name: str = 'Hub'
    domain: str = 'hub.example.com'
    prefix: str = '[{{name}}]'
    help: str = 'Visit {{domain}}/help'
    welcome: str = '{{prefix}} Welcome {{player}}! Need help? {{help}}'
    said: str = '{{prefix}} {{player}} said: {{message}}'


resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(Messages)

print(resolver.res('{{welcome}}', player='Alex'))
print(resolver.res('{{said}}', player='Sam', message='{{help}}'))
```

## How it works

```
{{said}} ─► value of a recursive map ─► resolved: {{prefix}} ─► resolved: {{name}} ─► 'Hub'
                                                  {{message}} ─► keyword argument ─► inserted as text
```

- **Recursion belongs to the map, not to the template.** Only values of maps declared
  `recursive=True` are resolved. Keyword arguments, other maps and results of functions
  never are.
- **A loop is an error that names its keys,** for example `a -> b -> a`.
- `max_depth` (default `10`) limits how deep values of the map are resolved. Deeper tokens
  stay as text.
- A value is resolved before a function receives it: `{{upper(help)}}` works on the finished text.
- This is what you want for config files with messages, which is the next track.

## Next

[10 · First config](../config/10-first-config.md): load a map from a YAML file.
