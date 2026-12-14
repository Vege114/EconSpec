"""Bundled example and proof sources for checkout and installed layouts."""

from pathlib import Path


def bundled_dir(name: str) -> Path:
    base = Path(__file__).resolve().parent
    return base / name if (base / name).is_dir() else base.parent / name
