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


@datamap.hash_tags.callable(namespace='strings')
class HashTagStringFunctions:
    def upper(self, value):
        return value.upper()


@datamap.at_tags
class AtTagMap:
    server: str = 'SMP'


@datamap.hash_tags
class HashTagMap:
    server: str = 'Creative'


@datamap.at_tags.dynamic
class AtTagDynamicMap:
    value: str = None

    @property
    def providers(self):
        return {'value': lambda: 'dynamic-at'}


@datamap.hash_tags.dynamic
class HashTagDynamicMap:
    value: str = None

    @property
    def providers(self):
        return {'value': lambda: 'dynamic-hash'}


def test_callable_map_resolves_namespaced_and_short_calls():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'server': {'id': 'smp'}},
        StringFunctions(),
    ])

    assert resolver.res('{{strings.upper(server.id)}}') == 'SMP'
    assert resolver.res('{{upper(server.id)}}') == 'SMP'


def test_at_and_hash_tags_resolve_static_and_dynamic_maps():
    resolver = MapResolver()
    resolver.layers.add_layer([
        AtTagMap(),
        HashTagMap(),
        AtTagDynamicMap(),
        HashTagDynamicMap(),
    ])

    assert resolver.res('@server@|#server#|@value@|#value#') == 'SMP|Creative|dynamic-at|dynamic-hash'


def test_at_and_hash_tags_support_escaping():
    resolver = MapResolver()

    assert resolver.res(r'\@literal\@|\#literal\#') == '@literal@|#literal#'


def test_at_and_hash_tags_support_callable_maps():
    resolver = MapResolver()
    resolver.layers.add_layer([
        AtTagStringFunctions(),
        HashTagStringFunctions(),
        {'value': 'mixed case'},
    ])

    assert resolver.res('@upper(value)@') == 'MIXED CASE'
    assert resolver.res('#upper(value)#') == 'MIXED CASE'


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


def test_callable_keywords_must_be_booleans():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    with pytest.raises(EvaluationError, match='must be a boolean literal'):
        resolver.res('{{round(1.01, 1, trim_zeros=yes)}}')


def test_round_does_not_accept_alias_keywords():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.math)

    with pytest.raises(EvaluationError, match="unexpected keyword"):
        resolver.res('{{round(1.01, 1, skip_trailing=True)}}')