"""noticewise: help people understand official letters and act on them before the deadline."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("noticewise")
except PackageNotFoundError:  # pragma: no cover - only when running from an uninstalled tree
    __version__ = "0.0.0+unknown"

__all__ = ["__version__"]
