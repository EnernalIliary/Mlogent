#!/usr/bin/env python3
"""Compatibility entry point for the single Knowledge Runtime implementation.

The implementation lives in ``tools/kb.py``. This path remains supported for
older scripts that imported or executed ``knowledge/tools/kb.py``.
"""
from __future__ import annotations

import sys
import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS = REPO_ROOT / "tools"
if str(TOOLS) in sys.path:
    sys.path.remove(str(TOOLS))
sys.path.insert(0, str(TOOLS))

_CORE_NAME = "_mlogent_knowledge_kb_core"
_core = sys.modules.get(_CORE_NAME)
_loaded_kb = sys.modules.get("kb")
if (_core is None and _loaded_kb is not None
        and Path(getattr(_loaded_kb, "__file__", "")).resolve() == (TOOLS / "kb.py").resolve()):
    _core = _loaded_kb
if _core is None:
    _spec = importlib.util.spec_from_file_location(_CORE_NAME, TOOLS / "kb.py")
    if _spec is None or _spec.loader is None:
        raise ImportError("cannot load the canonical tools/kb.py implementation")
    _core = importlib.util.module_from_spec(_spec)
    sys.modules[_CORE_NAME] = _core
    _spec.loader.exec_module(_core)


def __getattr__(name: str):
    return getattr(_core, name)


def __dir__():
    return sorted(set(globals()) | set(dir(_core)))


if __name__ == "__main__":
    raise SystemExit(_core.main())
