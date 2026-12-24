"""Minimal integration. Run with Python after installing eye."""

import json
import subprocess
import sys

result = subprocess.run(
    [
        sys.executable,
        "-m",
        "eye",
        "--open",
        "2",
        "--budget",
        "700",
        "--json",
        "--",
        "Python asyncio TaskGroup",
    ],
    encoding="utf-8",
    capture_output=True,
    check=False,
    timeout=90,
)
if result.returncode:
    raise SystemExit(result.stdout or result.stderr)

data = json.loads(result.stdout)
for warning in data["warnings"]:
    print(warning, file=sys.stderr)
print(data["text"], end="")
