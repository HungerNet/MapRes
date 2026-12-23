import copy
import pickle
from decimal import Decimal
from threading import Thread

from mapres import MapResolver, datamap, loadConfig, maps
from mapres.cache import LRUCache


@datamap.braces
class Base:
    name: str = 'base'

    class server:
        id = 'smp'
        port: int = 25565

    def describe(self):
        return f'map {self.name}'


@datamap.braces
class Child(Base):
    extra: str = 'extra'

    def as_map(self):
        return {**super().as_map(), 'described': self.describe()}


def test_datamaps_keep_their_base_classes_and_super():
    assert Child().as_map() == {
        'name': 'base', 'extra': 'extra', 'described': 'map base',
        'server': {'id': 'smp', 'port': 25565},
    }


def test_nested_class_attributes_resolve():
    resolver = MapResolver()
    resolver.layers.add_layer(Base)
    assert resolver.res('{{server.id}}:{{server.port}}') == 'smp:25565'


def test_positional_arguments_reach_fields():
    assert Base('custom').name == 'custom'


def test_datamaps_can_be_copied_and_pickled():
    original = Base(name='custom')

    assert vars(original) == {'name': 'custom'}
    assert copy.copy(original).name == 'custom'
    assert copy.deepcopy(original).name == 'custom'
    assert pickle.loads(pickle.dumps(original)).name == 'custom'


def test_every_decorator_form_accepts_options():
    @datamap.config(recursive=True)
    class Config:
        value: str = 'v'

    @datamap.callable(namespace='tools')
    class Tools:
        def hello(self):
            return 'hello'

    class Plain:
        value: str = 'v'

    assert (Config.__mode__, Config.__recursive__) == ('config', True)
    assert (Tools.__mode__, Tools.__namespace__) == ('callable', 'tools')
    assert datamap.braces(Plain, recursive=True).__recursive__ is True


def test_callable_maps_expose_only_methods_of_callable_maps():
    class Client:
        def shutdown(self):
            return 'stopped'

    @datamap.braces.callable
    class Extended(type(maps.strings), Client):
        def shout(self, value):
            return self.upper(value) + '!'

    resolver = MapResolver()
    resolver.layers.add_layer([Extended(), {'word': 'hi'}])

    assert resolver.res('{{shout(word)}} {{upper(word)}}') == 'HI! HI'
    assert resolver.res('{{shutdown(word)}}', shutdown={'word': 'not called'}) == 'not called'


def test_cache_never_returns_another_calls_result():
    @datamap.braces.callable
    class First:
        def f(self):
            return 'first'

    @datamap.braces.callable
    class Second:
        def f(self):
            return 'second'

    resolver = MapResolver(cache=True)
    assert resolver.res('{{n}}', n=Decimal(1)) == '1'
    assert resolver.res('{{n}}', n=Decimal(2)) == '2'
    assert resolver.res('{{f()}}', extra_maps=First()) == 'first'
    assert resolver.res('{{f()}}', extra_maps=Second()) == 'second'


def test_cache_evicts_the_least_recently_used_entry():
    cache = LRUCache(2)
    cache.set('a', 1)
    cache.set('b', 2)
    cache.get('a')
    cache.set('c', 3)
    assert (cache.get('a'), cache.get('b'), cache.get('c')) == (1, None, 3)

    cache.set('c', 4)
    assert (cache.get('a'), cache.get('c')) == (1, 4)


def test_zero_size_cache_stores_nothing():
    assert MapResolver(cache=True, cache_size=0).res('{{a}}', a=1) == '1'


def test_named_time_zones_are_available():
    assert str(maps.time('America/New_York').TZ) == 'America/New_York'


def test_private_names_and_config_fallbacks_are_not_keys(tmp_path):
    @datamap.braces
    class Links:
        class support:
            email = 'help@example.com'
            _token = 'secret'

        class _internal:
            key = 'secret'

    assert Links().as_map() == {'support': {'email': 'help@example.com'}}

    @datamap.braces.config
    class Config:
        slots: int = 'server.slots'

        class fallbacks:
            slots = 20

    config = loadConfig(Config, runtime_path=str(tmp_path / 'config.yaml'))
    assert config.slots == 20
    assert 'fallbacks' not in config.as_map()


def test_cache_can_be_shared_between_threads():
    cache = LRUCache(4)
    errors = []

    def work(offset):
        try:
            for index in range(20_000):
                cache.set((index + offset) % 7, index)
                cache.get(index % 7)
        except Exception as error:
            errors.append(error)

    threads = [Thread(target=work, args=(offset,)) for offset in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(cache.data) == 4


def test_resolver_with_a_cache_can_be_copied():
    resolver = MapResolver(cache=True)
    resolver.res('a')
    for copied in (copy.deepcopy(resolver.cache), pickle.loads(pickle.dumps(resolver.cache))):
        assert copied.data == resolver.cache.data
        copied.set('b', 1)
        assert copied.get('b') == 1
        assert resolver.cache.get('b') is None
