from datetime import date, datetime, timedelta, timezone

import pytest

from mapres import MapResError, MapResolver, maps


@pytest.fixture
def resolver():
    resolver = MapResolver(syntaxes='braces')
    resolver.layers.add_layer([maps.strings, maps.math, maps.dates(timezone.utc)])
    return resolver


@pytest.mark.parametrize('call, expected', [
    ('add(0.1, 0.2)', '0.3'),
    ('add(1, 2, 3)', '6'),
    ('add(100, 200)', '300'),
    ('add(12345678901234567890123456789, 0.1)', '12345678901234567890123456789.1'),
    ('sub(1, 3)', '-2'),
    ('sub(1.50, 1.5)', '0'),
    ('mul(1.5, 2)', '3'),
    ('mul(99999999999999999999, 99999999999999999999)', '9999999999999999999800000000000000000001'),
    ('mul(-1, 0)', '0'),
    ('div(10, 4)', '2.5'),
    ('round(div(1, 3), 2)', '0.33'),
    ('percent(3, 7)', '43'),
    ('percent(3, 8, 1)', '37.5'),
    ("replace('a b c', ' ', '_')", 'a_b_c'),
    ("replace('abc', 'b')", 'ac'),
    ('join(items)', 'a, 1'),
    ("join(items, ' | ')", 'a | 1'),
    ('length(items)', '2'),
    ("length('abc')", '3'),
    ("truncate('Hello world', 8)", 'Hello w…'),
    ("truncate('Hello world', 7)", 'Hello…'),
    ("truncate('Hello', 5)", 'Hello'),
    ("truncate('Hello', 2, '...')", '..'),
    ("pad('a', 3)", 'a  '),
    ("pad(7, 3, 'right', '0')", '007'),
    ("pad('a', 5, align='center', fill='{')", '{{a{{'),
    ("plural(1, 'player')", 'player'),
    ("plural(2, 'player')", 'players'),
    ("plural(0, 'child', 'children')", 'children'),
    ('duration(11520)', '3h 12m'),
    ('duration(90061, 4)', '1d 1h 1m 1s'),
    ('duration(90061, units=1)', '1d'),
    ('duration(86460)', '1d'),
    ("duration('59.9')", '59s'),
    ('duration(0)', '0s'),
    ('duration(-0.5)', '0s'),
    ('duration(-90)', '-1m 30s'),
    ('duration(delta)', '5h 3m'),
    ('date(0)', '1970-01-01'),
    ("date('2026-01-31T18:00:00Z', '%d.%m.%Y %H:%M')", '31.01.2026 18:00'),
    ("date('2026-01-31T18:00:00+02:00', '%H:%M')", '16:00'),
    ("date('1767225600')", '2026-01-01'),
    ("date(day, '%d/%m')", '02/01'),
    ("date(moment, '%H:%M')", '03:04'),
])
def test_functions(resolver, call, expected):
    values = {
        'items': ['a', 1], 'delta': timedelta(hours=5, minutes=3),
        'day': date(2026, 1, 2), 'moment': datetime(2026, 1, 2, 3, 4),
    }
    assert resolver.res('{{' + call + '}}', **values) == expected


@pytest.mark.parametrize('call, message', [
    ('div(1, 0)', 'divide by zero'),
    ('percent(1, 0)', 'percent of zero'),
    ('add(1)', 'at least two'),
    ("add(1, 'x')", 'add'),
    ('mul(1e9999, 1e9999)', 'out of range'),
    ("replace('a', '', 'x')", 'text to look for'),
    ('join(5)', 'needs a list'),
    ("truncate('a', -1)", 'length must be between'),
    ("pad('a', 99999)", 'width must be between'),
    ("pad('a', 5, 'top')", 'left, right or center'),
    ("pad('a', 5, 'left', 'ab')", 'one character'),
    ("date('yesterday')", 'is not a date'),
    ('date(1e300)', 'date'),
    ('duration(5, 0)', 'at least 1'),
])
def test_function_errors(resolver, call, message):
    with pytest.raises(MapResError, match=message):
        resolver.res('{{' + call + '}}')


def test_templates_cannot_build_huge_texts(resolver):
    call = 'x'
    for _ in range(6):
        call = f"replace({call}, 'a', x)"
    with pytest.raises(MapResError, match='too long'):
        resolver.res('{{' + call + '}}', x='a' * 60)
