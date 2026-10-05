"""Local VPS workspace/process and Service Bridge API compatibility routes.

Mounted behind the dashboard's shared Host/Origin/auth middleware, before the SPA.
These additions are intentionally separate from upstream dashboard router implementations.
"""
import asyncio
import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
import stat
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from hermes_cli.web_deps import late

router = APIRouter()
_log = logging.getLogger(__name__)

_RELEASE_ROOT = Path(
    os.environ.get(
        "DAINXFORGE_REMOTE_RELEASE_ROOT",
        str(Path.home() / ".hermes" / "dainxforge-remote" / "releases"),
    )
)
_RELEASE_CHANNELS = {"candidate", "stable"}


def _release_file(channel: str, file_name: str) -> Path:
    if channel not in _RELEASE_CHANNELS:
        raise HTTPException(status_code=404, detail="Unknown release channel")
    if Path(file_name).name != file_name:
        raise HTTPException(status_code=400, detail="Invalid release file")
    channel_root = (_RELEASE_ROOT / channel).resolve()
    path = (channel_root / file_name).resolve()
    if path != channel_root and channel_root not in path.parents:
        raise HTTPException(status_code=400, detail="Invalid release file")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Release file not found")
    return path


@router.get("/api/dainxforge-remote/updates/{channel}/latest.json")
async def update_manifest(channel: str):
    return FileResponse(_release_file(channel, "latest.json"), media_type="application/json")


@router.get("/downloads/dainxforge-remote/{channel}/{file_name}")
async def release_download(channel: str, file_name: str):
    path = _release_file(channel, file_name)
    media_type = "application/vnd.microsoft.portable-executable" if path.suffix.lower() == ".exe" else None
    return FileResponse(path, media_type=media_type, filename=path.name)

from tools.file_tools import get_read_block_error

_WORKSPACE_TEXT_PREVIEW_MAX_BYTES = 256 * 1024
_WORKSPACE_DATA_URL_MAX_BYTES = 5 * 1024 * 1024
_WORKSPACE_DIR_MAX_ENTRIES = 500
_WORKSPACE_GIT_MAX_FILES = 80
_WORKSPACE_GIT_MAX_DIFF_LINES = 260
_WORKSPACE_GIT_PREVIEW_MAX_BYTES = 128 * 1024
_WORKSPACE_SYNC_MAX_FILE_BYTES = 32 * 1024 * 1024
_WORKSPACE_SYNC_MAX_FILES = 10_000
_WORKSPACE_SYNC_MAX_BYTES = 160 * 1024 * 1024
_WORKSPACE_SYNC_GIT_LIST_TIMEOUT_SECONDS = 12
_WORKSPACE_SYNC_EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", ".next", ".turbo", "node_modules", "dist", "build", "coverage", ".venv", "venv", "target", "release"
}
_WORKSPACE_SYNC_EXCLUDED_FILES = {".env", ".npmrc", ".pypirc", "id_rsa", "id_ed25519"}
_WORKSPACE_HTML_EXTENSIONS = {".html", ".htm"}
_WORKSPACE_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico"}
_WORKSPACE_LANGUAGE_BY_EXT = {
    ".py": "python", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".jsx": "javascript",
    ".json": "json", ".md": "markdown", ".css": "css", ".html": "html", ".htm": "html",
    ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".sh": "shell", ".ps1": "powershell",
}
_DAINXFORGE_REMOTE_PROJECTS_ROOT = Path(os.getenv("DAINXFORGE_REMOTE_PROJECTS_ROOT", "/home/openclaw/workspace/projects"))


def _run_git_json(args: list[str], cwd: Path, timeout: int = 8) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _run_git_preview_text(args: list[str], cwd: Path, byte_limit: int = _WORKSPACE_GIT_PREVIEW_MAX_BYTES, timeout: int = 8) -> tuple[int, str, bool]:
    """Run git for UI previews while bounding captured stdout before decode."""
    import select
    import time

    proc = subprocess.Popen(
        ["git", *args],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdout is not None
    chunks: list[bytes] = []
    captured = 0
    truncated = False
    deadline = time.monotonic() + timeout
    fd = proc.stdout.fileno()
    try:
        while True:
            if captured >= byte_limit:
                truncated = True
                proc.kill()
                break
            if proc.poll() is not None:
                rest = proc.stdout.read(max(0, byte_limit - captured)) or b""
                if rest:
                    chunks.append(rest)
                    captured += len(rest)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                truncated = True
                proc.kill()
                break
            readable, _, _ = select.select([fd], [], [], min(0.25, remaining))
            if not readable:
                continue
            chunk = os.read(fd, min(8192, byte_limit - captured))
            if not chunk:
                break
            chunks.append(chunk)
            captured += len(chunk)
    finally:
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=0.5)
            truncated = True
    return proc.returncode if proc.returncode is not None else -1, b"".join(chunks).decode("utf-8", errors="replace"), truncated


def _workspace_git_allowed_roots() -> list[Path]:
    roots: list[Path] = []
    for candidate in (_DAINXFORGE_REMOTE_PROJECTS_ROOT, _resolve_workspace_cwd(None)):
        try:
            root = candidate.expanduser().resolve()
        except (OSError, RuntimeError):
            continue
        if root.is_dir() and root != Path(root.anchor) and root not in roots:
            roots.append(root)
        git_root = _workspace_git_root(str(root))
        if git_root:
            resolved_git = Path(git_root).resolve()
            if resolved_git != Path(resolved_git.anchor) and resolved_git not in roots:
                roots.append(resolved_git)
    return roots


def _resolve_workspace_git_cwd(cwd: str | None) -> Path:
    start = _resolve_workspace_cwd(cwd)
    allowed_roots = late("_workspace_git_allowed_roots")()
    if not any(_path_is_within(start, root) for root in allowed_roots):
        raise HTTPException(status_code=403, detail="Working directory outside workspace root")
    return start


