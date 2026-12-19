# Development

## Setup and checks

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Python 3.12 is required. Ruff is configured with line length 100, target version
`py312`, and lint rules `E`, `F`, `I`, `UP`, and `B`.

## Tests

The test suite uses a scripted fake client for most cases and an in-process mini
IMAP server with the real `IMAPClient` to exercise `LIST`, `LSUB`,
`LIST-EXTENDED`, `STATUS`, and modified UTF-7 folder names end to end. No network
access or real credentials are used by the tests.

Test files live in `tests/`:

```text
tests/conftest.py        shared fixtures, including the fake client
tests/test_cli.py        argument parsing, password handling, connections, commands
tests/test_discovery.py  listing, namespaces, status collection, warnings
tests/test_integration.py  end-to-end discovery against the in-process IMAP server
tests/test_render.py     tree rendering, escaping, sorting, collisions
tests/test_roles.py      special-use roles and name inference
```

## Source layout

```text
src/imap_map/__init__.py   package version
src/imap_map/__main__.py   `python -m imap_map` entry point
src/imap_map/cli.py        argument parsing, password handling, TLS connection
src/imap_map/discovery.py  read-only folder discovery and status collection
src/imap_map/roles.py      special-use roles and English name inference
src/imap_map/models.py     dataclasses and JSON shape
src/imap_map/render.py     terminal tree rendering and safe text escaping
```

The console script entry point is `imap-map = imap_map.cli:main`, defined in
`pyproject.toml`.
