# 05 · Delimiters and missing keys

This builds on [01–04](../README.md#track-1-templates): you can write any template.

## What you will build

A chat formatter that is safe to use with whatever players type: times, HTML, and even
template tokens.

```text
[Survival] Alex: meet at 10:30:00 <b>sharp</b>
[Survival] Sam: my token is {{secret}}
[Survival] {{rank}} joined
```

## Step 1: choose your delimiters

MapRes understands eight ways to write a token:

| Name | Token | Name | Token |
| --- | --- | --- | --- |
| `braces` | `{{key}}` | `pipes` | <code>&#124;key&#124;</code> |
| `dollars` | `${key}` | `percents` | `%key%` |
| `paren_dollars` | `$(key)` | `at_tags` | `@key@` |
| `angles` | `<key>` | `colons` | `:key:` |

All of them are active at first, which bites as soon as text contains a time:

```python
from mapres import MapResolver

MapResolver().res('at 10:30:00')                          # raises MissingKeyError: '30'
MapResolver(syntaxes='braces').res('at 10:30:00')         # 'at 10:30:00'

resolver = MapResolver(syntaxes=['braces', 'angles'])     # several work too
```

Limit every resolver to the delimiters you use.

## Step 2: escape a token

```python
resolver.res(r'Write \{{name}} to insert {{name}}', name='Alex')   # 'Write {{name}} to insert Alex'
```

## Step 3: decide what a missing key does

```python
from mapres import datamap


@datamap.braces(missing_key='silent')
class Messages:
    greeting: str = 'Hello'


resolver.layers.add_layer(Messages)
resolver.res('{{greeting}} {{nobody}}')   # 'Hello {{nobody}}'
```

| `missing_key` | A token that cannot be resolved |
| --- | --- |
| `'error'` | raises `MissingKeyError` (the default) |
| `'silent'` or `'raw'` | stays in the text as it was written |
| `'placeholder'` | becomes `<missing:key>` |

`Messages` is a **datamap**, a map written as a class. Track 2 is about them.

## Step 4: check a template first

When somebody else writes the template, look for mistakes before you use it:

```python
problems = resolver.check('{{greting}} {{player}}', player='Alex')
str(problems[0])    # "{{greting}}: unknown key 'greting', did you mean 'greeting'?"
len(problems)       # 1
```

`check()` takes the same arguments as `res()`. It also finds unknown functions, and does so whatever
`missing_key` says.

## Complete program

```python
from mapres import MapResolver, datamap


@datamap.braces(missing_key='silent')
class Chat:
    server: str = 'Survival'
    secret: str = 'hunter2'


resolver = MapResolver(syntaxes='braces')
resolver.layers.add_layer(Chat)

CHAT = '[{{server}}] {{player}}: {{message}}'
print(resolver.res(CHAT, player='Alex', message='meet at 10:30:00 <b>sharp</b>'))
print(resolver.res(CHAT, player='Sam', message='my token is {{secret}}'))
print(resolver.res('[{{server}}] {{rank}} joined'))
```

## How it works

```
template  '{{player}}: {{message}}'     written by you       ──► tokens are resolved
value     'my token is {{secret}}'      typed by a player    ──► inserted as text, never resolved
```

- **Only the template is searched for tokens.** What a player types arrives as a value, so
  `{{secret}}` stays harmless. Never build a template from user text with an f-string
  or `+`; pass it as a keyword argument.
- **Text that merely looks like a token stays text.** `a || b`, `std::vector` and `{{}}`
  contain no key.
- **The first map that declares `missing_key` decides** for the whole template.
- `setGlobalMaps(..., syntaxes='braces')` sets the delimiters of the module-level `res()`
  and `rprint()`.

## Next

[06 · Your first datamap](../datamaps/06-your-first-datamap.md): maps as classes.