def _resolve_workspace_sync_cwd(cwd: str | None) -> Path:
    start = _resolve_workspace_cwd(cwd)
    try:
        projects_root = _DAINXFORGE_REMOTE_PROJECTS_ROOT.expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail=f"Invalid DainXForge projects root: {exc}") from exc
    if start == projects_root or not _path_is_within(start, projects_root):
        raise HTTPException(status_code=403, detail="VPS local sync is limited to DainXForge project workspaces")
    if start == Path(start.anchor):
        raise HTTPException(status_code=403, detail="Refusing to snapshot filesystem root")
    return start


def _resolve_workspace_cwd(cwd: str | None) -> Path:
    raw = (cwd or os.getenv("TERMINAL_CWD") or os.getcwd()).strip()
    try:
        resolved = Path(raw).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid working directory: {exc}") from exc
    if not resolved.is_dir():
        raise HTTPException(status_code=400, detail="Working directory does not exist")
    return resolved


def _parse_porcelain_status(text: str) -> dict[str, dict[str, Any]]:
    statuses: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        if not line:
            continue
        code = line[:2]
        raw_path = line[3:] if len(line) > 3 else ""
        if " -> " in raw_path:
            previous, path = raw_path.split(" -> ", 1)
        else:
            path = raw_path
            previous = None
        if not path:
            continue
        marker = code.strip() or code
        if code == "??":
            kind = "untracked"
        elif "U" in code:
            kind = "conflict"
        elif "D" in code:
            kind = "deleted"
        elif "R" in code:
            kind = "renamed"
        elif "C" in code:
            kind = "copied"
        elif "A" in code:
            kind = "added"
        else:
            kind = "modified"
        statuses[path] = {"path": path, "previousPath": previous, "status": kind, "statusCode": marker}
    return statuses


def _parse_numstat(text: str) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added_raw, removed_raw, path = parts[0], parts[1], "\t".join(parts[2:])
        binary = added_raw == "-" or removed_raw == "-"
        added = 0 if binary else int(added_raw or 0)
        removed = 0 if binary else int(removed_raw or 0)
        stats[path] = {"path": path, "added": added, "removed": removed, "binary": binary}
    return stats


def _diff_preview(root: Path, path_text: str, line_limit: int) -> list[dict[str, Any]]:
    # The sidebar +/- counters come from numstat, so the opened preview must
    # prioritize changed rows over context. A wide unified context can spend the
    # entire bounded preview budget on unchanged lines, making a +70/-29 file
    # look like a one-line change. Use zero-context hunks for the Git overview.
    code, stdout, _truncated = _run_git_preview_text(["diff", "--unified=0", "--", path_text], root)
    if code != 0 or not stdout:
        return []
    preview = []
    for raw in stdout.splitlines()[:line_limit]:
        if raw.startswith("+++") or raw.startswith("---"):
            kind = "meta"
        elif raw.startswith("@@"):
            kind = "hunk"
        elif raw.startswith("+"):
            kind = "added"
        elif raw.startswith("-"):
            kind = "removed"
        else:
            kind = "context"
        preview.append({"type": kind, "text": raw})
    return preview


def _diff_lines_from_text(text: str, line_limit: int) -> list[dict[str, Any]]:
    preview = []
    for raw in text.splitlines()[:line_limit]:
        if raw.startswith("+++") or raw.startswith("---") or raw.startswith("diff --git") or raw.startswith("index ") or raw.startswith("new file") or raw.startswith("deleted file"):
            kind = "meta"
        elif raw.startswith("@@"):
            kind = "hunk"
        elif raw.startswith("+"):
            kind = "added"
        elif raw.startswith("-"):
            kind = "removed"
        else:
            kind = "context"
        preview.append({"type": kind, "text": raw})
    return preview


def _untracked_file_stat(root: Path, path_text: str) -> dict[str, Any]:
    target = (root / path_text).resolve()
    if not _path_is_within(target, root) or not target.is_file():
        return {"added": 0, "removed": 0, "binary": False}
    try:
        with target.open("rb") as handle:
            raw = handle.read(_WORKSPACE_TEXT_PREVIEW_MAX_BYTES + 1)
    except OSError:
        return {"added": 0, "removed": 0, "binary": False}
    binary = _looks_binary_bytes(raw)
    if binary:
        return {"added": 0, "removed": 0, "binary": True}
    text = raw[:_WORKSPACE_TEXT_PREVIEW_MAX_BYTES].decode("utf-8", errors="replace")
    line_count = 0 if text == "" else text.count("\n") + (0 if text.endswith("\n") else 1)
    return {"added": line_count, "removed": 0, "binary": False}


def _untracked_diff_preview(root: Path, path_text: str, line_limit: int) -> list[dict[str, Any]]:
    target = (root / path_text).resolve()
    stat = _untracked_file_stat(root, path_text)
    if stat.get("binary") or not _path_is_within(target, root) or not target.is_file():
        return []
    code, stdout, _truncated = _run_git_preview_text(["diff", "--no-index", "--unified=0", "--", "/dev/null", str(target)], root)
    # git diff --no-index returns 1 when differences are present.
    if code not in {0, 1} or not stdout:
        return []
    return _diff_lines_from_text(stdout, line_limit)


def _commit_file_diff_preview(root: Path, commit: str, path_text: str, line_limit: int) -> list[dict[str, Any]]:
    # See _diff_preview: history tabs are bounded transport payloads, so show
    # every changed line we can before spending budget on surrounding context.
    code, stdout, _truncated = _run_git_preview_text(["show", "--format=", "--find-renames", "--find-copies", "--unified=0", commit, "--", path_text], root)
    if code != 0 or not stdout:
        return []
    return _diff_lines_from_text(stdout, line_limit)


def _parse_name_status(text: str) -> dict[str, dict[str, Any]]:
    statuses: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        if not line:
            continue
        parts = line.split("\t")
        code = parts[0]
        previous = None
        path_text = ""
        marker = code[:1]
        if code.startswith("R") or code.startswith("C"):
            if len(parts) >= 3:
                previous, path_text = parts[1], parts[2]
            marker = code[0]
        elif len(parts) >= 2:
            path_text = parts[1]
        if not path_text:
            continue
        if marker == "A":
            kind = "added"
        elif marker == "D":
            kind = "deleted"
        elif marker == "R":
            kind = "renamed"
        elif marker == "C":
            kind = "copied"
        else:
            kind = "modified"
        statuses[path_text] = {"path": path_text, "previousPath": previous, "status": kind, "statusCode": code}
    return statuses


