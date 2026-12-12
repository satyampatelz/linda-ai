"""Code-run tool — run a Python file the agent wrote, inside the workspace.

This closes the loop for a coding agent: write code -> run it -> read the
output or the error -> fix it -> run again. Only files inside the workspace
sandbox may run, and every run has a timeout.
"""
import os
import signal
import subprocess
import sys
import threading

from ..config import settings

DEFAULT_TIMEOUT = 120
_MAX_OUTPUT_BYTES = 65536

# Linda's own secrets must never reach a script the agent wrote: the
# .env values live in os.environ, and a script printing its
# environment would put API keys/tokens into the step log and UI.
_SECRET_ENV_KEYS = {
    "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "API_TOKEN",
    "WHATSAPP_TOKEN", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET",
    "INSTAGRAM_TOKEN", "INSTAGRAM_VERIFY_TOKEN", "INSTAGRAM_APP_SECRET",
    "KAGGLE_KEY", "KAGGLE_API_TOKEN",
}


def child_env() -> dict:
    """os.environ minus Linda's secrets (shared with the git tool —
    git hooks are arbitrary code too)."""
    return {k: v for k, v in os.environ.items()
            if k not in _SECRET_ENV_KEYS}


def _drain_tail(stream, sink: list):
    """Read a pipe to EOF keeping only the last _MAX_OUTPUT_BYTES.
    Capturing to a temp file (the old way) bounded memory but not
    disk: a script printing in a loop filled the disk until the
    timeout. Here excess output is discarded as it arrives."""
    tail = bytearray()
    try:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            tail += chunk
            if len(tail) > _MAX_OUTPUT_BYTES:
                del tail[:len(tail) - _MAX_OUTPUT_BYTES]
    except (OSError, ValueError):
        pass
    sink.append(bytes(tail))


def run_python(path: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Run a workspace Python file and return its stdout/stderr."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("A workspace-relative .py path is needed.")
    base = settings.workspace_dir
    target = (base / path).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Only files inside the workspace can be run.")
    if not target.exists():
        raise FileNotFoundError(
            f"File not found: {path} — this file does not exist in the "
            "workspace. Write it first with files_write, then run it.")
    if target.is_dir():
        raise ValueError(f"'{path}' is a folder, not a Python file.")
    if target.suffix != ".py":
        raise ValueError("Only .py files can be run.")
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        raise ValueError("Timeout must be a number of seconds.")
    timeout = max(1, min(600, timeout))

    # Own process group (POSIX) so a timeout kills the script's
    # children too, not just the script. stdin is DEVNULL: input()
    # must fail fast, not hang on the server's terminal.
    popen_kwargs = {}
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(
        [sys.executable, str(target)],
        cwd=str(base),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=child_env(),
        **popen_kwargs,
    )
    out_sink, err_sink = [], []
    readers = [
        threading.Thread(target=_drain_tail, args=(proc.stdout, out_sink),
                         daemon=True),
        threading.Thread(target=_drain_tail, args=(proc.stderr, err_sink),
                         daemon=True),
    ]
    for reader in readers:
        reader.start()
    try:
        returncode = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
        else:
            proc.kill()
        proc.wait()
        raise TimeoutError(
            f"The script did not finish in {timeout} seconds "
            "and was stopped.")
    for reader in readers:
        reader.join(timeout=5)
    out = (out_sink[0] if out_sink else b"").decode(
        "utf-8", errors="replace").strip()
    err = (err_sink[0] if err_sink else b"").decode(
        "utf-8", errors="replace").strip()
    report = f"Exit code: {returncode}\n"
    if out:
        report += f"--- stdout ---\n{out[-4000:]}\n"
    if err:
        report += f"--- stderr ---\n{err[-4000:]}\n"
    if not out and not err:
        report += "(no output)"
    return report
