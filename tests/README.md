# District 187 RE - Test Suite

Professional QA foundation for the District 187 reverse engineering project.

## Layout

```
tests/
├── unit/          # Pure, in-process, no I/O. Hermit cipher, packet builders, parsers.
├── integration/   # Multiple modules, maybe subprocesses, no live game.
├── protocol/      # Byte-exact Hermit / LithTech opcode & struct layout tests.
├── capture/       # PCAP / live traffic replay against decoders.
└── e2e/           # Full stack: mock server + smoke client + autotest harness.
```

Each subdirectory gets its own `conftest.py` (added by later agents) that scopes
fixtures further. The **root** `conftest.py` exposes the shared fixtures listed
below.

## Shared fixtures (from root `conftest.py`)

| Fixture                  | Scope    | What it gives you                                                     |
| ------------------------ | -------- | --------------------------------------------------------------------- |
| `project_root`           | session  | `Path` of the repo root                                               |
| `scripts_dir`            | session  | `Path` of `scripts/`                                                  |
| `targets_d187_dir`       | session  | `Path` of `targets/district-187`                                      |
| `hermit_cipher`          | session  | `HermitCipher` **class** from `scripts/d187_protocol.py`              |
| `free_tcp_port`          | function | an OS-assigned free TCP port on `127.0.0.1`                           |
| `mock_server_subprocess` | function | `(port, subprocess.Popen)` for `scripts/d187-mock-server.py`          |

`scripts/` is already on `sys.path`, so inside tests you can simply:

```python
import d187_protocol
```

## Markers

Registered in `pyproject.toml` / `pytest.ini`:

- `unit` - fast, isolated
- `integration` - cross-module / subprocess, still local
- `e2e` - full stack, slow
- `protocol` - wire-protocol byte-level checks
- `capture` - PCAP / live-capture replay
- `slow` - anything that should be excluded from the default run

`--strict-markers` is on, so unknown markers fail the run.

## Running

```bash
# Default: everything except slow / e2e
make test

# Everything
make test-all

# Per bucket
make test-unit
make test-integration
make test-protocol
make test-capture
make test-e2e

# Coverage HTML report in htmlcov/
make coverage

# Lint & type-check
make lint
make typecheck
```

Raw pytest works too:

```bash
pytest -m "unit"                # just unit
pytest -m "not slow and not e2e"  # default
pytest tests/protocol -v        # one directory
pytest -k hermit_cipher         # by keyword
pytest -n auto                  # parallel (pytest-xdist)
```

## Writing a new test

```python
# tests/unit/test_example.py
import pytest

@pytest.mark.unit
def test_hermit_round_trip(hermit_cipher):
    cipher = hermit_cipher(key=0x0F)
    payload = b"\x11\x01\x11\x00"       # SA_JoyGameLogin opcode LE
    assert cipher.decrypt(cipher.encrypt(payload)) == payload
```

```python
# tests/integration/test_mock_server_boot.py
import socket
import pytest

@pytest.mark.integration
def test_mock_server_accepts_tcp(mock_server_subprocess):
    port, _proc = mock_server_subprocess
    with socket.create_connection(("127.0.0.1", port), timeout=2.0) as s:
        assert s.getpeername() == ("127.0.0.1", port)
```

## Conventions

- One behavior per test, descriptive name: `test_<subject>_<condition>_<expected>`.
- Prefer the shared fixtures over constructing paths / sockets by hand.
- If a test needs a specific capture file, put it under `tests/capture/fixtures/`.
- Never modify tracked game binaries, SWFs, DLLs, or the C++ server host from a test.
- Tests must be deterministic. Seed any RNG explicitly.