def _workspace_git_commit_history(cwd: str | None, max_commits: int = 12, max_files: int = 30) -> dict[str, Any]:
    start = _resolve_workspace_git_cwd(cwd)
    root_out = _run_git_json(["rev-parse", "--show-toplevel"], start)
    if root_out.returncode != 0:
        return {"ok": False, "cwd": str(start), "error": "not_git_repository", "message": "This workspace is not inside a Git repository.", "commits": [], "working": None}

    root = Path(root_out.stdout.strip()).resolve()
    branch_out = _run_git_json(["branch", "--show-current"], root)
    working = _workspace_git_changes(str(root), max_files=max_files)
    commit_limit = max(1, min(int(max_commits or 12), 30))
    files_limit = max(1, min(int(max_files or 30), _WORKSPACE_GIT_MAX_FILES))
    log_out = _run_git_json(["log", f"--max-count={commit_limit}", "--date=short", "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%s"], root, timeout=8)
    commits: list[dict[str, Any]] = []
    if log_out.returncode == 0 and log_out.stdout.strip():
        for row in log_out.stdout.splitlines():
            parts = row.split("\x1f", 4)
            if len(parts) != 5:
                continue
            sha, short_sha, author, date_text, subject = parts
            name_code, name_stdout, _name_truncated = _run_git_preview_text(["show", "--format=", "--name-status", "--find-renames", "--find-copies", "--root", sha, "--"], root)
            num_code, num_stdout, _num_truncated = _run_git_preview_text(["show", "--format=", "--numstat", "--find-renames", "--find-copies", "--root", sha, "--"], root)
            statuses = _parse_name_status(name_stdout if name_code == 0 else "")
            stats = _parse_numstat(num_stdout if num_code == 0 else "")
            paths = list(dict.fromkeys([*statuses.keys(), *stats.keys()]))
            capped = paths[:files_limit]
            files = []
            for path_text in capped:
                status_info = statuses.get(path_text, {"path": path_text, "status": "modified", "statusCode": "M"})
                stat_info = stats.get(path_text, {"added": 0, "removed": 0, "binary": False})
                files.append({
                    **status_info,
                    "added": stat_info.get("added", 0),
                    "removed": stat_info.get("removed", 0),
                    "binary": bool(stat_info.get("binary")),
                    "diff": _commit_file_diff_preview(root, sha, path_text, min(_WORKSPACE_GIT_MAX_DIFF_LINES, 160)),
                })
            commits.append({
                "sha": sha,
                "shortSha": short_sha,
                "author": author,
                "date": date_text,
                "subject": subject,
                "truncated": len(paths) > len(capped),
                "files": files,
                "totals": {
                    "files": len(paths),
                    "shown": len(files),
                    "added": sum(int(item.get("added", 0)) for item in files),
                    "removed": sum(int(item.get("removed", 0)) for item in files),
                },
            })
    return {"ok": True, "cwd": str(start), "root": str(root), "branch": branch_out.stdout.strip() if branch_out.returncode == 0 else "", "working": working, "commits": commits}


def _path_is_within(child: Path, root: Path) -> bool:
    return child == root or root in child.parents


def _workspace_access_root(base_dir: str | None = None) -> tuple[Path, Path]:
    """Return (trusted_root, base) for read-only workspace file APIs.

    The trusted root comes from server-side state (`TERMINAL_CWD` or process
    cwd), optionally promoted to its containing Git root. `base_dir` is only a
    relative-resolution hint from the client and must itself sit under that
    trusted root; it is never allowed to define the trust boundary.
    """
    default_base = _resolve_workspace_cwd(None)
    git_root = _workspace_git_root(str(default_base))
    root = Path(git_root).resolve() if git_root else default_base
    if root == Path(root.anchor):
        raise HTTPException(status_code=403, detail="Workspace root is not safely scoped")

    if base_dir:
        base = _resolve_workspace_cwd(base_dir)
        if not _path_is_within(base, root):
            raise HTTPException(status_code=403, detail="Base directory outside workspace root")
    else:
        base = default_base
    return root, base


