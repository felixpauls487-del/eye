"""Show one changed line without touching your real snapshot directory."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as root:
    path = Path(root) / "pricing.txt"
    env = dict(os.environ, EYE_STATE_DIR=root)
    notes = "".join(
        f"Release notes for build {i}. This section remains unchanged.\n" for i in range(1, 41)
    )
    for value in (50, 100, 100):
        path.write_text(notes + f"The default limit is {value}.\n", encoding="utf-8")
        subprocess.run(
            [sys.executable, "-m", "eye", "--file", str(path), "--changes", "--stats", "-b", "65"],
            env=env,
            check=True,
        )
