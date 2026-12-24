# Templates

A template is text with tokens. New here? Start with the [tutorials](tutorials/README.md).

```python
from mapres import MapResolver, maps

resolver = MapResolver()
resolver.layers.add_layer([{'user': {'name': 'Alex', 'tags': ['admin', 'dev']}}, maps.strings])

resolver.res('Hi {{user.name}}')              # 'Hi Alex'
resolver.res('{{user.tags.0}}')               # 'admin'
resolver.res('{{upper(user.name)}}')          # 'ALEX'
```

## Tokens

| Name | Token | Name | Token |
| --- | --- | --- | --- |
| `braces` | `{{key}}` | `pipes` | <code>&#124;key&#124;</code> |
| `dollars` | `${key}` | `percents` | `%key%` |
| `paren_dollars` | `$(key)` | `at_tags` | `@key@` |
| `angles` | `<key>` | `colons` | `:key:` |

All delimiters are active unless you choose with `syntaxes`:

```python
MapResolver(syntaxes='braces')
MapResolver(syntaxes=['braces', 'angles'])
```

A backslash escapes one token: `\{{name}}` prints `{{name}}`.

### Keys

- A key consists of letters, digits, `_` and `-`. Parts are separated by dots: `server.max-players`.
- Hyphens are allowed in parts that start with a letter, and a part cannot end in `-` or `_`.
  `:30-11:` in a list of times is therefore plain text.
- A number picks a list item (`tags.0`), or a dictionary key of that name.
- Attributes of your own objects are never read. Convert them to dictionaries, or use a
  [datamap](datamaps.md).

### Values

| Value | Printed as |
| --- | --- |
| text, numbers, `True` | `str(value)` |
| `None` | nothing |
| `Decimal` | plain digits, never `1E+3` |
| an `Enum` member | its value |

Values are inserted as they are. Tokens inside a value are only resolved if it comes from a
[recursive map](datamaps.md#recursive-maps).

## Calls

`function(arguments)` works in `{{...}}` and `$(...)` for every loaded callable map. The
[functions](functions.md) page lists the built-in ones.

| Argument | Example | Passed as |
| --- | --- | --- |
| key | `upper(user.name)` | the value, with its type |
| text | `upper('hi')`, `upper("hi")` | text |
| text with tokens | `upper('hi {{user.name}}')` | text, tokens in the call's own delimiter are filled in |
| number | `round(4.256, 2)` | number |
| `True`, `False` | `round(1.0, trim_zeros=True)` | boolean |
| another call | `round(abs(offset))` | its result, with its type |
| another token | `upper($(user.name))` | its value, with its type |
| keyword | `round(tps, digits=1)` | any of the above, by name |

Both `strings.upper(...)` (namespace) and `upper(...)` (first loaded map that has it) work.
Calls never evaluate Python.

## MapResolver

`MapResolver(layers=None, cache=False, cache_size=1024, syntaxes=None)`

| Member | Does |
| --- | --- |
| `res(text, **values)` | resolves a template |
| `res(text, override_maps=..., extra_maps=...)` | adds maps before or after all layers for one call |
| `check(text, **values)` | finds mistakes without resolving, see [below](#checking-templates) |
| `layers.add_layer(maps, priority=0)` | adds a map or a list of maps |

### Lookup order

1. keyword arguments of `res()`
2. `override_maps`
3. layers, lowest `priority` first; within a list, first map first
4. `extra_maps`

The first value that is not null wins.

### Caching

`cache=True` keeps up to `cache_size` parsed templates, and drops the least recently used one
first. Only the parsing is cached: values are looked up on every call and cannot be stale.

## Module-level functions

```python
from mapres import res, rprint, setGlobalMaps

setGlobalMaps({'motd': 'Hello'}, syntaxes='braces')

res('{{motd}}, {{name}}!', name='Alex')     # 'Hello, Alex!'
rprint('{{motd}}', 42, sep=' | ')           # Hello | 42
```

`rprint()` takes the arguments of `print()` and resolves every string among them.
`setGlobalMaps(*maps, priority=0, syntaxes=None)` fills the resolver both functions share.
In a library, create your own `MapResolver` instead.

## Missing keys

A [datamap](datamaps.md) decides with `missing_key` what happens to a token that cannot be
resolved. The first map in lookup order that declares it decides for the whole template.

| `missing_key` | Result |
| --- | --- |
| `'error'` | `MissingKeyError` (default) |
| `'silent'`, `'raw'` | the token stays as it was written |
| `'placeholder'` | `<missing:key>` |

For a single token, use [`default()`](functions.md#logic).

## Checking templates

`check()` looks for unknown keys and functions and for wrong arguments, without rendering the
template. Use it when a user saves one:

```python
problems = resolver.check('Hi {{user.nmae}}, {{uper(user.name)}}')
str(problems[0])      # "{{user.nmae}}: unknown key 'user.nmae', did you mean 'user.name'?"
problems[1].token     # '{{uper(user.name)}}'
problems[1].message   # "unknown function 'uper', did you mean 'upper'?"

resolver.check('Hi {{user.name}}')    # []
```

- It takes the same arguments as `res()`. Pass values that are only known later as examples, such as
  `check(text, player='Alex')`, or their keys are reported as unknown.
- Every problem is found, also in branches that `if()` would skip, and in the values of recursive maps.
- Keys inside `default()` and `exists()` may be missing. For your own functions, see
  [`@lazy`](datamaps.md#callable-maps).
- Functions are not called, so it cannot tell whether a value suits a function, such as
  `round('abc')`. Providers of dynamic maps do run.

## Errors

| Error | When |
| --- | --- |
| `MissingKeyError` | a key or function does not exist; has `.key` and `.token` |
| `ConfigValidationError` | a [config](config.md) value is missing or has the wrong type |
| `ConfigSyntaxError` | a config file is not valid YAML |
| `ConfigChangedError` | a config file was changed by somebody else before `save()` |
| `MapResError` | base class of all errors, also raised for errors inside functions and for loops |

```python
from mapres import MapResError

try:
    resolver.res('{{nobody}}')
except MapResError as e:
    print(e)

resolver.res('{{shout(user.name)}}')   # raises MissingKeyError
```