def _resolve_workspace_path(raw_path: str, base_dir: str | None = None) -> tuple[Path, Path, Path]:
    root, base = _workspace_access_root(base_dir)
    raw = str(raw_path or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Path is required")
    if "\0" in raw:
        raise HTTPException(status_code=400, detail="Invalid path")
    if re.match(r"^file://", raw, flags=re.IGNORECASE):
        parsed = urllib.parse.urlparse(raw)
        path_text = urllib.parse.unquote(parsed.path)
        lexical_target = Path(os.path.abspath(os.path.expanduser(path_text)))
    else:
        candidate = Path(os.path.expanduser(raw))
        lexical_target = Path(os.path.abspath(str(candidate if candidate.is_absolute() else base / candidate)))
    target = lexical_target.resolve()
    if not _path_is_within(target, root):
        raise HTTPException(status_code=403, detail="Path outside workspace root")
    return target, root, lexical_target


def _workspace_read_block_error(target: Path, lexical_target: Path | None = None) -> str | None:
    try:
        for candidate in (lexical_target, target):
            if candidate is None:
                continue
            block = get_read_block_error(str(candidate))
            if block:
                return block
        return None
    except Exception:
        # Preview endpoints should not fail open if the shared guard changes.
        return "Read blocked: could not verify file safety."


def _raise_if_workspace_read_blocked(target: Path, lexical_target: Path | None = None) -> None:
    block_error = _workspace_read_block_error(target, lexical_target)
    if block_error:
        raise HTTPException(status_code=403, detail=block_error)


def _workspace_preview_target(raw_target: str, base_dir: str | None = None) -> dict[str, Any] | None:
    raw = str(raw_target or "").strip().strip("`")
    if not raw:
        return None
    if re.match(r"^https?://", raw, flags=re.IGNORECASE):
        label = raw.rstrip("/").split("/")[-1] or raw
        return {"kind": "url", "label": label, "source": raw, "url": raw}

    target, _root, lexical_target = _resolve_workspace_path(raw, base_dir)
    _raise_if_workspace_read_blocked(target, lexical_target)
    ext = target.suffix.lower()
    is_html = ext in _WORKSPACE_HTML_EXTENSIONS
    is_image = ext in _WORKSPACE_IMAGE_EXTENSIONS
    return {
        "kind": "file",
        "label": target.name or str(target),
        "language": _WORKSPACE_LANGUAGE_BY_EXT.get(ext, "text"),
        "path": str(target),
        "previewKind": "html" if is_html else "image" if is_image else "text",
        "source": raw,
        "url": f"hermes-remote-file://{urllib.parse.quote(str(target), safe='')}",
    }


def _looks_binary_bytes(data: bytes) -> bool:
    if not data:
        return False
    sample = data[:4096]
    if b"\x00" in sample:
        return True
    suspicious = sum(1 for byte in sample if byte < 32 and byte not in {9, 10, 13})
    return suspicious / max(1, len(sample)) > 0.12


def _workspace_read_file_text(file_path: str, base_dir: str | None = None) -> dict[str, Any]:
    target, _root, lexical_target = _resolve_workspace_path(file_path, base_dir)
    _raise_if_workspace_read_blocked(target, lexical_target)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    size = target.stat().st_size
    with target.open("rb") as handle:
        raw = handle.read(_WORKSPACE_TEXT_PREVIEW_MAX_BYTES + 1)
    binary = _looks_binary_bytes(raw)
    ext = target.suffix.lower()
    mime_type = mimetypes.guess_type(str(target))[0] or "text/plain"
    if binary:
        return {"binary": True, "byteSize": size, "language": _WORKSPACE_LANGUAGE_BY_EXT.get(ext, "text"), "mimeType": mime_type, "path": str(target), "text": "", "truncated": False}
    truncated = size > _WORKSPACE_TEXT_PREVIEW_MAX_BYTES
    text = raw[:_WORKSPACE_TEXT_PREVIEW_MAX_BYTES].decode("utf-8", errors="replace")
    return {"binary": False, "byteSize": size, "language": _WORKSPACE_LANGUAGE_BY_EXT.get(ext, "text"), "mimeType": mime_type, "path": str(target), "text": text, "truncated": truncated}


def _workspace_read_file_data_url(file_path: str, base_dir: str | None = None) -> dict[str, str]:
    target, _root, lexical_target = _resolve_workspace_path(file_path, base_dir)
    _raise_if_workspace_read_blocked(target, lexical_target)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > _WORKSPACE_DATA_URL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    mime_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    with target.open("rb") as handle:
        data = handle.read(_WORKSPACE_DATA_URL_MAX_BYTES + 1)
    if len(data) > _WORKSPACE_DATA_URL_MAX_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    encoded = base64.b64encode(data).decode("ascii")
    return {"data_url": f"data:{mime_type};base64,{encoded}"}


def _workspace_read_dir(dir_path: str, base_dir: str | None = None) -> dict[str, Any]:
    target, _root, lexical_target = _resolve_workspace_path(dir_path, base_dir)
    _raise_if_workspace_read_blocked(target, lexical_target)
    if not target.is_dir():
        return {"entries": [], "error": "not-directory"}
    entries = []
    try:
        for item in target.iterdir():
            try:
                resolved_item = item.resolve()
                if not _path_is_within(resolved_item, target) or _workspace_read_block_error(resolved_item, item):
                    continue
                is_dir = resolved_item.is_dir()
            except OSError:
                continue
            entries.append({"name": item.name, "path": str(resolved_item), "isDirectory": is_dir})
    except OSError as exc:
        return {"entries": [], "error": getattr(exc, "strerror", None) or str(exc)}
    entries.sort(key=lambda entry: (not entry["isDirectory"], entry["name"].lower()))
    return {"entries": entries[:_WORKSPACE_DIR_MAX_ENTRIES]}


def _workspace_git_root(start_path: str | Path | None) -> str | None:
    try:
        start = Path(str(start_path or ".")).expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    result = _run_git_json(["rev-parse", "--show-toplevel"], start if start.is_dir() else start.parent, timeout=5)
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None


def _workspace_sync_normalize_ignore_path(value: str) -> str:
    return value.replace("\\", "/").rstrip("/")


def _workspace_sync_root_gitignore_spec(root: Path) -> Any | None:
    """Return a root .gitignore matcher for workspaces that are not Git repos."""
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return None
    try:
        from pathspec import PathSpec

        return PathSpec.from_lines("gitignore", gitignore.read_text(encoding="utf-8").splitlines())
    except Exception:
        return None


def _workspace_sync_git_allowed_paths(root: Path) -> tuple[set[str], set[str]] | None:
    """Return files/parent dirs that Git would copy while honoring project .gitignore.

    ``git ls-files`` avoids the directory-pruning trap from checking ignored
    directories directly: a pattern such as ``cache/*`` can ignore the directory
    candidate while a later ``!cache/keep.txt`` re-includes a file inside it.  By
    asking Git for the final file list first, we prune a directory only when no
    included file remains under it.  ``--exclude-per-directory=.gitignore`` keeps
    the contract scoped to project .gitignore files instead of user/global Git
    excludes.
    """
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-per-directory=.gitignore", "-z"],
            cwd=str(root),
            capture_output=True,
            timeout=_WORKSPACE_SYNC_GIT_LIST_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    files = {
        _workspace_sync_normalize_ignore_path(part.decode("utf-8", "surrogateescape"))
        for part in result.stdout.split(b"\0")
        if part
    }
    dirs: set[str] = set()
    for rel in files:
        current = ""
        for part in rel.split("/")[:-1]:
            current = f"{current}/{part}" if current else part
            dirs.add(current)
    return files, dirs


def _workspace_sync_snapshot(cwd: str | None) -> dict[str, Any]:
    """Return a bounded source snapshot for VPS -> local dev-copy sync.

    This intentionally honors the project's .gitignore where practical and also
    excludes generated/heavy directories such as node_modules, .next, dist,
    build, and .git so local Expo/Node test copies do not inherit VPS build
    garbage or secrets. The desktop client writes this snapshot into a
    user-selected local folder and then runs tests/dev servers locally.
    """
    root = _resolve_workspace_sync_cwd(cwd)
    if not root.exists() or not root.is_dir():
        raise HTTPException(status_code=404, detail="Workspace folder not found")
    _raise_if_workspace_read_blocked(root, root)

    files: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    total_bytes = 0
    truncated = False
    git_allowed = _workspace_sync_git_allowed_paths(root)
    git_allowed_files = git_allowed[0] if git_allowed else None
    git_allowed_dirs = git_allowed[1] if git_allowed else None
    root_gitignore_spec = _workspace_sync_root_gitignore_spec(root) if git_allowed is None else None

    def root_gitignored(rel: str) -> bool:
        if root_gitignore_spec is None:
            return False
        try:
            return bool(root_gitignore_spec.match_file(rel))
        except Exception:
            return False

    def skip(reason: str, rel: str, size: int = 0) -> None:
        if len(skipped) < 80:
            skipped.append({"path": rel, "reason": reason, "byteSize": size})

    for current, dirnames, filenames in os.walk(root):
        current_path = Path(current).resolve()
        if not _path_is_within(current_path, root):
            dirnames[:] = []
            continue

        kept_dirs = []
        for dirname in dirnames:
            rel_dir = str((current_path / dirname).relative_to(root)).replace(os.sep, "/")
            if dirname in _WORKSPACE_SYNC_EXCLUDED_DIRS:
                skip("excluded-dir", rel_dir)
                continue
            if git_allowed_dirs is not None and rel_dir not in git_allowed_dirs:
                skip("gitignored", rel_dir)
                continue
            try:
                raw_dir = current_path / dirname
                resolved_dir = raw_dir.resolve()
                if raw_dir.is_symlink() or not _path_is_within(resolved_dir, root) or _workspace_read_block_error(resolved_dir, raw_dir):
                    skip("blocked", rel_dir)
                    continue
            except OSError:
                skip("unreadable", rel_dir)
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in filenames:
            path_obj = current_path / filename
            rel = str(path_obj.relative_to(root)).replace(os.sep, "/")
            if git_allowed_files is not None and rel not in git_allowed_files:
                skip("gitignored", rel)
                continue
            if git_allowed_files is None and root_gitignored(rel):
                skip("gitignored", rel)
                continue
            if filename in _WORKSPACE_SYNC_EXCLUDED_FILES or filename.startswith(".env."):
                skip("excluded-secret", rel)
                continue
            try:
                resolved = path_obj.resolve()
                if not _path_is_within(resolved, root) or _workspace_read_block_error(resolved, path_obj):
                    skip("blocked", rel)
                    continue
                if path_obj.is_symlink() or not resolved.is_file():
                    skip("unsupported", rel)
                    continue
                size = resolved.stat().st_size
            except OSError:
                skip("unreadable", rel)
                continue
            if size > _WORKSPACE_SYNC_MAX_FILE_BYTES:
                skip("too-large", rel, size)
                continue
            if len(files) >= _WORKSPACE_SYNC_MAX_FILES or total_bytes + size > _WORKSPACE_SYNC_MAX_BYTES:
                raise HTTPException(status_code=413, detail="Workspace snapshot is too large for direct local sync; commit/push or narrow the workspace first.")
            with resolved.open("rb") as handle:
                data = handle.read()
            digest = hashlib.sha256(data).hexdigest()
            files.append({
                "path": rel,
                "byteSize": size,
                "sha256": digest,
                "mode": stat.S_IMODE(resolved.stat().st_mode),
                "dataBase64": base64.b64encode(data).decode("ascii"),
            })
            total_bytes += size

    return {
        "ok": True,
        "root": str(root),
        "files": files,
        "skipped": skipped,
        "truncated": truncated,
        "totals": {"files": len(files), "bytes": total_bytes, "skipped": len(skipped)},
    }


@router.get("/api/workspace/preview/normalize")
async def normalize_workspace_preview_target(target: str, base_dir: Optional[str] = None):
    return _workspace_preview_target(target, base_dir)


@router.get("/api/workspace/file/text")
async def read_workspace_file_text(path: str, base_dir: Optional[str] = None):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_read_file_text(path, base_dir))


