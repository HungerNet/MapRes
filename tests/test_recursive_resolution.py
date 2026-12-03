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