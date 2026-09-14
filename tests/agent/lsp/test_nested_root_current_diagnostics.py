"""Regression from upstream bed4abd106: look up the resolved project root.

The older checkout keys all clients by (server_id, resolved_root), without
upstream's newer multi-root helper. Exercise actual TypeScript resolution
and the service's rolling delta baseline with a subprocess mock server.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

from agent.lsp import manager, servers

MOCK_SERVER = str(Path(__file__).parent / "_mock_lsp_server.py")


@pytest.fixture
def nested_service(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    nested = repo / "package"
    nested.mkdir()
    (nested / "package.json").write_text("{}", encoding="utf-8")
    src = nested / "x.ts"
    src.write_text("const x = 1;\n", encoding="utf-8")
    monkeypatch.chdir(repo)

    original = next(s for s in servers.SERVERS if s.server_id == "typescript")
    assert original.resolve_root(str(src), str(repo)) == str(nested)

    def spawn(root, ctx):
        return servers.SpawnSpec(
            command=[sys.executable, MOCK_SERVER], workspace_root=root, cwd=root,
            env={"MOCK_LSP_SCRIPT": "errors"}, initialization_options={},
        )

    # This mock publishes one definitive push, not tsserver's initial seed.
    mocked = dataclasses.replace(original, build_spawn=spawn, seed_first_push=False)
    monkeypatch.setattr(
        servers, "SERVERS", [mocked if s is original else s for s in servers.SERVERS]
    )
    svc = manager.LSPService(
        enabled=True, wait_mode="document", wait_timeout=5, install_strategy="manual"
    )
    try:
        yield svc, src
    finally:
        svc.shutdown()


def test_nested_client_is_found_by_current_lookup(nested_service):
    svc, src = nested_service
    svc.snapshot_baseline(str(src))
    live = svc.get_diagnostics_sync(str(src), delta=False)
    assert live
    assert svc._loop.run(svc._current_diags_async(str(src)), timeout=5) == live


def test_nested_client_rolls_delta_baseline_forward(nested_service):
    svc, src = nested_service
    # With no explicit snapshot, the first call must seed the rolling baseline.
    first = svc.get_diagnostics_sync(str(src))
    assert first
    assert svc.get_diagnostics_sync(str(src)) == []


def test_current_lookup_respects_excluded_root(nested_service, monkeypatch):
    svc, src = nested_service
    assert svc.get_diagnostics_sync(str(src), delta=False)
    original = servers.find_server_for_file(str(src))
    assert original is not None
    excluded = dataclasses.replace(original, resolve_root=lambda fp, ws: None)
    monkeypatch.setattr(
        servers, "SERVERS", [excluded if s is original else s for s in servers.SERVERS]
    )
    assert svc._loop.run(svc._current_diags_async(str(src)), timeout=5) == []
