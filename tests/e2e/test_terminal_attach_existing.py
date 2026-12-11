"""Existing-only terminal attach across the public route, runner and real tmux.

These tests use private temporary sockets and a local Python echo process. They
need tmux but never contact a provider or operate on an existing user session.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import socket
import sys
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from omnigent.inner.terminal import TerminalInstance
from omnigent.runner import create_runner_app
from omnigent.runtime import _globals
from omnigent.server.routes.terminal_attach import create_terminal_attach_router
from omnigent.terminals import TerminalRegistry
from tests.runner.helpers import NullServerClient

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux not installed")


@contextlib.asynccontextmanager
async def _serve(app: FastAPI) -> AsyncIterator[str]:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, lifespan="off", log_level="error", ws="websockets")
    )
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                    raise AssertionError("test server exited before startup")
                await asyncio.sleep(0.01)
        yield f"ws://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(task, timeout=10)
        finally:
            listener.close()


@contextlib.asynccontextmanager
async def _terminal(*, deferred: bool) -> AsyncIterator[TerminalInstance]:
    # Keep the Unix socket path under platform length limits.
    with tempfile.TemporaryDirectory(prefix="og-existing-") as directory:
        private_dir = Path(directory)
        instance = TerminalInstance(
            name="echo",
            session_key="main",
            socket_path=private_dir / "tmux.sock",
            private_dir=private_dir,
            command=sys.executable,
            args=[
                "-u",
                "-c",
                "from pathlib import Path\n"
                "import sys\n"
                "Path('started').write_text('yes')\n"
                "print('READY', flush=True)\n"
                "for line in sys.stdin:\n"
                "    print('RESULT:' + line.strip()[::-1], flush=True)\n",
            ],
            inherit_env=False,
            env={"PATH": os.defpath, "TERM": "xterm-256color"},
            tmux_start_on_attach=deferred,
        )
        try:
            await instance.launch()
            yield instance
        finally:
            await instance.close()


@contextlib.asynccontextmanager
async def _stack(
    instance: TerminalInstance, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[tuple[str, TerminalRegistry]]:
    registry = TerminalRegistry()
    registry._by_conversation["conv_existing_test"] = {("echo", "main"): instance}
    runner = create_runner_app(
        terminal_registry=registry,
        server_client=NullServerClient(),  # type: ignore[arg-type]
    )
    server = FastAPI()
    server.include_router(create_terminal_attach_router(), prefix="/v1")
    async with _serve(runner) as runner_url, _serve(server) as server_url:
        monkeypatch.setattr(
            _globals, "_runner_ws_factory", lambda path: connect(runner_url + path)
        )
        yield (
            server_url + "/v1/sessions/conv_existing_test/resources/terminals/terminal_echo_main",
            registry,
        )


async def _receive_until(ws: ClientConnection, marker: bytes) -> bytes:
    output = bytearray()
    async with asyncio.timeout(10):
        while marker not in output:
            frame = await ws.recv()
            if isinstance(frame, bytes):
                output.extend(frame)
            assert len(output) < 1024 * 1024, "unexpected output flood from echo terminal"
    return bytes(output)


async def test_existing_terminal_output_and_input_through_server_and_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read and then type into the same live pane without replacing it."""
    async with (
        _terminal(deferred=False) as instance,
        _stack(instance, monkeypatch) as (
            base_url,
            registry,
        ),
    ):
        async with connect(base_url + "/attach-existing?read_only=true") as ws:
            assert b"READY" in await _receive_until(ws, b"READY")
        async with connect(base_url + "/attach-existing?read_only=false") as ws:
            await _receive_until(ws, b"READY")
            await ws.send(b"existing-contract\n")
            assert b"RESULT:tcartnoc-gnitsixe" in await _receive_until(
                ws, b"RESULT:tcartnoc-gnitsixe"
            )
        assert registry.get("conv_existing_test", "echo", "main") is instance
        assert await instance.is_alive()


async def test_existing_attach_cannot_start_deferred_process_but_ui_attach_can(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject the hook before attachment, then prove the old UI path still starts it."""
    async with (
        _terminal(deferred=True) as instance,
        _stack(instance, monkeypatch) as (
            base_url,
            registry,
        ),
    ):
        started = instance.private_dir / "started"
        assert not started.exists()
        for read_only in ("true", "false"):
            async with connect(base_url + f"/attach-existing?read_only={read_only}") as ws:
                with pytest.raises(ConnectionClosed) as closed:
                    await ws.recv()
            assert closed.value.rcvd is not None
            assert closed.value.rcvd.code == 4404
            assert not started.exists()
        assert registry.get("conv_existing_test", "echo", "main") is instance

        async with connect(base_url + "/attach?read_only=false") as ws:
            await _receive_until(ws, b"READY")
        assert started.read_text() == "yes"
