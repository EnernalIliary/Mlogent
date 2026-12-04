"""Shared parsing for the Knowledge Runtime retrieval mode setting."""
from __future__ import annotations

import os

SUPPORTED_MODES = ("hybrid", "dense", "sparse")


def configured_mode() -> str | None:
    """Return the explicitly configured mode, or None when KB_MODE is unset."""
    if "KB_MODE" not in os.environ:
        return None
    mode = os.environ["KB_MODE"].strip().lower()
    if mode not in SUPPORTED_MODES:
        choices = ", ".join(SUPPORTED_MODES)
        raise ValueError(f"invalid KB_MODE {os.environ['KB_MODE']!r}; expected one of: {choices}")
    return mode
