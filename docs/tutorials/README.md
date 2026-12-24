# MapRes tutorials

Thirteen tutorials in three tracks. Each one builds a small, complete program and then
explains the part of MapRes that makes it work. Work through them in order: every tutorial
uses what the previous ones introduced. The [reference guides](../README.md) list every
option; the tutorials teach how the pieces fit together.

```
Track 1: templates              Track 2: datamaps               Track 3: config

01 First template               06 Your first datamap           10 First config
02 Maps and layers      ──►     07 Dynamic maps         ──►     11 Validating values
03 Calling functions            08 Callable maps                12 Editing and saving
04 Fallbacks and conditions     09 Recursive maps               13 Capstone: status bot
05 Delimiters, missing keys
```

## Track 1: templates

Fill text with data. Dictionaries are all you need.

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 01 | [First template](templates/01-first-template.md) | a welcome message | `res()`, `MapResolver`, nested keys, list items |
| 02 | [Maps and layers](templates/02-maps-and-layers.md) | a message catalog with overrides | priorities, `override_maps`, `extra_maps`, colors |
| 03 | [Calling functions](templates/03-calling-functions.md) | a performance line | `maps.strings`, `maps.math`, `maps.dates`, keywords, nested calls |
| 04 | [Fallbacks and conditions](templates/04-fallbacks-and-conditions.md) | a status line that copes with missing data | `maps.logic`: `default()`, `if()`, comparisons |
| 05 | [Delimiters and missing keys](templates/05-delimiters-and-missing-keys.md) | a chat formatter for untrusted text | `syntaxes`, escaping, `missing_key`, `check()` |

## Track 2: datamaps

Write maps as classes, and teach templates new tricks.

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 06 | [Your first datamap](datamaps/06-your-first-datamap.md) | a message theme with a variant | `@datamap`, nested keys, inheritance |
| 07 | [Dynamic maps](datamaps/07-dynamic-maps.md) | a log line with live values | `maps.time()`, `providers`, snapshots |
| 08 | [Callable maps](datamaps/08-callable-maps.md) | your own `format` functions | `callable`, namespaces, `@lazy` |
| 09 | [Recursive maps](datamaps/09-recursive-maps.md) | messages built from messages | `recursive=True`, trusted and untrusted text |

## Track 3: config

Load the same maps from YAML files that people edit.

| # | Tutorial | You build | You learn |
| --- | --- | --- | --- |
| 10 | [First config](config/10-first-config.md) | a bot with a settings file | `loadConfig()`, YAML paths, optional and default values |
| 11 | [Validating values](config/11-validating-values.md) | a config checker | field types, limits, sections, `ConfigError` |
| 12 | [Editing and saving](config/12-editing-and-saving.md) | a config that upgrades itself | `insertKey()`, `moveKey()`, comments, `save()`, versions |
| 13 | [Capstone: status bot](config/13-status-bot.md) | a bot with editable, reloadable texts | every track together, `watch()` |

## Conventions used in the tutorials

- Code uses 4-space indentation, single quotes and f-strings, like CalagoAPI.
- A result is written as a comment behind the call: `res('{{x}}', x=1)   # '1'`.
- Blocks with a file name above them, such as `config.yaml`, are files next to your script.
- Resolver methods and functions follow the library: `loadConfig()` and `updateKey()` are
  camelCase, parameters such as `runtime_path=` are snake_case.
