"""GitHub/git tools — a thin wrapper over the git CLI on the user's machine.

The agent uses YOUR git config and YOUR credentials (saved in your system
credential manager / SSH keys). No username, password or token is ever asked
for, stored, or written anywhere by this code.

Typical flow the agent follows:
  github_init(path) -> files_write(...) -> github_add_commit(...) ->
  github_remote_add(path, url) -> github_push(path)
"""
import os
import re
import signal
import subprocess
import threading
from pathlib import Path


def _git_env():
    """Git must never prompt for a username/password — there is no
    terminal to answer it, so a prompt would hang or fail confusingly
    ("/dev/tty: No such device or address"). Fail fast instead.
    Linda's own API keys/tokens are stripped too: git hooks are
    arbitrary code and must not inherit them."""
    from .code_run import child_env

    return {**child_env(), "GIT_TERMINAL_PROMPT": "0"}


def _run_capture(args, cwd, timeout):
    """Run a command, returning (returncode, tail-of-output).
    Output is drained incrementally into a bounded tail buffer
    (shared with code_run): capture_output buffered unbounded
    output in memory, and the temp-file version bounded memory but
    not DISK — a clone/commit printing in a loop filled the disk
    until the timeout. A hook/credential-helper grandchild holding
    the pipe open can't delay or lose git's own output either.
    Timeout / missing git / missing folder become one plain
    RuntimeError instead of raw TimeoutExpired / FileNotFoundError
    reprs in the step log."""
    from .code_run import _TailSink, _drain_tail, _finish_readers

    popen_kwargs = {}
    if os.name == "posix":
        # Own process group so a timeout kills git's children too.
        popen_kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=_git_env(),
            **popen_kwargs,
        )
    except FileNotFoundError:
        if not Path(str(cwd)).exists():
            raise RuntimeError(
                f"That folder doesn't exist: {cwd}")
        raise RuntimeError(
            "Git is not installed — install it from git-scm.com.")
    except OSError as e:
        raise RuntimeError(f"Couldn't run git: {e}")
    sink = _TailSink()
    stop = threading.Event()
    reader = threading.Thread(target=_drain_tail,
                              args=(proc.stdout, sink, stop),
                              daemon=True)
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
        _finish_readers([reader], (proc.stdout,), stop)
        raise RuntimeError(
            f"'{' '.join(args[:2])}' took too long "
            f"({timeout}s) and was stopped.")
    _finish_readers([reader], (proc.stdout,), stop)
    out = sink.bytes().decode("utf-8", errors="replace").strip()
    return returncode, out[-4000:]


_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

# A credential-bearing URL: scheme://user:password@host/... — the
# password part, masked wherever a URL is echoed (return values, git
# error output, approval cards). The username stays: it identifies
# the account, and only the secret is sensitive.
_CREDENTIAL_URL_RE = re.compile(r"(://[^/\s:@]+:)([^/\s@]+)(@)")


_SENSITIVE_PARAM_RE = re.compile(
    r"([?&](?:token|access_token|refresh_token|api_key|apikey|key|"
    r"secret|password|passwd|auth|signature|sig|code|otp)=)"
    r"[^&\s\"']+", re.IGNORECASE)


def mask_url_credentials(text: str) -> str:
    """Mask secrets in URLs so the text can be echoed into logs,
    observations and approval cards safely: the password in a
    credential-bearing URL (scheme://user:pass@host) AND sensitive
    query parameters (?token=..., ?api_key=... — signed/reset links
    carry those, and they used to be stored verbatim)."""
    masked = _CREDENTIAL_URL_RE.sub(r"\1••••\3", str(text or ""))
    return _SENSITIVE_PARAM_RE.sub(r"\1••••", masked)


def _check_ref(value, what):
    """Remote/branch names must never look like git options — a value
    starting with "-" would be parsed as a flag (argument injection)."""
    value = str(value or "").strip()
    if not _SAFE_REF.match(value) or ".." in value:
        raise ValueError(f"That {what} name doesn't look valid: {value!r}")
    return value


def _check_url(url):
    url = str(url or "").strip()
    if (not url or url.startswith("-") or len(url) > 2048
            or any(ch.isspace() or ord(ch) < 32 for ch in url)):
        raise ValueError("That repo URL doesn't look valid.")
    return url


def _check_path(path):
    path = str(path or "").strip()
    if not path:
        raise ValueError("A folder path is needed.")
    return path


def _run_git(repo_path, args, timeout=180):
    """Run a git command in a repo and return its output (raises on failure)."""
    returncode, out = _run_capture(["git"] + args, repo_path, timeout)
    if returncode != 0:
        # The command line can carry a remote URL (remote set-url) and
        # git's own stderr can echo it back — mask any credentials
        # before the message reaches a log or the agent's observation.
        raise RuntimeError(mask_url_credentials(
            f"git {' '.join(args)} failed:\n{out}"))
    # Success output is masked too: a push/clone can echo the remote
    # URL (with credentials) on the happy path, not only on failure.
    return mask_url_credentials(out) or "(no output)"


def github_init(path: str) -> str:
    """Create a folder (if needed) and init a git repo in it (branch: main)."""
    repo = Path(_check_path(path))
    try:
        repo.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise RuntimeError(f"Couldn't create that folder: {e}")
    out = _run_git(repo, ["init", "-b", "main"])
    return f"{out}\nRepo created: {repo}"


def github_status(path: str) -> str:
    """Short git status of a repo."""
    return _run_git(_check_path(path), ["status", "--short", "--branch"])


def github_remote_add(path: str, url: str, name: str = "origin") -> str:
    """Add a remote (or update it if the name already exists)."""
    path = _check_path(path)
    name = _check_ref(name, "remote")
    url = _check_url(url)
    returncode, _out = _run_capture(
        ["git", "remote", "add", name, url], path, 60)
    if returncode != 0:
        # Remote already exists — just update its URL.
        _run_git(path, ["remote", "set-url", name, url])
        return f"Updated remote '{name}' URL: {mask_url_credentials(url)}"
    return f"Added remote '{name}': {mask_url_credentials(url)}"


def github_add_commit(path: str, message: str) -> str:
    """Stage everything and commit. If nothing changed, says so (not an error)."""
    path = _check_path(path)
    message = str(message or "").strip()[:500] or "Update"
    _run_git(path, ["add", "-A"])
    returncode, out = _run_capture(
        ["git", "commit", "-m", message], path, 180)
    if returncode != 0:
        if "nothing to commit" in out:
            return "Nothing to commit — everything is already committed."
        raise RuntimeError(mask_url_credentials(
            f"git commit failed:\n{out}"))
    return mask_url_credentials(out)


def github_push(path: str, remote: str = "origin", branch: str = "main") -> str:
    """Push to a remote. Uses the user's saved git credentials.

    First push to a new empty GitHub repo: create the empty repo on github.com
    first, then github_remote_add(path, <repo url>), then github_push(path).
    """
    return _run_git(_check_path(path),
                    ["push", "-u", "--", _check_ref(remote, "remote"),
                     _check_ref(branch, "branch")], timeout=300)


def github_clone(url: str, path: str) -> str:
    """Clone a repo to a local folder."""
    url = _check_url(url)
    dest = Path(_check_path(path))
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise RuntimeError(f"Couldn't create the clone folder: {e}")
    returncode, out = _run_capture(
        ["git", "clone", "--", url, str(dest)], dest.parent, 300)
    if returncode != 0:
        raise RuntimeError(mask_url_credentials(
            f"git clone failed:\n{out}"))
    return (f"Cloned: {mask_url_credentials(url)} -> {dest}\n"
            f"{mask_url_credentials(out)}")
