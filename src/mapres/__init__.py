from importlib.metadata import version as _pkg_version, PackageNotFoundError
from types import SimpleNamespace

# Package version
try:
    __version__ = _pkg_version('mapres')
except PackageNotFoundError:
    __version__ = '0.0.0'

from .resolver import MapResolver, res, rprint, setGlobalMaps
from .datamap import DataMap, datamap, syntax
from .layers import Layer, LayerStack
from .configloader import loadConfig
from .exceptions import ConfigValidationError

# maps
from .maps.color import ColorMap, ascii_colors, mc_colors, strip_colors
from .maps.math import MathMap, math
from .maps.strings import StringMap, strings
from .maps.time import TimeMap, time

# namespaces
maps = SimpleNamespace(
    # color
    ColorMap = ColorMap,
    ascii_colors = ascii_colors,
    mc_colors = mc_colors,
    strip_colors = strip_colors,

    # strings
    StringMap = StringMap,
    strings = strings,

    # math
    MathMap = MathMap,
    math = math,

    # time
    TimeMap = TimeMap,
    time = time,
)

utils = SimpleNamespace(
    rprint = rprint,
)

__all__ = [
    # core modules
    'MapResolver',
    'res',
    'DataMap',
    'datamap',
    'syntax',
    'Layer',
    'LayerStack',
    'setGlobalMaps',
    'loadConfig',
    'ConfigValidationError',

    # utils
    'rprint',

    # maps
    'ColorMap',
    'ascii_colors',
    'mc_colors',
    'strip_colors',
    'StringMap',
    'strings',
    'MathMap',
    'math',
    'TimeMap',
    'time',

    # namespaces
    'maps',
    'utils',
]