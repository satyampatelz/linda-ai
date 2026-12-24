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
import time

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


class _TailSink:
    """Thread-safe bounded tail buffer. The reader thread feeds it
    INCREMENTALLY, so whatever arrived is available the moment the
    parent process exits — even if a grandchild inherited the pipe
    and keeps it open (no EOF) long after."""

    def __init__(self, limit=_MAX_OUTPUT_BYTES):
        self._limit = limit
        self._tail = bytearray()
        self._lock = threading.Lock()

    def add(self, chunk: bytes):
        with self._lock:
            self._tail += chunk
            if len(self._tail) > self._limit:
                del self._tail[:len(self._tail) - self._limit]

    def bytes(self) -> bytes:
        with self._lock:
            return bytes(self._tail)


def _drain_tail(stream, sink: _TailSink, stop: threading.Event):
    """Read a pipe to EOF keeping only the last _MAX_OUTPUT_BYTES.
    Capturing to a temp file (the old way) bounded memory but not
    disk: a script printing in a loop filled the disk until the
    timeout. Here excess output is discarded as it arrives, and
    each chunk lands in the sink immediately (the old version only
    appended at EOF, so a grandchild holding the pipe open both
    delayed the result AND lost the parent's output). Reads via
    os.read on the raw fd — bypassing the buffered reader, so the
    main thread can detach+close the pipe (see _close_pipe) without
    fighting the buffer lock."""
    try:
        fd = stream.fileno()
    except (OSError, ValueError):
        return
    try:
        while not stop.is_set():
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            sink.add(chunk)
    except (OSError, ValueError):
        pass


def _close_pipe(stream):
    """Close our read end of a child pipe exactly once. detach()
    hands back the raw file object (marked closed by close(), so
    its finalizer can't later close a REUSED fd number); a reader
    thread still blocked in os.read on the old fd wakes at EOF or
    on the grandchild's next write and exits via the stop flag
    without reading again."""
    try:
        stream.detach().close()
    except (OSError, ValueError):
        try:
            stream.close()
        except (OSError, ValueError):
            pass


def _finish_readers(readers, streams, stop, budget=0.5):
    """After the child exits: give readers a SHORT shared budget to
    reach EOF (normal case: instant), then stop + close the pipes.
    A grandchild that inherited stdout/stderr must not delay the
    result — its output is not the parent's, and the parent's is
    already in the sinks."""
    deadline = time.monotonic() + budget
    for reader in readers:
        reader.join(timeout=max(0.0, deadline - time.monotonic()))
    stop.set()
    for stream in streams:
        if stream is not None:
            _close_pipe(stream)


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
    out_sink, err_sink = _TailSink(), _TailSink()
    stop = threading.Event()
    readers = [
        threading.Thread(target=_drain_tail,
                         args=(proc.stdout, out_sink, stop),
                         daemon=True),
        threading.Thread(target=_drain_tail,
                         args=(proc.stderr, err_sink, stop),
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
        _finish_readers(readers, (proc.stdout, proc.stderr), stop)
        raise TimeoutError(
            f"The script did not finish in {timeout} seconds "
            "and was stopped.")
    _finish_readers(readers, (proc.stdout, proc.stderr), stop)
    out = out_sink.bytes().decode("utf-8", errors="replace").strip()
    err = err_sink.bytes().decode("utf-8", errors="replace").strip()
    report = f"Exit code: {returncode}\n"
    if out:
        report += f"--- stdout ---\n{out[-4000:]}\n"
    if err:
        report += f"--- stderr ---\n{err[-4000:]}\n"
    if not out and not err:
        report += "(no output)"
    return report
