from typing import Optional


class MapResError(Exception):
    pass

class MissingKeyError(MapResError):
    def __init__(self, key: str, token: Optional[str] = None):
        super().__init__(f"Missing key {key!r}")
        self.key = key
        self.token = token or key


def _type_name(value):
    # numbers and texts read from YAML have types of their own
    return next(
        cls.__name__ for cls in type(value).__mro__ if not cls.__module__.startswith('ruamel')
    )


class ConfigError(MapResError):
    '''Base class of everything that can be wrong with a config file.'''


class ConfigValidationError(ConfigError):
    '''
    Values of a config are missing or wrong.

    path, expected, actual: of the first problem
    file, line: where it is, if known
    problems: every problem, each as an error of its own
    '''
    def __init__(self, path, expected, actual, reason=None, file=None, line=None):
        super().__init__(path, expected, actual, reason, file, line)
        self.path = path
        self.expected = expected
        self.actual = actual
        self.reason = reason
        self.file = file
        self.line = line
        self.problems = (self,)

    @classmethod
    def combine(cls, problems, file=None):
        '''One error for one or more problems.'''
        problems = tuple(sorted(
            problems, key=lambda problem: (problem.line is None, problem.line or 0)
        ))
        first = problems[0]
        if len(problems) == 1:
            return first
        error = cls(first.path, first.expected, first.actual, first.reason, file or first.file, first.line)
        error.problems = problems
        return error

    @property
    def detail(self):
        return self.reason or f'expected {self.expected}, got {self.actual!r} ({_type_name(self.actual)})'

    def __str__(self):
        if len(self.problems) == 1:
            place = ''
            if self.file:
                place = f' ({self.file}, line {self.line})' if self.line else f' ({self.file})'
            return f'Invalid configuration at {self.path!r}: {self.detail}{place}'
        labels = [f'line {problem.line}' if problem.line else '' for problem in self.problems]
        width = max(map(len, labels)) + 2 if any(labels) else 0
        return '\n'.join([
            f'{self.file or "The configuration"} has {len(self.problems)} problems:',
            *(
                f'  {label:<{width}}{problem.path}: {problem.detail}'
                for label, problem in zip(labels, self.problems)
            ),
        ])


class ConfigSyntaxError(ConfigError):
    '''A config file is not valid YAML, or not UTF-8.'''
    def __init__(self, file, reason, line=None):
        super().__init__(file, reason, line)
        self.file = file
        self.reason = reason
        self.line = line

    def __str__(self):
        place = f'{self.file}, line {self.line}' if self.line else self.file
        return f'{place}: {self.reason}'


class ConfigChangedError(ConfigError):
    '''The config file was changed by somebody else since it was read.'''
    def __init__(self, path):
        super().__init__(path)
        self.path = path

    def __str__(self):
        return (
            f'{self.path!r} was changed since it was read, and saving would undo that. Use reload() '
            'to read it again without your changes, or save(overwrite=True) to replace it'
        )


class ConfigWarning(UserWarning):
    '''A config works, but something in it is probably a mistake.'''
