import subprocess
from pathlib import Path

from hermes_cli import web_server


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _init_repo(repo: Path, tracked_files: int = 1) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    for index in range(tracked_files):
        (repo / f"tracked-{index}.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")


def test_workspace_git_changes_expands_untracked_directories(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "new-root.txt").write_text("root\n", encoding="utf-8")
    (tmp_path / "newdir").mkdir()
    (tmp_path / "newdir" / "child.txt").write_text("child\n", encoding="utf-8")

    result = web_server._workspace_git_changes(str(tmp_path), max_files=10)

    files = {item["path"]: item for item in result["files"]}
    assert result["ok"] is True
    assert files["new-root.txt"]["status"] == "untracked"
    assert files["new-root.txt"]["added"] == 1
    assert files["newdir/child.txt"]["status"] == "untracked"
    assert files["newdir/child.txt"]["added"] == 1
    assert "newdir/" not in files


def test_workspace_git_changes_does_not_starve_new_files_when_capped(tmp_path):
    _init_repo(tmp_path, tracked_files=4)
    for index in range(4):
        (tmp_path / f"tracked-{index}.txt").write_text("base\nmodified\n", encoding="utf-8")
    (tmp_path / "aaa-new.txt").write_text("new\n", encoding="utf-8")
    (tmp_path / "zzz-new.txt").write_text("new\n", encoding="utf-8")

    result = web_server._workspace_git_changes(str(tmp_path), max_files=2)

    paths = [item["path"] for item in result["files"]]
    assert paths == ["aaa-new.txt", "zzz-new.txt"]
    assert all(item["status"] == "untracked" for item in result["files"])
    assert result["totals"]["untracked"] == 2
    assert result["truncated"] is True


def test_workspace_git_history_working_tree_includes_new_files(tmp_path, monkeypatch):
    _init_repo(tmp_path)
    (tmp_path / "newdir").mkdir()
    (tmp_path / "newdir" / "child.txt").write_text("child\n", encoding="utf-8")
    monkeypatch.setattr(web_server, "_workspace_git_allowed_roots", lambda: [tmp_path])

    result = web_server._workspace_git_commit_history(str(tmp_path), max_commits=1, max_files=10)

    working_files = {item["path"]: item for item in result["working"]["files"]}
    assert result["ok"] is True
    assert working_files["newdir/child.txt"]["status"] == "untracked"
    assert working_files["newdir/child.txt"]["added"] == 1
