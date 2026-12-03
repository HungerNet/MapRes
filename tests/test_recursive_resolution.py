import re

import pytest

from mapres import MapResolver, datamap, maps
from mapres.evaluator import EvaluationError


@datamap.braces.config(recursive=True)
class ChainedConfig:
    first: str = '{{second}}'
    second: str = '{{third}}'
    third: str = 'resolved'


@datamap.braces.config(recursive=True)
class CyclicConfig:
    first: str = '{{second}}'
    second: str = '{{first}}'


def resolve(config, text):
    resolver = MapResolver()
    resolver.layers.add_layer(config())
    return resolver.res(text)


def test_recursive_config_resolves_chained_values():
    assert resolve(ChainedConfig, '{{first}}') == 'resolved'


def test_recursive_config_reports_cycles():
    with pytest.raises(EvaluationError, match='Cycle detected in recursive map resolution'):
        resolve(CyclicConfig, '{{first}}')


def test_recursive_config_does_not_reparse_time_tokens():
    resolver = MapResolver()
    resolver.layers.add_layer(maps.time('UTC'))
    resolver.layers.add_layer(ChainedConfig())

    assert re.fullmatch(r'\[\d{2}:\d{2}:\d{2}\]', resolver.res('[%hh%:%mm%:%ss%]'))


def test_cached_resolution_tracks_map_mutations():
    config = ChainedConfig()
    resolver = MapResolver(cache=True)
    resolver.layers.add_layer(config)

    assert resolver.res('{{third}}') == 'resolved'
    config.third = 'updated'
    assert resolver.res('{{third}}') == 'updated'


def test_cached_resolution_tracks_per_call_maps():
    resolver = MapResolver(cache=True)

    assert resolver.res('{{value}}', extra_maps={'value': 'first'}) == 'first'
    assert resolver.res('{{value}}', extra_maps={'value': 'second'}) == 'second'


def test_override_maps_fall_back_to_existing_layers():
    resolver = MapResolver()
    resolver.layers.add_layer({'name': 'base', 'region': 'north'})

    assert resolver.res('{{name}}', override_maps={'name': 'override'}) == 'override'
    assert resolver.res('{{region}}', override_maps={'name': 'override'}) == 'north'


def test_extra_maps_and_overrides_combine_with_expected_precedence():
    resolver = MapResolver()
    resolver.layers.add_layer({'value': 'base', 'base_only': 'base'}, priority=10)

    result = resolver.res(
        '{{value}}/{{base_only}}/{{extra_only}}',
        override_maps={'value': 'override'},
        extra_maps={'value': 'extra', 'extra_only': 'extra'},
    )

    assert result == 'override/base/extra'


def test_layer_stack_instantiates_datamap_classes():
    @datamap.braces
    class StaticConfig:
        value: str = 'from class'

    resolver = MapResolver()
    resolver.layers.add_layer(StaticConfig)

    assert resolver.res('{{value}}') == 'from class'