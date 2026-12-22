'''
Runs the code in README.md and docs/, so it stays correct:

- "Complete program" of a tutorial runs as a script and must print the output shown
  under "What you will build";
- every other Python block runs in page order, and results written as comments
  (`resolver.res('{{x}}')   # 'value'`, `# raises SomeError`) are checked.

A block captioned with a file name (`config.yaml`:) is written to that file first.
'''
import ast
import builtins
import contextlib
import io
import os
import pathlib
import re
import subprocess
import sys
import types

import pytest

import mapres.resolver

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = [ROOT / 'README.md', *sorted((ROOT / 'docs').rglob('*.md'))]
TUTORIALS = [page for page in PAGES if re.match(r'\d\d-', page.name)]
BLOCK = re.compile(r'(?:^`([\w./-]+)`:\n\n)?^```(\w+)\n(.*?)^```$', re.M | re.S)
TIME = re.compile(r'\d\d:\d\d:\d\d')


def name(page):
    return page.relative_to(ROOT).as_posix()


def section(text, heading):
    match = re.search(rf'^## {heading}\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    return match.group(1) if match else ''


def write_files(blocks):
    for filename, _, code in blocks:
        if filename:
            path = pathlib.Path(filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code, encoding='utf-8')


@pytest.mark.parametrize('page', TUTORIALS, ids=name)
def test_complete_program(page, tmp_path, monkeypatch):
    text = page.read_text(encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    blocks = BLOCK.findall(section(text, 'Complete program'))
    write_files(blocks)
    program = [code for _, language, code in blocks if language == 'python'][-1]
    pathlib.Path('program.py').write_text(program, encoding='utf-8')

    env = dict(os.environ, PYTHONUTF8='1')
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(ROOT / 'src'), env.get('PYTHONPATH')]))
    result = subprocess.run(
        [sys.executable, 'program.py'], capture_output=True, encoding='utf-8', env=env, timeout=60
    )
    assert result.returncode == 0, result.stderr

    shown = next(code for _, language, code in BLOCK.findall(section(text, 'What you will build')) if language == 'text')
    assert TIME.sub('TIME', result.stdout) == TIME.sub('TIME', shown)


def check(statement, comment, code, namespace):
    '''Run one statement and compare it with the result in its comment.'''
    if comment.startswith('raises '):
        error = re.match(r'raises (\w+)', comment).group(1)
        with pytest.raises(Exception) as caught:
            exec(code, namespace)
        assert error in [cls.__name__ for cls in type(caught.value).__mro__], caught.value
        return

    if not isinstance(statement, ast.Expr):
        exec(code, namespace)
        return

    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        value = eval(compile(ast.Expression(statement.value), '<docs>', 'eval'), namespace)
    if getattr(statement.value, 'func', None) is not None and ast.unparse(statement.value.func) in ('print', 'rprint'):
        if comment:
            assert output.getvalue().rstrip('\n') == comment
        return
    try:
        expected = ast.literal_eval(comment)
    except (SyntaxError, ValueError):
        return
    assert value == expected, ast.unparse(statement)


@pytest.mark.parametrize('page', PAGES, ids=name)
def test_snippets(page, tmp_path, monkeypatch):
    text = page.read_text(encoding='utf-8')
    text = text.replace(section(text, 'Complete program') or '\0', '')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('mapres.resolver._DEFAULT_RESOLVER', mapres.resolver.MapResolver())
    module = types.ModuleType('docs_page')
    module.__file__ = str(tmp_path / 'docs_page.py')
    monkeypatch.setitem(sys.modules, 'docs_page', module)
    module.__dict__['__builtins__'] = builtins

    for block in BLOCK.findall(text):
        write_files([block])
        if block[1] != 'python':
            continue
        lines = block[2].splitlines()
        for statement in ast.parse(block[2]).body:
            last = lines[statement.end_lineno - 1].encode()[statement.end_col_offset:].decode()
            comment = last.strip().lstrip('#').strip()
            code = compile(ast.Module([statement], []), f'{name(page)}', 'exec')
            check(statement, comment, code, module.__dict__)


@pytest.mark.parametrize('page', PAGES, ids=name)
def test_links(page):
    text = page.read_text(encoding='utf-8')
    for link in re.findall(r'\]\(([^)\s]+)\)', text):
        if link.startswith('http'):
            continue
        path, _, anchor = link.partition('#')
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), link
        if anchor:
            headings = re.findall(r'^#+ (.+)$', target.read_text(encoding='utf-8'), re.M)
            slugs = [re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-') for heading in headings]
            assert anchor in slugs, link


def test_tutorials_follow_one_format():
    previous = None
    for page in sorted(TUTORIALS, key=lambda page: page.name):
        text = page.read_text(encoding='utf-8')
        number = page.name[:2]
        assert text.startswith(f'# {number} · '), page
        headings = re.findall(r'^## (.+)$', text, re.M)
        assert headings[0] == 'What you will build', page
        assert [h for h in headings if h in ('Complete program', 'How it works')] == ['Complete program', 'How it works'], page
        assert int(number) == (int(previous) + 1 if previous else 1)
        previous = number
