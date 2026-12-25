"""Build platform wheels on request, with no Rust requirement for portable installs."""

import os
import platform
import subprocess
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class NativeWheel(BuildHookInterface):
    def initialize(self, version, build_data):
        if os.environ.get("EYE_BUILD_RUST") != "1":
            return
        if version == "editable":
            raise ValueError("Use a regular wheel for EYE_BUILD_RUST=1")
        env = os.environ.copy()
        tag = sysconfig.get_platform().replace("-", "_").replace(".", "_")
        if sys.platform == "darwin":
            env["MACOSX_DEPLOYMENT_TARGET"] = "11.0"
            tag = f"macosx_11_0_{platform.machine()}"
        suffix = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
        prefix = "" if sys.platform == "win32" else "lib"
        self.target = TemporaryDirectory()
        subprocess.run(
            [
                "cargo",
                "build",
                "--release",
                "--locked",
                "--offline",
                "--manifest-path",
                "native/Cargo.toml",
                "--target-dir",
                self.target.name,
            ],
            cwd=self.root,
            env=env,
            check=True,
        )
        lib = Path(self.target.name) / "release" / f"{prefix}eye_core{suffix}"
        build_data["force_include"][str(lib)] = f"eye/_eye{suffix}"
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{tag}"

    def finalize(self, version, build_data, artifact_path):
        if hasattr(self, "target"):
            self.target.cleanup()
