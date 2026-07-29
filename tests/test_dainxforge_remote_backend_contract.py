from hermes_cli import web_server


DAINXFORGE_REMOTE_REQUIRED_ROUTES = {
    "/api/workspace/git/sync/status",
    "/api/workspace/git/sync/push",
    "/api/workspace/git/changes",
    "/api/workspace/git/history",
    "/api/workspace/sync/snapshot",
    "/api/dainxforge-service-bridge/download-link/defaults",
    "/api/dainxforge-service-bridge/download-link",
    "/api/processes",
    "/api/processes/{session_id}/poll",
    "/api/processes/{session_id}/log",
    "/api/processes/{session_id}/write",
    "/api/processes/{session_id}/submit",
    "/api/processes/{session_id}/close",
    "/api/processes/{session_id}/kill",
}


def test_dainxforge_remote_required_workspace_routes_are_registered():
    routes = {getattr(route, "path", None) for route in web_server.app.routes}
    missing = sorted(DAINXFORGE_REMOTE_REQUIRED_ROUTES - routes)
    assert missing == []
