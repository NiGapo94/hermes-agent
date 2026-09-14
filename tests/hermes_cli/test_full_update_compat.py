"""Full-update compatibility: local goal sentinel semantics and VPS API boundaries."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.goals import GoalManager, GoalState, parse_goal_max_turns


@pytest.mark.parametrize("value", [None, False, True, 0, "0", -1, "invalid", float("inf")])
def test_invalid_goal_config_keeps_historical_safe_default(value):
    assert parse_goal_max_turns(value) == 20


@pytest.mark.parametrize("value", ["unlimited", " INFINITE ", "inf", "none", "∞"])
def test_explicit_unlimited_goal_config(value):
    assert parse_goal_max_turns(value) is None


def test_goal_state_null_survives_but_missing_budget_stays_bounded():
    assert GoalState.from_json('{"goal":"old unlimited", "max_turns":null}').max_turns is None
    assert GoalState.from_json('{"goal":"legacy bounded"}').max_turns == 20
    assert GoalState.from_json(GoalState("unlimited", max_turns=None).to_json()).max_turns is None


def test_unlimited_goal_gate_failure_does_not_compare_none(monkeypatch):
    import hermes_cli.goals as goals
    monkeypatch.setattr(goals, "load_goal", lambda _: None)
    monkeypatch.setattr(goals, "save_goal", lambda *args: None)
    manager = GoalManager("compat", default_max_turns=None)
    manager.set("ship")
    manager.state.turns_used = 100
    monkeypatch.setattr(manager, "_check_gates", lambda: {
        "status": "active", "should_continue": True, "reason": "test failed",
    })
    decision = manager.evaluate_after_turn("progress")
    assert decision["should_continue"] is True
    assert manager.state.status == "active"


def test_all_goal_entrypoints_share_unlimited_parser(monkeypatch):
    import hermes_cli.goals as goals
    import hermes_cli.config as config
    from hermes_cli.cli_loops_mixin import CLILoopsMixin
    from gateway.run_goals import GatewayGoalsMixin
    from tui_gateway import server, prompt_turn
    monkeypatch.setattr(goals, "load_goal", lambda _: GoalState("ship", max_turns=None))
    monkeypatch.setattr(config, "load_config", lambda: {"goals": {"max_turns": "unlimited"}})
    cli = object.__new__(CLILoopsMixin)
    cli.session_id = "compat"
    assert cli._get_goal_manager().default_max_turns is None
    gateway = object.__new__(GatewayGoalsMixin)
    gateway.config = {"goals": {"max_turns": "unlimited"}}
    assert gateway._goal_max_turns_from_config() is None
    monkeypatch.setattr(server, "_load_cfg", lambda: {"goals": {"max_turns": "unlimited"}})
    # prompt_turn helpers are rebound to the server namespace at install;
    # exercise that real entrypoint, not the unbound source-module function.
    assert server._active_goal_manager({"session_key": "compat"}).default_max_turns is None


def test_dainxforge_routes_mounted_once_before_spa():
    from hermes_cli import web_server as ws, web_server_dainxforge as local
    local_paths = [route.path for route in local.router.routes]
    for path in local_paths:
        assert sum(getattr(route, "path", None) == path for route in ws.app.routes) == 1
    assert "/api/dainxforge-service-bridge/download-link" in local_paths
    assert "/api/workspace/sync/snapshot" in local_paths
    assert "/api/processes/{session_id}/kill" in local_paths
    assert any(getattr(route, "path", None) == "/api/git/status" for route in ws.app.routes)


def test_vps_host_requires_auth_and_rejects_suffix_attack(monkeypatch):
    from fastapi.testclient import TestClient
    from hermes_cli import web_server as ws
    monkeypatch.setenv("HERMES_DASHBOARD_PUBLIC_URL", "https://hermes.dainxforge.com")
    state = ws.app.state
    monkeypatch.setattr(state, "bound_host", "127.0.0.1", raising=False)
    monkeypatch.setattr(state, "bound_port", 9119, raising=False)
    monkeypatch.setattr(state, "trusted_public_hosts", ws._dashboard_public_hosts(), raising=False)
    monkeypatch.setattr(state, "auth_required", ws.should_require_dashboard_auth("127.0.0.1"), raising=False)
    assert state.auth_required is True
    client = TestClient(ws.app, base_url="https://hermes.dainxforge.com")
    status = client.get("/api/status")
    assert status.status_code == 200
    assert status.json()["auth_required"] is True
    assert client.get("/api/status", headers={"Host": "hermes.dainxforge.com.evil.test"}).status_code == 400
    for path in ("/api/processes", "/api/workspace/sync/snapshot", "/api/dainxforge-service-bridge/download-link/defaults"):
        assert client.get(path).status_code == 401
    assert client.post("/api/dainxforge-service-bridge/download-link", json={}).status_code == 401


def test_bridge_download_proxy_keeps_token_server_side(monkeypatch):
    from hermes_cli import web_server_dainxforge as local
    token = "test-only-operator-token"
    monkeypatch.setenv("DAINXFORGE_SERVICE_BRIDGE_RELAY_TOKEN", token)
    monkeypatch.setenv("DAINXFORGE_SERVICE_BRIDGE_RELAY_URL", "http://127.0.0.1:8720")
    assert token not in json.dumps(local._service_bridge_download_defaults())
    seen = []
    class Reply:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit): return b'{"download_url":"https://bridge.example/download/one-use"}'
    def request(req, timeout):
        seen.append(req)
        return Reply()
    monkeypatch.setattr(local.urllib.request, "urlopen", request)
    result = local._post_service_bridge_download_link(local.ServiceBridgeDownloadLinkRequest(minutes=999))
    assert result["minutes"] == 60
    assert token not in json.dumps(result)
    assert seen[0].get_header("Authorization") == f"Bearer {token}"
    assert json.loads(seen[0].data)["minutes"] == 60
    with pytest.raises(local.HTTPException) as exc:
        local._post_service_bridge_download_link(local.ServiceBridgeDownloadLinkRequest(relay_url="https://untrusted.example"))
    assert exc.value.status_code == 400
    assert len(seen) == 1
