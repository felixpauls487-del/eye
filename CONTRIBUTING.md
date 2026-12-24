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

To build a Windows x64 executable, install the project and PyInstaller in a clean Python 3.11 environment and run the following from the repository root.

```sh
python -m PyInstaller --onefile --name eye --copy-metadata eye-web-cli --hidden-import tiktoken_ext.openai_public --collect-data eye examples/launch.py
```

Report security issues privately to the maintainer. Please avoid including real credentials in examples.