@router.get("/api/workspace/file/data-url")
async def read_workspace_file_data_url(path: str, base_dir: Optional[str] = None):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_read_file_data_url(path, base_dir))



@router.get("/api/workspace/fs/read-dir")
async def read_workspace_dir(path: str, base_dir: Optional[str] = None):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_read_dir(path, base_dir))


@router.get("/api/workspace/fs/git-root")
async def get_workspace_git_root(path: str):
    loop = asyncio.get_running_loop()
    return {"root": await loop.run_in_executor(None, lambda: _workspace_git_root(path))}


@router.get("/api/workspace/sync/snapshot")
async def get_workspace_sync_snapshot(cwd: Optional[str] = None):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_sync_snapshot(cwd))


def _workspace_git_changes(cwd: str | None, max_files: int = 40) -> dict[str, Any]:
    start = _resolve_workspace_cwd(cwd)
    root_out = _run_git_json(["rev-parse", "--show-toplevel"], start)
    if root_out.returncode != 0:
        return {"ok": False, "cwd": str(start), "error": "not_git_repository", "message": "This workspace is not inside a Git repository.", "files": [], "totals": {"files": 0, "shown": 0, "added": 0, "removed": 0, "modified": 0, "untracked": 0, "deleted": 0}}

    root = Path(root_out.stdout.strip()).resolve()
    branch_out = _run_git_json(["branch", "--show-current"], root)
    status_out = _run_git_json(["status", "--porcelain=v1", "--untracked-files=all"], root)
    numstat_out = _run_git_json(["diff", "--numstat", "HEAD", "--"], root)
    ahead_behind_out = _run_git_json(["rev-list", "--left-right", "--count", "@{upstream}...HEAD"], root)

    statuses = _parse_porcelain_status(status_out.stdout if status_out.returncode == 0 else "")
    stats = _parse_numstat(numstat_out.stdout if numstat_out.returncode == 0 else "")
    paths = sorted(set(statuses) | set(stats), key=lambda pth: (statuses.get(pth, {}).get("status") != "untracked", pth.lower()))
    capped_paths = paths[: max(1, min(int(max_files or 40), _WORKSPACE_GIT_MAX_FILES))]

    files = []
    for path_text in capped_paths:
        status_info = statuses.get(path_text, {"path": path_text, "status": "modified", "statusCode": "M"})
        stat_info = stats.get(path_text, {"added": 0, "removed": 0, "binary": False})
        if status_info.get("status") == "untracked":
            stat_info = _untracked_file_stat(root, path_text)
            diff = _untracked_diff_preview(root, path_text, _WORKSPACE_GIT_MAX_DIFF_LINES)
        else:
            diff = _diff_preview(root, path_text, _WORKSPACE_GIT_MAX_DIFF_LINES)
        files.append({
            **status_info,
            "added": stat_info.get("added", 0),
            "removed": stat_info.get("removed", 0),
            "binary": bool(stat_info.get("binary")),
            "diff": diff,
        })

    ahead = behind = 0
    if ahead_behind_out.returncode == 0:
        parts = ahead_behind_out.stdout.strip().split()
        if len(parts) == 2:
            behind, ahead = int(parts[0]), int(parts[1])

    return {
        "ok": True,
        "cwd": str(start),
        "root": str(root),
        "branch": branch_out.stdout.strip() if branch_out.returncode == 0 else "",
        "ahead": ahead,
        "behind": behind,
        "truncated": len(paths) > len(capped_paths),
        "files": files,
        "totals": {
            "files": len(paths),
            "shown": len(files),
            "added": sum(int(item.get("added", 0)) for item in files),
            "removed": sum(int(item.get("removed", 0)) for item in files),
            "modified": sum(1 for info in statuses.values() if info.get("status") not in {"untracked", "deleted"}),
            "untracked": sum(1 for info in statuses.values() if info.get("status") == "untracked"),
            "deleted": sum(1 for info in statuses.values() if info.get("status") == "deleted"),
        },
    }



