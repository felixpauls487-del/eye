# Contributing

A good first issue includes one public URL or a short synthetic fixture, the exact command, the expected passage and the observed output. Remove personal information, API keys and private URLs.

```sh
git clone https://github.com/felixpauls487-del/eye.git
cd eye
uv venv
uv pip install -e ".[dev]"
uv run --no-project python -m pytest -q
uv run --no-project ruff check .
uv run --no-project ruff format --check .
```

Test new parsers and providers with synthetic inputs and mocked network responses. The first tokenizer load downloads its vocabulary. Keep live provider tests separate. Measure changes to ranking with `python examples/benchmark.py` in the environment where eye is installed.

## Native wheels

The default wheel is portable. To build with Rust, use a native Rust toolchain and a regular wheel install. The crate uses only the standard library. Cargo runs offline and no Python development headers are needed.

```sh
cargo test --locked --offline --manifest-path native/Cargo.toml
EYE_BUILD_RUST=1 python -m pip wheel --no-deps -w dist .
# Install the resulting platform wheel in a clean test environment.
eye --version
python -m pytest -q
EYE_PURE_PYTHON=1 python -m pytest -q
python examples/native_benchmark.py
```

In PowerShell set `$env:EYE_BUILD_RUST = "1"` before building. An Intel Mac also builds the wheel for Apple Silicon with `EYE_RUST_TARGET=aarch64-apple-darwin`, after `rustup target add aarch64-apple-darwin`. The releases use that, because GitHub often has no free Mac with Apple Silicon. When one is free, the workflow `Apple Silicon` tests the wheel after a green run on main. The optional library has two versioned C functions. Both accept borrowed byte buffers, write into caller-owned storage and return a length or a negative error. Keep the Python implementation as the reference when changing their semantics. The comparison test requires the Rust wheel and is skipped in portable mode.

## Windows builds

On a push to main with a commit subject starting with `Release v`, or on a manual run on main, the test workflow builds both Windows executables from the tested Windows wheel. A clean Python 3.11 environment runs `python tools/windows_bundle.py eye` with PyInstaller and the standard package, then `python tools/windows_bundle.py eye-full` with the OCR and rendering extras installed. The workflow produces artifacts for verification. Publishing a release is a separate step.

Report security issues privately to the maintainer. Please avoid including real credentials in examples.
