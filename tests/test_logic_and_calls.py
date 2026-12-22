from datetime import datetime, timezone
from enum import Enum

import pytest

import mapres
from mapres import MapResolver, MissingKeyError, datamap, lazy, maps
from mapres.evaluator import EvaluationError


VALUES = {
    'name': 'Alex', 'nickname': None, 'empty': '', 'tps': '19.5', 'online': True, 'flag': 'false',
    'players': ['Alex', 'Sam'], 'server': {'max-players': 20, 'worlds': [{'id': 'nether'}]},
}


@pytest.fixture
def resolver():
    resolver = MapResolver()
    resolver.layers.add_layer([VALUES, maps.logic, maps.math, maps.strings])
    return resolver


@pytest.mark.parametrize('template, expected', [
    ("{{default(name, 'Guest')}}", 'Alex'),
    ("{{default(missing, 'Guest')}}", 'Guest'),
    ("{{default(nickname, 'Guest')}}", 'Guest'),
    ("{{default(missing, nickname, name)}}", 'Alex'),
    ("[{{default(empty, 'Guest')}}]", '[]'),
    ("{{default(upper(missing), 'Guest')}}", 'Guest'),
    ("{{upper(default(missing, 'guest'))}}", 'GUEST'),
    ("{{if(online, 'Up', 'Down')}}", 'Up'),
    ("{{if(flag, 'Up', 'Down')}}", 'Down'),
    ("[{{if(flag, 'Up')}}]", '[]'),
    ("{{if(online, name, missing)}}", 'Alex'),
    ("{{logic.if(exists(missing), missing, 'none')}}", 'none'),
    ("{{if(lt(tps, 15), 'Lag', 'OK')}}", 'OK'),
    ("{{if(and(online, ge(tps, 19.5)), 'Good', 'Bad')}}", 'Good'),
    ("{{or(flag, exists(nickname))}} {{not(flag)}}", 'False True'),
    ("{{or(online, missing)}}", 'True'),
    ("{{eq(name, 'Alex')}} {{eq(tps, 19.50)}} {{eq(flag, False)}} {{ne(name, 'Sam')}}", 'True True True True'),
    ("{{gt(2, 10)}} {{le(2, 2)}}", 'False True'),
])
def test_logic_map(resolver, template, expected):
    assert resolver.res(template) == expected


def test_logic_still_reports_missing_keys(resolver):
    for template in ('{{default(gone)}}', "{{if(gone, 'a', 'b')}}", '{{if(online, gone)}}'):
        with pytest.raises(MissingKeyError, match='gone'):
            resolver.res(template)


def test_logic_in_silent_mode_leaves_the_token():
    @datamap.braces(missing_key='silent')
    class Quiet:
        online: bool = True

    resolver = MapResolver()
    resolver.layers.add_layer([Quiet(), maps.logic])
    assert resolver.res("{{if(online, gone)}} {{default(gone, 'x')}}") == '{{if(online, gone)}} x'


def test_comparing_text_as_numbers_is_an_error(resolver):
    with pytest.raises(EvaluationError, match='not a valid number'):
        resolver.res('{{lt(name, 5)}}')


def test_lazy_functions_evaluate_only_what_they_use():
    calls = []

    @datamap.braces.callable
    class Tools:
        def track(self, value):
            calls.append(value)
            return value

        @lazy
        def first(self, *values, **options):
            return values[0]()

    resolver = MapResolver()
    resolver.layers.add_layer(Tools())
    assert resolver.res('{{first(track(1), track(2), extra=track(3))}}') == '1'
    assert calls == [1]


@pytest.mark.parametrize('template, expected', [
    ('{{round(abs(-2.55), 1)}}', '2.6'),
    ('{{round(abs(min(-2.55, 1)), digits=1)}}', '2.6'),
    ("{{upper(lower('A, (B)'))}}", 'A, (B)'),
    ('{{strings.upper(strings.trim(name))}}', 'ALEX'),
    ('{{upper(server.worlds.0.id)}}', 'NETHER'),
    ('$(max(round(1.26, 1), $(abs(-1))))', '1.3'),
])
def test_calls_nest_without_their_own_delimiters(resolver, template, expected):
    assert resolver.res(template) == expected


@pytest.mark.parametrize('template', ['{{abs(abs(1)(2))}}', '{{abs(abs(1) 2)}}', '{{abs(a b)}}', '{{round(1, digits=)}}'])
def test_malformed_arguments_are_rejected(resolver, template):
    with pytest.raises(mapres.MapResError):
        resolver.res(template)


def test_list_items(resolver):
    assert resolver.res('{{players.0}} {{players(1)}} {{server.worlds.0.id}}') == 'Alex Sam nether'
    for template in ('{{players.2}}', '{{players.first}}', '{{name.0}}'):
        with pytest.raises(MissingKeyError):
            resolver.res(template)


def test_names_may_contain_hyphens(resolver):
    assert resolver.res('{{server.max-players}} {{abs(server.max-players)}}') == '20 20'
    with pytest.raises(MissingKeyError, match='max-player'):
        resolver.res('{{server.max-player}}')
    for text in ('open 10:30-11:00', '{{-name}}', '{{name-}}'):
        assert resolver.res(text) == text


def test_null_values_print_nothing_unless_another_map_has_a_value(resolver):
    assert resolver.res('[{{nickname}}]') == '[]'
    assert resolver.res('[{{upper(nickname)}}]') == '[]'
    assert resolver.res('{{nickname}}', extra_maps={'nickname': 'Lex'}) == 'Lex'


def test_enum_values_print_their_value():
    class Mode(Enum):
        EASY = 'easy'

    assert MapResolver().res('{{mode}}', mode=Mode.EASY) == 'easy'


def test_text_and_self_are_ordinary_variable_names():
    assert MapResolver().res('{{text}} {{self}}', text='a', self='b') == 'a b'
    assert mapres.res('{{text}}', text='a') == 'a'


def test_rprint_resolves_every_string(capsys):
    mapres.rprint('{{a}}', 5, '{{b}}', a='x', b='y', sep='|')
    mapres.rprint()
    assert capsys.readouterr().out == 'x|5|y\n\n'


def test_time_zones():
    assert maps.time().TZ is None
    assert maps.time(timezone.utc).TZ is timezone.utc
    with pytest.raises(ValueError, match="Unknown time zone 'Amercia/New_York'"):
        maps.time('Amercia/New_York')

    resolver = MapResolver()
    resolver.layers.add_layer(maps.time)
    before, shown, after = datetime.now(), resolver.res('%YYYY%-%MM%-%DD%'), datetime.now()
    assert shown in (before.strftime('%Y-%m-%d'), after.strftime('%Y-%m-%d'))
