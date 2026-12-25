"""CheckML: evaluate existing machine-learning models with recorded diagnostics."""
from ._version import __version__

__all__ = ["checkml", "CheckML", "__version__"]


def __getattr__(name):
    if name in {"checkml", "CheckML"}:
        from ._workflow import checkml
        return checkml
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
