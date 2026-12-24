import pytest

from mapres import MapResolver, TemplateProblem, datamap, lazy, maps


@datamap.braces(recursive=True)
class Messages:
    hello: str = 'Hi {{player}}'
    loop: str = 'a {{other}}'
    other: str = '{{loop}}'
    name: str = 'x'


@datamap.braces.callable(namespace='own')
class Own:
    def explode(self):
        raise AssertionError('check() must not call functions')

    @lazy(handles_missing=True)
    def maybe(self, value):
        return value

    @lazy
    def needs(self, value):
        return value


@pytest.fixture
def resolver():
    resolver = MapResolver(syntaxes='braces')
    resolver.layers.add_layer([maps.logic, maps.strings, maps.math, Messages, Own])
    return resolver


VALUES = {'tps': 1, 'user': {'name': 'Alex', 'nothing': None}, 'colors': {'red': 1}, 'pick': 'red'}


@pytest.mark.parametrize('text', [
    'plain', '{{name}} {{user.name}} {{user.nothing}}', "{{if(ge(tps, 18), 'a', upper(name))}}", '{{own.explode()}}',
    "{{default(nme, 'x')}}", '{{exists(nobody)}}', '{{maybe(nobody)}}', '{{colors(red)}}', '{{colors({{pick}})}}',
    "{{upper('a {{name}}')}}", '{{round(tps, digits=1)}}', r'\{{nobody}}',
])
def test_valid_templates(resolver, text):
    assert resolver.check(text, **VALUES) == []


@pytest.mark.parametrize('text, message', [
    ('{{nmae}}', "unknown key 'nmae', did you mean 'name'?"),
    ('{{user.nmae}}', "unknown key 'user.nmae', did you mean 'user.name'?"),
    ('{{zzz}}', "unknown key 'zzz'"),
    ('{{hello}}', "unknown key 'player'"),
    ('{{uper(name)}}', "unknown function 'uper', did you mean 'upper'?"),
    ('{{strings.uper(name)}}', "unknown function 'strings.uper', did you mean 'strings.upper'?"),
    ("{{default(uper(nobody), 'x')}}", "unknown function 'uper', did you mean 'upper'?"),
    ("{{if(ge(tps, 18), 'a', nobody)}}", "unknown key 'nobody'"),
    ('{{needs(nobody)}}', "unknown key 'nobody'"),
    ("{{upper('a {{nobody}}')}}", "unknown key 'nobody'"),
    ('{{colors(redd)}}', "unknown key 'redd' in 'colors', did you mean 'red'?"),
    ('{{round(1, 2, 3, 4)}}', 'round(): too many positional arguments'),
    ('{{upper()}}', "upper(): missing a required argument: 'value'"),
    ("{{round(1, digts=3)}}", "round(): got an unexpected keyword argument 'digts'"),
    ('{{upper(a,,b)}}', 'Callable arguments cannot be empty'),
    ('{{upper(1 + 1)}}', "Callable argument '1 + 1' must be a string/number literal, map key/path or call"),
])
def test_problems(resolver, text, message):
    assert resolver.check(f'ok {text}', **VALUES) == [TemplateProblem(text, message)]


def test_every_problem_is_found_once(resolver):
    problems = resolver.check('{{a}} {{upper(b)}} {{a}} {{add(c, d)}}')
    assert [problem.message for problem in problems] == [f'unknown key {name!r}' for name in ('a', 'b', 'c', 'd')]
    assert str(problems[0]) == "{{a}}: unknown key 'a'"


def test_values_that_need_each_other(resolver):
    problem, = resolver.check('{{loop}}')
    assert problem.token == '{{loop}}'
    assert 'needs its own value' in problem.message


def test_maps_for_one_call(resolver):
    assert resolver.check('{{extra}}', extra_maps={'extra': 1}) == []
    assert resolver.check('{{extra}}') != []
