import pytest

from mapres import MapResolver, datamap, maps
from mapres.evaluator import EvaluationError
from mapres.exceptions import MissingKeyError


@datamap.braces.callable(namespace='strings')
class StringFunctions:
    def upper(self, value):
        return value.upper()


@datamap.colons.callable(namespace='strings')
class ColonStringFunctions:
    def upper(self, value):
        return value.upper()


@datamap.at_tags.callable(namespace='strings')
class AtTagStringFunctions:
    def upper(self, value):
        return value.upper()


@datamap.at_tags
class AtTagMap:
    server: str = 'SMP'


@datamap.at_tags.dynamic
class AtTagDynamicMap:
    value: str = None

    @property
    def providers(self):
        return {'value': lambda: 'dynamic-at'}


def test_callable_map_resolves_namespaced_and_short_calls():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'server': {'id': 'smp'}},
        StringFunctions(),
    ])

    assert resolver.res('{{strings.upper(server.id)}}') == 'SMP'
    assert resolver.res('{{upper(server.id)}}') == 'SMP'


def test_at_tags_resolve_static_and_dynamic_maps():
    resolver = MapResolver()
    resolver.layers.add_layer([
        AtTagMap(),
        AtTagDynamicMap(),
    ])

    assert resolver.res('@server@|@value@') == 'SMP|dynamic-at'


def test_at_tags_support_escaping():
    resolver = MapResolver()

    assert resolver.res(r'\@literal\@') == '@literal@'


def test_at_tags_support_callable_maps():
    resolver = MapResolver()
    resolver.layers.add_layer([
        AtTagStringFunctions(),
        {'value': 'mixed case'},
    ])

    assert resolver.res('@upper(value)@') == 'MIXED CASE'


def test_callable_map_supports_other_delimiter_syntaxes():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'server': {'id': 'smp'}},
        ColonStringFunctions(),
    ])

    assert resolver.res(':strings.upper(server.id):') == 'SMP'


def test_callable_map_reports_missing_argument():
    resolver = MapResolver()
    resolver.layers.add_layer(StringFunctions())

    with pytest.raises(MissingKeyError, match='missing'):
        resolver.res('{{strings.upper(missing)}}')


def test_callable_map_does_not_expose_inherited_methods():
    resolver = MapResolver()
    resolver.layers.add_layer(StringFunctions())

    with pytest.raises(MissingKeyError):
        resolver.res('{{strings.updateKey(value)}}')


def test_builtin_string_map_transforms_any_resolved_string():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'server': {'id': ' smp '}, 'name': 'hUNGER SMP'},
        maps.strings,
    ])

    result = resolver.res(
        '{{strings.upper(server.id)}}|{{lower(server.id)}}|'
        '{{strings.title(name)}}|{{capitalize(name)}}|{{trim(server.id)}}'
    )

    assert result == ' SMP | smp |Hunger Smp|Hunger smp|smp'


def test_string_map_accepts_quoted_literals_with_punctuation():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.strings)

    assert resolver.res("{{strings.upper('text, with ) punctuation')}}") == 'TEXT, WITH ) PUNCTUATION'


def test_nested_paren_dollar_calls_resolve_inner_first():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'offset': -2.5},
        maps.math,
    ])

    assert resolver.res('$(round($(abs(offset)), 1))') == '2.5'
    assert resolver.res('$(math.round($(math.abs(offset)), 2))') == '2.50'
    assert resolver.res('$(round($(abs(offset)), 0))') == '3'


def test_nested_calls_preserve_quoted_commas():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.strings)

    assert resolver.res("$(upper('text, with comma'))") == 'TEXT, WITH COMMA'


def test_nested_calls_report_missing_inner_keys():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    with pytest.raises(MissingKeyError, match='missing'):
        resolver.res('$(round($(abs(missing)), 2))')


def test_nested_calls_accept_mixed_arguments():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'value': 4.25629},
        maps.math,
    ])

    assert resolver.res('$(round($(abs(value)), 1))') == '4.3'


def test_builtin_math_map_accepts_labeled_paren_dollar_calls():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'value': '4.25629', 'negative': -2.5},
        maps.math,
    ])

    assert resolver.res('$(math.round(value, 2))') == '4.26'
    assert resolver.res('$(round(value, 0))') == '4'
    assert resolver.res('$(round(4.25629, 2))') == '4.26'


def test_builtin_math_map_accepts_literals_and_numeric_map_values():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'value': '4.25629', 'negative': -2.5},
        maps.math,
    ])

    assert resolver.res('{{math.round(value, 2)}}') == '4.26'
    assert resolver.res('{{round(value, 0)}}') == '4'
    assert resolver.res('{{round(4.25629, 2)}}') == '4.26'
    assert resolver.res('{{math.round(2.5)}}') == '3'
    assert resolver.res('{{math.round(negative)}}') == '-3'


def test_builtin_math_map_exposes_selected_operations():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    result = resolver.res(
        '{{math.abs(-3)}}|{{math.floor(3.9)}}|{{ceil(-3.1)}}|'
        '{{math.min(4, 2, 8)}}|{{max(4.25, 4.5)}}'
    )

    assert result == '3|3|-3|2|4.5'


def test_builtin_math_map_rejects_non_numeric_values():
    resolver = MapResolver()
    resolver.layers.add_layer([{'value': 'four'}, maps.math])

    with pytest.raises(EvaluationError, match='not a valid number'):
        resolver.res('{{math.round(value, 2)}}')


def test_builtin_math_round_can_trim_trailing_zeroes():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    assert resolver.res('{{round(1.01, 1, trim_zeros=True)}}') == '1'
    assert resolver.res('{{round(1.26, 1, trim_zeros=True)}}') == '1.3'
    assert resolver.res('{{round(1.01, 1, True)}}') == '1'
    assert resolver.res('{{round(1.01, 1, False)}}') == '1.0'
    assert resolver.res('$(round(1.01, 1, trim_zeros=True))') == '1'
    assert resolver.res('{{round(1.01, 1, trim_zeros=False)}}') == '1.0'


def test_callable_keywords_accept_any_argument():
    resolver = MapResolver()
    resolver.layers.add_layer([{'places': 1}, maps.math])

    assert resolver.res('{{round(1.26, digits=1)}}') == '1.3'
    assert resolver.res('{{round(1.26, digits=places)}}') == '1.3'
    assert resolver.res('{{round(value=1.26, digits=abs(-1))}}') == '1.3'
    with pytest.raises(MissingKeyError, match='yes'):
        resolver.res('{{round(1.01, 1, trim_zeros=yes)}}')
    with pytest.raises(EvaluationError, match='given twice'):
        resolver.res('{{round(1.01, digits=1, digits=2)}}')


def test_round_does_not_accept_alias_keywords():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    with pytest.raises(EvaluationError, match="unexpected keyword"):
        resolver.res('{{round(1.01, 1, skip_trailing=True)}}')