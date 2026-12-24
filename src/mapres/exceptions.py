from typing import Optional


class MapResError(Exception):
    pass

class MissingKeyError(MapResError):
    def __init__(self, key: str, token: Optional[str] = None):
        super().__init__(f"Missing key {key!r}")
        self.key = key
        self.token = token or key


class ConfigValidationError(MapResError):
    def __init__(self, path, expected, actual, reason=None):
        if reason:
            message = f'Invalid configuration at {path!r}: {reason}'
        else:
            message = (
                f'Invalid configuration at {path!r}: expected {expected}, '
                f'got {actual!r} ({type(actual).__name__})'
            )
        super().__init__(message)
        self.path = path
        self.expected = expected
        self.actual = actual


class ConfigChangedError(MapResError):
    '''The config file was changed by somebody else since it was read.'''
    def __init__(self, path):
        super().__init__(
            f'{path!r} was changed since it was read, and saving would undo that. Use reload() '
            'to read it again without your changes, or save(overwrite=True) to replace it'
        )
        self.path = path
