"""Regression from upstream bed4abd106: versionless pushes during didChange.

Use the real subprocess protocol, holding the send await open until the
reader has dispatched the reply.  No scheduling sleeps or real toolchain.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from agent.lsp.client import LSPClient

MOCK_SERVER = str(Path(__file__).parent / "_mock_lsp_server.py")


@pytest.mark.asyncio
@pytest.mark.parametrize("sync_kind", [1, 2], ids=["full", "incremental"])
async def test_versionless_push_read_during_didchange_send_is_fresh(
    tmp_path, monkeypatch, sync_kind
):
    src = tmp_path / "x.py"
    src.write_text("bad\n", encoding="utf-8")
    client = LSPClient(
        server_id="mock-versionless",
        workspace_root=str(tmp_path),
        command=[sys.executable, MOCK_SERVER],
        cwd=str(tmp_path),
        env={"MOCK_LSP_SCRIPT": "versionless"},
    )
    await client.start()
    try:
        first = await client.open_file(str(src), language_id="python")
        assert await client.wait_for_diagnostics(str(src), first, timeout=5)
        assert client.diagnostics_for(str(src), fresh_only=True)
        client._sync_kind = sync_kind
        received = asyncio.Event()
        real_handler = client._notification_handlers["textDocument/publishDiagnostics"]

        def record_reply(params):
            real_handler(params)
            received.set()

        monkeypatch.setitem(
            client._notification_handlers, "textDocument/publishDiagnostics", record_reply
        )
        real_send = client._send_notification

        async def send_and_let_reply_land(method, params):
            if method == "textDocument/didChange":
                received.clear()
                change = params["contentChanges"][0]
                assert change["text"] == "clean\nsecond line\n"
                if sync_kind == 2:
                    # The range must still describe the OLD text.
                    assert change["range"] == {
                        "start": {"line": 0, "character": 0},
                        "end": {"line": 1, "character": 0},
                    }
                else:
                    assert "range" not in change
            await real_send(method, params)
            if method == "textDocument/didChange":
                await asyncio.wait_for(received.wait(), timeout=5)

        monkeypatch.setattr(client, "_send_notification", send_and_let_reply_land)
        src.write_text("clean\nsecond line\n", encoding="utf-8")
        version = await client.open_file(str(src), language_id="python")
        assert version == first + 1
        assert await client.wait_for_diagnostics(str(src), version, timeout=2)
        assert client.diagnostics_for(str(src), fresh_only=True) == []
    finally:
        await client.shutdown()
