import time

import pytest

from mapres import MapResolver, datamap, maps


def make_resolver(*layers):
    resolver = MapResolver()
    resolver.layers.add_layer(list(layers))
    return resolver


@pytest.mark.parametrize('text', [
    'a || b', 'std::vector', '100%% sure', '<>', '{{}}', '${}', '$()', '@@',
    '{{name_}}', '<name_>', ':name_:', '{{name(}}', '{{name(x}}', '{{name(x)',
])
def test_lookalike_delimiters_stay_plain_text(text):
    assert make_resolver({'name': 'smp'}).res(text) == text


def test_text_after_a_failed_token_is_still_resolved():
    assert make_resolver({'name': 'smp'}).res('{{name(}} || {{name}}') == '{{name(}} || smp'


def test_unclosed_calls_do_not_take_exponential_time():
    text = '<a(' * 2000
    start = time.perf_counter()
    assert make_resolver({'a': 1}).res(text) == text
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize('template, expected', [
    ('$(upper($(trim(name))))', 'SMP'),
    ('$(upper($(upper(name))))', ' SMP '),
    ('$(round($(round(number, 2)), 1))', '2.6'),
    ('$(min($(min(4, 3)), 5))', '3'),
])
def test_calls_nest_with_any_value_and_any_function(template, expected):
    resolver = make_resolver({'name': ' smp ', 'number': 2.567}, maps.strings, maps.math)
    assert resolver.res(template) == expected


def test_nested_values_are_never_parsed_as_source():
    resolver = make_resolver({
        'greeting': 'Hello, World', 'quote': "it's", 'pointer': 'secret', 'secret': 'leaked', 'empty': '',
    }, maps.strings)

    assert resolver.res('{{upper({{greeting}})}}') == 'HELLO, WORLD'
    assert resolver.res('{{upper({{quote}})}}') == "IT'S"
    assert resolver.res('{{upper({{pointer}})}}') == 'SECRET'
    assert resolver.res('[{{upper({{empty}})}}]') == '[]'
    assert resolver.res("{{upper('say {{quote}}!')}}") == "SAY IT'S!"


def test_string_literals_may_contain_operators_and_other_delimiters():
    resolver = make_resolver(maps.strings)

    assert resolver.res("{{upper('a=b')}}") == 'A=B'
    assert resolver.res("{{upper('10:30:00')}}") == '10:30:00'
    assert resolver.res("{{upper('<b> 5% | 6%')}}") == '<B> 5% | 6%'


def test_call_syntax_looks_up_dotted_maps():
    assert make_resolver({'server': {'ports': {'web': 80}}}).res('{{server.ports(web)}}') == '80'


def make_missing_map(mode):
    @datamap.braces(missing_key=mode)
    class MissingMap:
        present: str = 'yes'

    return MissingMap()


def test_silent_mode_leaves_the_whole_call_untouched():
    resolver = make_resolver(make_missing_map('silent'), maps.strings, maps.math, {'users': {}, 'id': 5})

    for text in ('{{upper(gone)}}', '{{round(gone, 1)}}', '{{round({{abs(gone)}}, 1)}}', '{{users({{id}})}}'):
        assert resolver.res(text) == text


def test_placeholder_mode_names_the_missing_argument():
    resolver = make_resolver(make_missing_map('placeholder'), maps.math)
    assert resolver.res('{{round(gone, 1)}}') == '<missing:gone>'


def test_missing_key_mode_is_not_masked_by_maps_that_do_not_declare_one():
    resolver = make_resolver(maps.ascii_colors, make_missing_map('silent'))
    assert resolver.res('{{gone}}') == '{{gone}}'


@pytest.mark.parametrize('template, expected', [
    ('{{round(1234, -2)}}', '1200'),
    ('{{round(-0.4)}}', '0'),
    ('{{round(-0.04, 1)}}', '0.0'),
    ('{{abs(-0.0000001)}}', '0.0000001'),
    ('{{max(1e3, 5)}}', '1000'),
    ('{{round(123456789012345678901234567890.55, 1)}}', '123456789012345678901234567890.6'),
])
def test_math_results_use_plain_notation(template, expected):
    assert make_resolver(maps.math).res(template) == expected
