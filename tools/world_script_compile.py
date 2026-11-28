#!/usr/bin/env python3
"""Compatibility entry point for the Mlogent-Ops script compiler."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPS_ROOT = Path(os.environ.get("MLOGENT_OPS_ROOT", ROOT.parent / "Mlogent-Ops"))
if str(OPS_ROOT) not in sys.path:
    sys.path.insert(0, str(OPS_ROOT))

try:
    from mlogent_ops.world_script_compile import main
except ImportError as exc:
    raise SystemExit(
        "Mlogent-Ops script compiler is unavailable. Install Mlogent-Ops or set "
        "MLOGENT_OPS_ROOT to its checkout."
    ) from exc


if __name__ == "__main__":
    raise SystemExit(main())
