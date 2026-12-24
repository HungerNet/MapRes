import argparse
import importlib
import os
import sys

from .configloader import _unknown_key, read_config
from .exceptions import ConfigError


class _UsageError(Exception):
    '''The command cannot run as it was given.'''


def _load_schema(name):
    module_name, _, class_name = name.partition(':')
    if not module_name or not class_name:
        raise _UsageError(f'--schema must look like mybot.config:Config, not {name!r}')
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())  # the installed command does not have it
    try:
        schema = importlib.import_module(module_name)
    except Exception as exc:
        raise _UsageError(f'cannot import {module_name!r}: {type(exc).__name__}: {exc}') from exc
    for part in class_name.split('.'):
        try:
            schema = getattr(schema, part)
        except AttributeError:
            raise _UsageError(f'{module_name!r} has no {class_name!r}') from None
    if not isinstance(schema, type) or getattr(schema, '__mode__', None) != 'config':
        raise _UsageError(f'{name!r} is not a config, declare it with @datamap.config')
    return schema


def _check(args):
    schema = _load_schema(args.schema)
    path = args.config or os.fspath(getattr(schema, '__user_config_path__', 'config/config.yaml'))
    if not os.path.isfile(path):
        raise _UsageError(f'{path} does not exist')

    # show every unknown key here, unless the schema has its own opinion
    own_mode = getattr(schema, '__unknown_keys__', 'suggest')
    try:
        result = read_config(schema, path, unknown_mode='warn' if own_mode == 'suggest' else own_mode)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1

    for key, line, suggestion in result.warnings:
        print(f'warning: {path}, line {line}: {key}: {_unknown_key(suggestion)}', file=sys.stderr)
    if result.version and result.version[0] < result.version[1]:
        old, new = result.version
        print(f'{path} has version {old} and will be upgraded to {new} when the program loads it')
    if result.warnings and args.strict:
        return 1
    print(f'{path} is valid')
    return 0


def main(argv=None):
    '''The `mapres` command. Returns its exit code.'''
    parser = argparse.ArgumentParser(prog='mapres', description='Tools for MapRes configs.')
    commands = parser.add_subparsers(dest='command', required=True, metavar='command')
    check = commands.add_parser(
        'check', help='check a config file without changing it',
        description='Check a config file without changing it.',
        epilog='Exit codes: 0 valid, 1 invalid, 2 the check could not run.',
    )
    check.add_argument('config', nargs='?', help='the file (default: the path the schema declares)')
    check.add_argument(
        '--schema', required=True, metavar='MODULE:CLASS', help='the config class, such as mybot.config:Config'
    )
    check.add_argument('--strict', action='store_true', help='fail on unknown keys as well')
    check.set_defaults(run=_check)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (_UsageError, OSError) as exc:
        print(f'mapres: {exc}', file=sys.stderr)
        return 2
