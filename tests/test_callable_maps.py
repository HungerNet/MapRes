import pytest

from mapres import MapResolver, datamap, maps
from mapres.exceptions import MissingKeyError


@datamap.braces.callable(namespace='strings')
class StringFunctions:
    def upper(self, value):
        return value.upper()


@datamap.colons.callable(namespace='strings')
class ColonStringFunctions:
    def upper(self, value):
        return value.upper()


def test_callable_map_resolves_namespaced_and_short_calls():
    resolver = MapResolver()
    resolver.layers.add_layer([
        {'server': {'id': 'smp'}},
        StringFunctions(),
    ])

    assert resolver.res('{{strings.upper(server.id)}}') == 'SMP'
    assert resolver.res('{{upper(server.id)}}') == 'SMP'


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