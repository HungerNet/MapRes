import sys

import pytest

import mapres
from mapres import MapResolver, datamap, maps
from mapres.evaluator import EvaluationError
from mapres.exceptions import MissingKeyError


@datamap.braces.config(recursive=True)
class Settings:
    title: str = 'Welcome to {{name}}'
    name: str = 'smp'
    escaped: str = r'write \{{name}}'
    clock: str = '{{name}} at 10:30:00'
    growing: str = 'x{{growing}}'
    broken: str = 'hi {{gone}}'


def make_resolver(*layers, **options):
    resolver = MapResolver(**options)
    resolver.layers.add_layer(list(layers))
    return resolver


def test_tokens_in_untrusted_text_are_not_resolved():
    resolver = make_resolver(Settings(), {'stored': '{{name}}'}, maps.strings)

    assert resolver.res('{{message}}', message='{{name}}') == '{{name}}'
    assert resolver.res('{{stored}}') == '{{name}}'
    assert resolver.res('{{trim(message)}}', message=' {{name}} ') == '{{name}}'


def test_escaped_tokens_survive_recursive_maps():
    resolver = make_resolver(Settings())
    assert resolver.res(r'\{{name}} is {{name}}') == '{{name}} is smp'
    assert resolver.res('{{escaped}}') == 'write {{name}}'


def test_recursive_values_are_resolved_before_a_call_receives_them():
    resolver = make_resolver(Settings(), maps.strings)
    assert resolver.res('{{upper(title)}}') == 'WELCOME TO SMP'


def test_recursive_values_inside_containers_are_resolved():
    @datamap.braces(recursive=True)
    class Nested:
        name: str = 'smp'

        class server:
            greeting = 'hi {{name}}'
            tags = ['{{name}}', 1]

    resolver = make_resolver(Nested())
    assert resolver.res('{{server.greeting}} {{server.tags}}') == "hi smp ['smp', 1]"


def test_self_reference_is_reported_with_its_path():
    with pytest.raises(EvaluationError, match='growing -> growing'):
        make_resolver(Settings()).res('{{growing}}')


def test_silent_mode_keeps_a_call_whose_recursive_argument_is_missing():
    @datamap.braces(recursive=True, missing_key='silent')
    class Quiet:
        broken: str = 'hi {{gone}}'

    resolver = make_resolver(Quiet(), maps.strings)
    assert resolver.res('{{broken}}') == 'hi {{gone}}'
    assert resolver.res('{{upper(broken)}}') == '{{upper(broken)}}'


def test_max_depth_limits_each_recursive_map():
    @datamap.braces(recursive=True, max_depth=1)
    class Shallow:
        a: str = '{{b}}'
        b: str = '{{c}}'
        c: str = 'end'

    assert make_resolver(Shallow()).res('{{a}}') == '{{c}}'


def test_syntaxes_limit_what_counts_as_a_token():
    text = 'at 10:30:00 <b>{{name}}</b> a|b|c'
    with pytest.raises(MissingKeyError):
        make_resolver({'name': 'smp'}).res(text)

    for syntaxes in ('braces', ['braces'], {'braces', 'dollars'}):
        assert make_resolver({'name': 'smp'}, syntaxes=syntaxes).res(text) == 'at 10:30:00 <b>smp</b> a|b|c'


def test_syntaxes_also_apply_to_recursive_values_and_the_cache():
    resolver = make_resolver(Settings(), {'other': 1}, syntaxes=['braces'], cache=True)
    assert resolver.res('{{clock}}') == 'smp at 10:30:00'
    assert resolver.res('{{clock}}') == 'smp at 10:30:00'


def test_unknown_syntax_names_are_rejected():
    with pytest.raises(ValueError, match="'brace'"):
        MapResolver(syntaxes=['brace'])


def test_global_resolver_can_limit_syntaxes(monkeypatch):
    monkeypatch.setattr('mapres.resolver._DEFAULT_RESOLVER', MapResolver())
    mapres.setGlobalMaps({'name': 'smp'}, syntaxes='braces')
    assert mapres.res('10:30:00 {{name}}') == '10:30:00 smp'


def test_dynamic_maps_are_read_once_per_resolution():
    reads = []

    @datamap.braces.dynamic
    class Counter:
        first: str = None
        second: str = None

        @property
        def providers(self):
            return {
                'first': lambda: reads.append('first') or len(reads),
                'second': lambda: reads.append('second') or len(reads),
            }

    resolver = make_resolver(Counter())
    assert resolver.res('{{first}} {{second}} {{first}}') == '1 2 1'
    assert reads == ['first', 'second']
    assert resolver.res('{{first}}') == '3'


def test_time_tokens_come_from_one_moment(monkeypatch):
    from datetime import datetime, timedelta

    class Clock(datetime):
        moment = datetime(2026, 1, 1, 12, 59, 59, 999000)

        @classmethod
        def now(cls, tz=None):
            cls.moment += timedelta(milliseconds=1)
            return cls.moment

    # mapres.maps.time is the map; the module is only reachable here
    monkeypatch.setattr(sys.modules['mapres.maps.time'], 'datetime', Clock)
    assert make_resolver(maps.time('UTC')).res('%hh%-%mm%-%ss%') == '13-00-00'
