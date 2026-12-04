"""Run the repository gate and surface its failure tail in GitHub Checks."""
from __future__ import annotations

import subprocess
import sys


result = subprocess.run(
    [sys.executable, "gate.py"], capture_output=True, text=True,
    encoding="utf-8", errors="replace",
)
sys.stdout.write(result.stdout)
sys.stderr.write(result.stderr)
if result.returncode:
    tail = " | ".join((result.stdout + "\n" + result.stderr).splitlines()[-80:])
    tail = tail.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    sys.stdout.write("::error::Repository gate failure details: " + tail + "\n")
    sys.stdout.flush()
raise SystemExit(result.returncode)
