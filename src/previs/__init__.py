"""Previs Director AI: screenplay -> storyboard/animatic agent pipeline."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("previs-director-ai")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.1.0"

__all__ = ["__version__"]
