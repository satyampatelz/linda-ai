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
import subprocess
from pathlib import Path


def _git_env():
    """Git must never prompt for a username/password — there is no
    terminal to answer it, so a prompt would hang or fail confusingly
    ("/dev/tty: No such device or address"). Fail fast instead."""
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

# A credential-bearing URL: scheme://user:password@host/... — the
# password part, masked wherever a URL is echoed (return values, git
# error output, approval cards). The username stays: it identifies
# the account, and only the secret is sensitive.
_CREDENTIAL_URL_RE = re.compile(r"(://[^/\s:@]+:)([^/\s@]+)(@)")


def mask_url_credentials(text: str) -> str:
    """Mask the password in a credential-bearing URL so the text can be
    echoed into logs, observations and approval cards safely."""
    return _CREDENTIAL_URL_RE.sub(r"\1••••\3", str(text or ""))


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
    result = subprocess.run(
        ["git"] + args,
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_git_env(),
    )
    out = (result.stdout + result.stderr).strip()[-4000:]
    if result.returncode != 0:
        # The command line can carry a remote URL (remote set-url) and
        # git's own stderr can echo it back — mask any credentials
        # before the message reaches a log or the agent's observation.
        raise RuntimeError(mask_url_credentials(
            f"git {' '.join(args)} failed:\n{out}"))
    return out or "(no output)"


def github_init(path: str) -> str:
    """Create a folder (if needed) and init a git repo in it (branch: main)."""
    repo = Path(_check_path(path))
    repo.mkdir(parents=True, exist_ok=True)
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
    result = subprocess.run(
        ["git", "remote", "add", name, url],
        cwd=str(path),
        capture_output=True,
        text=True,
        timeout=60,
        env=_git_env(),
    )
    if result.returncode != 0:
        # Remote already exists — just update its URL.
        _run_git(path, ["remote", "set-url", name, url])
        return f"Updated remote '{name}' URL: {mask_url_credentials(url)}"
    return f"Added remote '{name}': {mask_url_credentials(url)}"


def github_add_commit(path: str, message: str) -> str:
    """Stage everything and commit. If nothing changed, says so (not an error)."""
    path = _check_path(path)
    message = str(message or "").strip()[:500] or "Update"
    _run_git(path, ["add", "-A"])
    result = subprocess.run(
        ["git", "commit", "-m", message],
        cwd=str(path),
        capture_output=True,
        text=True,
        timeout=180,
        env=_git_env(),
    )
    out = (result.stdout + result.stderr).strip()[-4000:]
    if result.returncode != 0:
        if "nothing to commit" in out:
            return "Nothing to commit — everything is already committed."
        raise RuntimeError(f"git commit failed:\n{out}")
    return out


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
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["git", "clone", "--", url, str(dest)],
        cwd=str(dest.parent),
        capture_output=True,
        text=True,
        timeout=300,
        env=_git_env(),
    )
    out = (result.stdout + result.stderr).strip()[-4000:]
    if result.returncode != 0:
        raise RuntimeError(mask_url_credentials(
            f"git clone failed:\n{out}"))
    return (f"Cloned: {mask_url_credentials(url)} -> {dest}\n"
            f"{mask_url_credentials(out)}")
