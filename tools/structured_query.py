"""Compatibility import for the Git-owned structured knowledge query core."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_core_path = Path(__file__).resolve().parents[1] / "knowledge" / "tools" / "structured_query.py"
_spec = importlib.util.spec_from_file_location("knowledge_structured_query_core", _core_path)
if _spec is None or _spec.loader is None:
    raise ImportError(f"cannot load structured knowledge query core at {_core_path}")
_core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_core)

lookup = _core.lookup
__all__ = ["lookup"]
