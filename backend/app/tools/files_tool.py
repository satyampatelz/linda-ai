"""File tools — read, write, list and delete files.

Everything is sandboxed to the workspace directory (WORKSPACE_DIR in .env,
default: linda-ai/workspace/). Paths that try to escape it ("../...") are
refused. This keeps the agent's file work in one place you can inspect.
"""
import os
import shutil
import stat
import tempfile
from pathlib import Path

from ..config import settings

MAX_READ_CHARS = 12000
MAX_WRITE_CHARS = 2 * 1024 * 1024
MAX_LIST_ENTRIES = 500


def _resolve(rel_path: str) -> Path:
    """Resolve a workspace-relative path, refusing escapes."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError("A workspace-relative path is needed.")
    base = settings.workspace_dir
    target = (base / rel_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError(
            f"Path '{rel_path}' is outside the workspace. "
            f"Allowed folder: {base}"
        )
    return target


def files_list(path: str = ".") -> str:
    """List files and folders in a workspace directory."""
    target = _resolve(path)
    if not target.exists():
        return f"Not found: {path}"
    if target.is_file():
        return f"File: {path} ({target.stat().st_size} bytes)"
    items = sorted(target.iterdir(),
                   key=lambda p: (not p.is_dir(), p.name.lower()))
    if not items:
        return f"Contents of {path}:\n(empty)"
    lines = []
    for p in items[:MAX_LIST_ENTRIES]:
        try:
            if p.is_dir():
                lines.append(f"[dir]  {p.name}/")
            else:
                lines.append(f"       {p.name} ({p.stat().st_size} bytes)")
        except OSError:
            lines.append(f"       {p.name} (unreadable)")
    if len(items) > MAX_LIST_ENTRIES:
        lines.append(f"... and {len(items) - MAX_LIST_ENTRIES} more")
    return f"Contents of {path}:\n" + "\n".join(lines)


def files_read(path: str) -> str:
    """Read a text file from the workspace."""
    target = _resolve(path)
    if not target.exists():
        raise FileNotFoundError(f"File not found: {path}")
    if target.is_dir():
        raise ValueError(f"'{path}' is a folder, not a file. Use files_list.")
    if not target.is_file():
        # FIFO / device / socket: open() on a FIFO blocks until a
        # writer appears — the agent thread would hang forever.
        raise ValueError(f"'{path}' is not a regular file.")
    # Read only a bounded prefix — a multi-GB file must not be loaded
    # whole just to show the first 12000 characters.
    with open(target, "rb") as fh:
        raw = fh.read(MAX_READ_CHARS * 4 + 4)
    text = raw.decode("utf-8", errors="replace")
    if len(text) > MAX_READ_CHARS or target.stat().st_size > len(raw):
        text = text[:MAX_READ_CHARS] + "\n... (file is too long, cut off here)"
    return text


def files_write(path: str, content: str) -> str:
    """Write text to a file in the workspace (creates parent folders)."""
    target = _resolve(path)
    if target == settings.workspace_dir or target.is_dir():
        raise ValueError(f"'{path}' is a folder, not a file. Use files_list.")
    content = str(content or "")
    if len(content) > MAX_WRITE_CHARS:
        raise ValueError("That content is too large to write in one go.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Preserve an existing file's permission bits: mkstemp creates
    # 0o600, so rewriting an executable script (or a group-readable
    # file) used to silently strip its mode on every write.
    try:
        existing_mode = stat.S_IMODE(target.stat().st_mode)
    except OSError:
        existing_mode = None
    # Atomic write (temp file in the same dir + rename): a crash or
    # server kill mid-write used to leave a half-written file behind —
    # for a script the agent then runs, that meant a confusing syntax
    # error instead of the old good file. A failed write now leaves
    # the previous file untouched.
    fd, tmp = tempfile.mkstemp(dir=str(target.parent),
                               prefix=target.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        if existing_mode is not None:
            os.chmod(tmp, existing_mode)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return f"Wrote {len(content)} characters to {path}"


def files_mkdir(path: str) -> str:
    """Create a folder (and parents) in the workspace."""
    target = _resolve(path)
    if target == settings.workspace_dir:
        return f"Folder already exists: {path}"
    if target.is_file():
        raise ValueError(f"'{path}' is a file, not a folder.")
    target.mkdir(parents=True, exist_ok=True)
    return f"Folder created: {path}"


def files_delete(path: str) -> str:
    """Delete a file or folder (with contents) from the workspace."""
    # A symlink itself: _resolve follows it, so deleting a link used
    # to delete the TARGET's contents and leave the broken link.
    raw = settings.workspace_dir / str(path or "")
    if raw.is_symlink():
        if not raw.parent.resolve().is_relative_to(settings.workspace_dir):
            raise ValueError("That path is outside the workspace.")
        raw.unlink()
        return f"File deleted: {path}"
    target = _resolve(path)
    # The workspace root itself is never deletable — files_delete(".")
    # used to rmtree the whole workspace.
    if target == settings.workspace_dir:
        raise ValueError(
            "The workspace folder itself can't be deleted — "
            "delete files inside it instead.")
    if target.is_symlink() or target.is_file():
        target.unlink()
        return f"File deleted: {path}"
    if not target.exists():
        return f"Doesn't exist: {path}"
    if target.is_dir():
        shutil.rmtree(target)
        return f"Folder deleted: {path}"
    target.unlink()
    return f"File deleted: {path}"
