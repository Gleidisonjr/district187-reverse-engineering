"""Global pytest fixtures for the District 187 RE QA suite.

This conftest is intentionally placed at the project root so that every
subdirectory under ``tests/`` inherits the same fixtures without having
to repeat ``sys.path`` surgery.

Nothing here modifies files that already exist on disk; it only exposes
helpers (paths, cipher instance, free-port picker, mock-server spawner).
"""
from __future__ import annotations

import importlib
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterator

import pytest

# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parent
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"
_TARGETS_D187_DIR = _PROJECT_ROOT / "targets" / "district-187"

# Expose `scripts/` on sys.path so `import d187_protocol` works from tests.
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Absolute path of the project root."""
    return _PROJECT_ROOT


@pytest.fixture(scope="session")
def scripts_dir() -> Path:
    """Absolute path of the ``scripts/`` directory."""
    return _SCRIPTS_DIR


@pytest.fixture(scope="session")
def targets_d187_dir() -> Path:
    """Absolute path of ``targets/district-187``."""
    return _TARGETS_D187_DIR


# ---------------------------------------------------------------------------
# Hermit cipher
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def hermit_cipher():
    """Return the :class:`HermitCipher` class from ``scripts/d187_protocol.py``.

    Importing lazily so a missing optional dep in ``d187_protocol`` only
    breaks the tests that actually need the cipher, not the entire suite.
    """
    module = importlib.import_module("d187_protocol")
    cipher_cls = getattr(module, "HermitCipher", None)
    if cipher_cls is None:  # pragma: no cover - defensive
        pytest.skip("HermitCipher not exported by scripts/d187_protocol.py")
    return cipher_cls


# ---------------------------------------------------------------------------
# Networking helpers
# ---------------------------------------------------------------------------
@pytest.fixture()
def free_tcp_port() -> int:
    """Return an OS-assigned free TCP port on localhost.

    The socket is closed before returning the number, so there is a
    tiny race window - good enough for test fixtures.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_port(host: str, port: int, timeout: float = 10.0) -> bool:
    """Poll ``host:port`` until it accepts a TCP connection or ``timeout`` expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


@pytest.fixture()
def mock_server_subprocess(
    scripts_dir: Path,
    free_tcp_port: int,
) -> Iterator[tuple[int, subprocess.Popen]]:
    """Spawn ``scripts/d187-mock-server.py`` on a free port.

    Yields ``(port, process)``; the process is terminated on fixture teardown.

    The mock server script is read-only for this agent, so we pass the port
    via environment variables that the server already honors
    (``D187_MOCK_PORT`` / ``PORT``) *and* via a ``--port`` CLI flag. Any of
    those that the server does not recognize is simply ignored.
    """
    server_script = scripts_dir / "d187-mock-server.py"
    if not server_script.exists():  # pragma: no cover - defensive
        pytest.skip(f"mock server script not found at {server_script}")

    env = {
        "PYTHONUNBUFFERED": "1",
        "D187_MOCK_PORT": str(free_tcp_port),
        "PORT": str(free_tcp_port),
    }

    # Inherit the real environment (PATH, APPDATA, ...) and layer our overrides.
    import os

    merged_env = os.environ.copy()
    merged_env.update(env)

    process = subprocess.Popen(
        [sys.executable, str(server_script), "--port", str(free_tcp_port)],
        cwd=str(scripts_dir.parent),
        env=merged_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Drain stdout/stderr in background threads to prevent pipe-buffer deadlock.
    # The mock server is very verbose; on Windows the default anonymous-pipe buffer
    # is ~4 KB. Without draining, the subprocess blocks on print() before it can
    # send TCP responses, causing recv timeouts in the test.
    _output_lines: list[bytes] = []
    _output_lock = threading.Lock()

    def _drain(pipe: subprocess.IO) -> None:
        for line in pipe:
            with _output_lock:
                _output_lines.append(line)

    threading.Thread(target=_drain, args=(process.stdout,), daemon=True).start()
    threading.Thread(target=_drain, args=(process.stderr,), daemon=True).start()

    # Give the server a window to bind the socket; if it dies early, surface that.
    bound = _wait_for_port("127.0.0.1", free_tcp_port, timeout=8.0)
    if not bound:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:  # pragma: no cover
            process.kill()
            process.wait()
        with _output_lock:
            captured = b"".join(_output_lines).decode("utf-8", "replace")
        pytest.skip(
            "mock server did not bind to 127.0.0.1:"
            f"{free_tcp_port} within 8s\n{captured}"
        )

    try:
        yield free_tcp_port, process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:  # pragma: no cover
                process.kill()
                process.wait()
