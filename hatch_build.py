"""Build platform wheels on request, with no Rust requirement for portable installs."""

import os
import platform
import subprocess
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

# What an Intel Mac can build for another Mac, and the platform in the name of that wheel.
TARGETS = {"aarch64-apple-darwin": "macosx_11_0_arm64"}


class NativeWheel(BuildHookInterface):
    def initialize(self, version, build_data):
        if os.environ.get("EYE_BUILD_RUST") != "1":
            return
        if version == "editable":
            raise ValueError("Use a regular wheel for EYE_BUILD_RUST=1")
        triple = os.environ.get("EYE_RUST_TARGET", "")
        if triple and (sys.platform != "darwin" or triple not in TARGETS):
            raise ValueError("EYE_RUST_TARGET needs a Mac and one of: " + ", ".join(TARGETS))
        env = os.environ.copy()
        tag = sysconfig.get_platform().replace("-", "_").replace(".", "_")
        if sys.platform == "darwin":
            env["MACOSX_DEPLOYMENT_TARGET"] = "11.0"
            tag = TARGETS.get(triple) or f"macosx_11_0_{platform.machine()}"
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
                *(["--target", triple] if triple else []),
            ],
            cwd=self.root,
            env=env,
            check=True,
        )
        lib = Path(self.target.name) / triple / "release" / f"{prefix}eye_core{suffix}"
        build_data["force_include"][str(lib)] = f"eye/_eye{suffix}"
        # These notices ship with rustc itself, even in the minimal toolchain.
        root = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
        docs = Path(root) / "share" / "doc" / "rust"
        for name in ("COPYRIGHT-library.html", "licenses/MIT.txt", "licenses/Apache-2.0.txt"):
            source = docs / name
            if not source.is_file():
                raise FileNotFoundError(f"Missing Rust standard library notice: {source}")
            build_data["force_include"][str(source)] = f"eye/licenses/rust/{source.name}"
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{tag}"

    def finalize(self, version, build_data, artifact_path):
        if hasattr(self, "target"):
            self.target.cleanup()
