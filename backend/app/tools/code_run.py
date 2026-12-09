"""Code-run tool — run a Python file the agent wrote, inside the workspace.

This closes the loop for a coding agent: write code -> run it -> read the
output or the error -> fix it -> run again. Only files inside the workspace
sandbox may run, and every run has a timeout.
"""
import subprocess
import sys
import tempfile

from ..config import settings

DEFAULT_TIMEOUT = 120
_MAX_OUTPUT_BYTES = 65536


def _tail(fh) -> str:
    fh.seek(0, 2)
    size = fh.tell()
    fh.seek(max(0, size - _MAX_OUTPUT_BYTES))
    return fh.read().decode("utf-8", errors="replace").strip()


def run_python(path: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Run a workspace Python file and return its stdout/stderr."""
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

    # Capture to temp files, not memory: a script printing gigabytes
    # must not OOM the server. Only the tail is read back.
    with tempfile.TemporaryFile() as out_f, \
            tempfile.TemporaryFile() as err_f:
        try:
            result = subprocess.run(
                [sys.executable, str(target)],
                cwd=str(base),
                stdout=out_f,
                stderr=err_f,
                timeout=timeout,
            )
            returncode = result.returncode
        except subprocess.TimeoutExpired:
            raise TimeoutError(
                f"The script did not finish in {timeout} seconds "
                "and was stopped.")
        out = _tail(out_f)
        err = _tail(err_f)
    report = f"Exit code: {returncode}\n"
    if out:
        report += f"--- stdout ---\n{out[-4000:]}\n"
    if err:
        report += f"--- stderr ---\n{err[-4000:]}\n"
    if not out and not err:
        report += "(no output)"
    return report