class WorkspaceGitSyncPush(BaseModel):
    cwd: str | None = None
    message: str | None = None
    remote: str | None = None
    branch: str | None = None
    include_untracked: bool = True


def _run_git_sync(args: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GCM_INTERACTIVE", "Never")
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=env,
    )


def _redact_git_url(url: str) -> str:
    value = str(url or "").strip()
    if not value:
        return value
    try:
        parsed = urllib.parse.urlsplit(value)
        if parsed.username or parsed.password:
            host = parsed.hostname or ""
            if parsed.port:
                host = f"{host}:{parsed.port}"
            return urllib.parse.urlunsplit((parsed.scheme, host, parsed.path, parsed.query, parsed.fragment))
    except Exception:
        pass
    return re.sub(r"(https?://)[^/@\s]+@", r"\1", value)


def _workspace_git_root_for_sync(cwd: str | None) -> tuple[Path, Path] | tuple[None, Path]:
    start = _resolve_workspace_cwd(cwd)
    root_out = _run_git_sync(["rev-parse", "--show-toplevel"], start, timeout=8)
    if root_out.returncode != 0:
        return None, start
    return Path(root_out.stdout.strip()).resolve(), start


def _workspace_git_sync_status(cwd: str | None) -> dict[str, Any]:
    root, start = _workspace_git_root_for_sync(cwd)
    if root is None:
        return {
            "ok": False,
            "cwd": str(start),
            "error": "not_git_repository",
            "message": "This workspace is not inside a Git repository.",
            "hasChanges": False,
            "canCommit": False,
            "canPush": False,
            "remotes": [],
        }

    branch_out = _run_git_sync(["branch", "--show-current"], root, timeout=8)
    branch = branch_out.stdout.strip() if branch_out.returncode == 0 else ""
    upstream_out = _run_git_sync(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"], root, timeout=8)
    upstream = upstream_out.stdout.strip() if upstream_out.returncode == 0 else ""
    status_out = _run_git_sync(["status", "--porcelain=v1"], root, timeout=8)
    status_lines = [line for line in (status_out.stdout if status_out.returncode == 0 else "").splitlines() if line]
    ahead = behind = 0
    if upstream:
        ahead_out = _run_git_sync(["rev-list", "--left-right", "--count", f"{upstream}...HEAD"], root, timeout=8)
        if ahead_out.returncode == 0:
            parts = ahead_out.stdout.strip().split()
            if len(parts) == 2:
                behind, ahead = int(parts[0]), int(parts[1])
    remotes_out = _run_git_sync(["remote", "-v"], root, timeout=8)
    remotes: dict[str, dict[str, str]] = {}
    if remotes_out.returncode == 0:
        for line in remotes_out.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3:
                name, url, kind = parts[0], _redact_git_url(parts[1]), parts[2].strip("()")
                entry = remotes.setdefault(name, {"name": name})
                entry[kind] = url
    if upstream and "/" in upstream:
        default_remote = upstream.split("/", 1)[0]
    elif "fork" in remotes:
        default_remote = "fork"
    elif "origin" in remotes:
        default_remote = "origin"
    else:
        default_remote = next(iter(remotes), "")
    default_url = remotes.get(default_remote, {}).get("push") or remotes.get(default_remote, {}).get("fetch") or ""
    repo_url = default_url
    has_changes = bool(status_lines)
    return {
        "ok": True,
        "cwd": str(start),
        "root": str(root),
        "branch": branch,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "dirty": has_changes,
        "untracked": sum(1 for line in status_lines if line.startswith("??")),
        "changed": len(status_lines),
        "hasChanges": has_changes,
        "canCommit": has_changes,
        "canPush": bool(default_remote and branch),
        "defaultRemote": default_remote,
        "repoUrl": repo_url,
        "remotes": list(remotes.values()),
        "authHint": None,
    }


def _workspace_git_sync_push(payload: WorkspaceGitSyncPush) -> dict[str, Any]:
    root, start = _workspace_git_root_for_sync(payload.cwd)
    if root is None:
        raise HTTPException(status_code=400, detail="This workspace is not inside a Git repository.")
    status = _workspace_git_sync_status(str(root))
    branch = (payload.branch or status.get("branch") or "").strip()
    remote = (payload.remote or status.get("defaultRemote") or "").strip()
    if not branch:
        raise HTTPException(status_code=400, detail="No current Git branch to push.")
    if not remote:
        raise HTTPException(status_code=400, detail="No Git remote configured. Add a GitHub remote first.")
    message = (payload.message or "Update workspace from DainXForge Remote").strip()[:240]
    if not message:
        message = "Update workspace from DainXForge Remote"

    status_out = _run_git_sync(["status", "--porcelain=v1"], root, timeout=8)
    if status_out.returncode != 0:
        raise HTTPException(status_code=500, detail=(status_out.stderr or status_out.stdout or "Could not read git status").strip())
    changed = bool(status_out.stdout.strip())
    committed = False
    commit_sha = ""
    if changed:
        add_args = ["add", "-A"] if payload.include_untracked else ["add", "-u"]
        add_out = _run_git_sync(add_args, root, timeout=30)
        if add_out.returncode != 0:
            raise HTTPException(status_code=500, detail=(add_out.stderr or add_out.stdout or "git add failed").strip())
        commit_out = _run_git_sync(["commit", "-m", message], root, timeout=60)
        if commit_out.returncode != 0:
            raise HTTPException(status_code=500, detail=(commit_out.stderr or commit_out.stdout or "git commit failed").strip())
        committed = True
        sha_out = _run_git_sync(["rev-parse", "--short", "HEAD"], root, timeout=8)
        commit_sha = sha_out.stdout.strip() if sha_out.returncode == 0 else ""

    push_args = ["push", remote, f"HEAD:{branch}"]
    push_out = _run_git_sync(push_args, root, timeout=120)
    if push_out.returncode != 0:
        detail = (push_out.stderr or push_out.stdout or "git push failed").strip()
        lowered = detail.lower()
        if "authentication" in lowered or "could not read username" in lowered or "permission denied" in lowered:
            raise HTTPException(status_code=401, detail="GitHub authentication is required for this remote.")
        raise HTTPException(status_code=409, detail=detail)
    next_status = _workspace_git_sync_status(str(root))
    return {
        "ok": True,
        "cwd": str(start),
        "root": str(root),
        "remote": remote,
        "branch": branch,
        "committed": committed,
        "commit": commit_sha,
        "pushed": True,
        "stdout": push_out.stdout.strip(),
        "stderr": push_out.stderr.strip(),
        "status": next_status,
    }




@router.get("/api/workspace/git/sync/status")
async def get_workspace_git_sync_status(cwd: Optional[str] = None):
    """Return GitHub sync readiness for the active server/VPS workspace."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_git_sync_status(cwd))


@router.post("/api/workspace/git/sync/push")
async def push_workspace_git_sync(payload: WorkspaceGitSyncPush):
    """Commit current workspace changes and push them to the selected GitHub remote."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_git_sync_push(payload))


@router.get("/api/workspace/git/changes")
async def get_workspace_git_changes(cwd: Optional[str] = None, max_files: int = 40):
    """Return a read-only GitHub/VS-style summary of workspace changes."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_git_changes(cwd, max_files))


@router.get("/api/workspace/git/history")
async def get_workspace_git_history(cwd: Optional[str] = None, max_commits: int = 12, max_files: int = 30):
    """Return recent Git commits with per-commit changed files and bounded diffs."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _workspace_git_commit_history(cwd, max_commits, max_files))


class ProcessInput(BaseModel):
    data: str = ""


def _process_registry():
    from tools.process_registry import process_registry

    return process_registry


@router.get("/api/processes")
async def list_processes():
    """List running and recently-finished background terminal processes."""
    loop = asyncio.get_running_loop()
    return {"processes": await loop.run_in_executor(None, lambda: _process_registry().list_sessions())}


@router.get("/api/processes/{session_id}/poll")
async def poll_process(session_id: str):
    """Return current status plus a short output preview for a process."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().poll(session_id))


@router.get("/api/processes/{session_id}/log")
async def log_process(session_id: str, offset: int = 0, limit: int = 200):
    """Return paginated process output for console attachment."""
    safe_limit = max(1, min(int(limit or 200), 1000))
    safe_offset = max(0, int(offset or 0))
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().read_log(session_id, safe_offset, safe_limit))


@router.post("/api/processes/{session_id}/write")
async def write_process(session_id: str, payload: ProcessInput):
    """Write raw stdin bytes to a running process."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().write_stdin(session_id, payload.data or ""))


@router.post("/api/processes/{session_id}/submit")
async def submit_process(session_id: str, payload: ProcessInput):
    """Submit a line to a running process, equivalent to typing Enter."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().submit_stdin(session_id, payload.data or ""))


@router.post("/api/processes/{session_id}/close")
async def close_process_stdin(session_id: str):
    """Close stdin / send EOF without killing the process."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().close_stdin(session_id))


@router.post("/api/processes/{session_id}/kill")
async def kill_process(session_id: str):
    """Kill a running background process."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _process_registry().kill_process(session_id, source="dashboard.process.kill"))


class ServiceBridgeDownloadLinkRequest(BaseModel):
    relay_url: Optional[str] = None
    file_path: Optional[str] = None
    filename: Optional[str] = None
    minutes: int = 15
    public_base_url: Optional[str] = None


_SERVICE_BRIDGE_DEFAULT_FILE = "dainxforge-service-bridge-linux.tar.gz"
_SERVICE_BRIDGE_DEFAULT_FILENAME = "DainXForge-Service-Bridge-linux.tar.gz"


def _first_env_value(*names: str) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _service_bridge_download_defaults() -> Dict[str, Any]:
    relay_url = _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_RELAY_URL",
        "DAINXFORGE_BRIDGE_RELAY_URL",
        "DAINXFORGE_RELAY_URL",
    ) or "http://127.0.0.1:8720"
    file_path = _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_DOWNLOAD_FILE",
        "DAINXFORGE_BRIDGE_DOWNLOAD_FILE",
    ) or _SERVICE_BRIDGE_DEFAULT_FILE
    filename = _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_DOWNLOAD_FILENAME",
        "DAINXFORGE_BRIDGE_DOWNLOAD_FILENAME",
    ) or _SERVICE_BRIDGE_DEFAULT_FILENAME
    public_base_url = _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_PUBLIC_BASE_URL",
        "DAINXFORGE_BRIDGE_PUBLIC_BASE_URL",
        "DAINXFORGE_RELAY_PUBLIC_BASE_URL",
    ) or relay_url
    token_configured = bool(
        _first_env_value(
            "DAINXFORGE_SERVICE_BRIDGE_RELAY_TOKEN",
            "DAINXFORGE_RELAY_TOKEN",
            "DAINXFORGE_BRIDGE_RELAY_TOKEN",
        )
    )
    return {
        "relay_url": relay_url,
        "file_path": file_path,
        "filename": filename,
        "minutes": 15,
        "public_base_url": public_base_url,
        "token_configured": token_configured,
    }


def _service_bridge_relay_token() -> str:
    # Canonical operator-secret env var is DAINXFORGE_SERVICE_BRIDGE_RELAY_TOKEN.
    # Older aliases are accepted only for existing operator environments; the
    # value is used server-side as the Relay Authorization header and is never
    # returned by the defaults endpoint.
    return _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_RELAY_TOKEN",
        "DAINXFORGE_RELAY_TOKEN",
        "DAINXFORGE_BRIDGE_RELAY_TOKEN",
    )


def _service_bridge_allows_custom_relay_url() -> bool:
    # Security-sensitive: require an explicit `=1` operator opt-in before a
    # client-provided Relay URL can override the configured allowlisted Relay.
    return _first_env_value(
        "DAINXFORGE_SERVICE_BRIDGE_ALLOW_CUSTOM_RELAY_URL",
        "DAINXFORGE_BRIDGE_ALLOW_CUSTOM_RELAY_URL",
    ).strip() == "1"


def _normalise_service_bridge_relay_url(value: str) -> str:
    return (value or "").strip().rstrip("/")


def _normalise_service_bridge_public_base_url(value: str) -> str:
    public_base_url = (value or "").strip()
    parsed = urllib.parse.urlparse(public_base_url)
    try:
        parsed.port
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Service Bridge public base URL must be an http(s) origin without path, query, fragment, or userinfo.",
        )
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.params
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise HTTPException(
            status_code=400,
            detail="Service Bridge public base URL must be an http(s) origin without path, query, fragment, or userinfo.",
        )
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def _post_service_bridge_download_link(
    request: ServiceBridgeDownloadLinkRequest,
) -> Dict[str, Any]:
    defaults = _service_bridge_download_defaults()
    default_relay_url = _normalise_service_bridge_relay_url(defaults["relay_url"])
    relay_url = _normalise_service_bridge_relay_url(request.relay_url or default_relay_url)
    parsed = urllib.parse.urlparse(relay_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Service Bridge relay URL must be http(s).")
    if request.relay_url and relay_url != default_relay_url and not _service_bridge_allows_custom_relay_url():
        raise HTTPException(
            status_code=400,
            detail=(
                "Custom Service Bridge relay URLs are disabled. Configure "
                "DAINXFORGE_SERVICE_BRIDGE_RELAY_URL for the approved relay."
            ),
        )
    file_path = (request.file_path or defaults["file_path"]).strip()
    if not file_path:
        raise HTTPException(status_code=400, detail="Service Bridge download file is required.")
    filename = (request.filename or defaults["filename"]).strip() or None
    public_base_url = _normalise_service_bridge_public_base_url(
        (request.public_base_url or defaults["public_base_url"]).strip() or relay_url
    )
    minutes = max(1, min(int(request.minutes or 15), 60))
    body = json.dumps(
        {
            "file_path": file_path,
            "filename": filename,
            "minutes": minutes,
            "public_base_url": public_base_url,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    token = _service_bridge_relay_token()
    if not token:
        raise HTTPException(
            status_code=428,
            detail=(
                "Service Bridge relay operator token is not configured on the dashboard backend. "
                "Set DAINXFORGE_SERVICE_BRIDGE_RELAY_TOKEN before creating download links."
            ),
        )
    headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        f"{relay_url}/operator/download-links",
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read(1024 * 1024)
    except urllib.error.HTTPError as exc:
        detail = exc.read(4096).decode("utf-8", errors="replace") or exc.reason
        raise HTTPException(status_code=502, detail=f"Service Bridge relay rejected link creation ({exc.code}): {detail}")
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=502, detail=f"Service Bridge relay unavailable: {exc.reason}")
    except OSError as exc:
        raise HTTPException(status_code=502, detail=f"Service Bridge relay request failed: {exc}")
    try:
        value = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Service Bridge relay returned invalid JSON: {exc}")
    if not isinstance(value, dict) or not value.get("download_url"):
        raise HTTPException(status_code=502, detail="Service Bridge relay did not return a download_url.")
    value["ok"] = True
    value["minutes"] = minutes
    return value


@router.get("/api/dainxforge-service-bridge/download-link/defaults")
async def get_service_bridge_download_link_defaults():
    return _service_bridge_download_defaults()


@router.post("/api/dainxforge-service-bridge/download-link")
async def create_service_bridge_download_link(body: ServiceBridgeDownloadLinkRequest | None = None):
    req = body or ServiceBridgeDownloadLinkRequest()
    try:
        return await asyncio.to_thread(_post_service_bridge_download_link, req)
    except HTTPException:
        raise
    except Exception as exc:
        _log.exception("service bridge download link creation failed")
        raise HTTPException(status_code=500, detail=f"Failed: {exc}")


