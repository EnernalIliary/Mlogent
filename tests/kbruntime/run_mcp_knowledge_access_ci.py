"""Run the C1 regressions and preserve a failure summary in GitHub Checks."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

test = Path(__file__).with_name("test_mcp_knowledge_access.py")
result = subprocess.run(
    [sys.executable, str(test)], capture_output=True, text=True,
    encoding="utf-8", errors="replace",
)
sys.stdout.write(result.stdout)
sys.stderr.write(result.stderr)
if result.returncode:
    tail = " | ".join((result.stdout + "\n" + result.stderr).splitlines()[-80:])
    tail = tail.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    sys.stdout.write("::error::C1 failure details: " + tail + "\n")
    sys.stdout.flush()
raise SystemExit(result.returncode)
