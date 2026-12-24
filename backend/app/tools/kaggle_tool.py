"""Kaggle tools — wrapper over the OFFICIAL Kaggle API (kaggle package).

Auth uses the user's own kaggle.json — the standard Kaggle way:
  1. kaggle.com -> Settings -> API -> Create New Token (kaggle.json downloads)
  2. Put it in ~/.kaggle/kaggle.json  (Windows: %USERPROFILE%\\.kaggle\\kaggle.json)
No API key is ever asked for or stored by this code.

Covers: list competitions/datasets, download files, submit to a competition.
"""
import concurrent.futures
import os
import re
from pathlib import Path

# The kaggle package makes its HTTP calls with NO timeout — a stalled
# network used to hang the agent thread forever (Stop is only honoured
# between steps, so the task sat "running" until the server restarted).
# Every API call below runs in a worker thread with this cap; on
# timeout the agent gets a clean error and the stray thread is left to
# finish alone (daemon) instead of blocking the task.
_KAGGLE_CALL_TIMEOUT = 120
# Downloads are the exception: a multi-GB competition/dataset on a
# slow connection legitimately takes far longer than a list/submit
# call, and the 120s cap killed those mid-transfer every time.
_KAGGLE_DOWNLOAD_TIMEOUT = 1800


def _timed(call, what: str, timeout=None):
    """Run one Kaggle API call with a timeout. Returns its result, or
    raises a plain RuntimeError on timeout (the agent loop turns that
    into an observation, not a hang)."""
    if timeout is None:
        timeout = _KAGGLE_CALL_TIMEOUT
    ex = concurrent.futures.ThreadPoolExecutor(
        max_workers=1, thread_name_prefix="linda-kaggle")
    fut = ex.submit(call)
    try:
        return fut.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        ex.shutdown(wait=False, cancel_futures=True)
        # The stray thread may still finish the call — for a submit
        # that means it can land AFTER this error. Say so plainly so
        # the agent checks before retrying instead of double-submitting.
        raise RuntimeError(
            f"Kaggle took too long ({timeout}s) while "
            f"{what}. The call may still complete in the background — "
            f"check Kaggle before retrying (especially a submission).")
    except BaseException as e:
        # kaggle 2.x calls exit(1) on some failures; a SystemExit here
        # would escape the agent loop's `except Exception`, kill the
        # task thread and leave the task "running" forever.
        if isinstance(e, KeyboardInterrupt):
            raise
        raise RuntimeError(f"Kaggle failed while {what}: {e}") from e
    finally:
        # Don't block on shutdown when the call finished: the worker
        # is done and the executor just needs releasing.
        ex.shutdown(wait=False, cancel_futures=True)


def _api():
    """Build an authenticated Kaggle API client (lazy import, clear errors).

    Note: kaggle 2.x calls exit(1) when no credentials exist, which would
    kill the agent thread — so credentials are checked BEFORE authenticate().
    """
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except ImportError:
        raise RuntimeError(
            "The kaggle package is not installed. Run: pip install kaggle"
        )

    kaggle_dir = Path.home() / ".kaggle"
    has_creds = bool(
        os.getenv("KAGGLE_API_TOKEN")
        or (os.getenv("KAGGLE_USERNAME") and os.getenv("KAGGLE_KEY"))
        or (kaggle_dir / "kaggle.json").exists()
        or (kaggle_dir / "access_token").exists()
    )
    if not has_creds:
        raise RuntimeError(
            "Not logged in to Kaggle. Easiest way:\n"
            "  Run in the terminal: kaggle auth login\n"
            "(this signs you in to Kaggle in the browser, then saves the token)\n"
            "Or go to kaggle.com -> Settings -> API -> Create New Token, and\n"
            "put kaggle.json in ~/.kaggle/ "
            "(Windows: C:\\Users\\<you>\\.kaggle\\kaggle.json)"
        )

    api = KaggleApi()
    try:
        _timed(api.authenticate, "signing in to Kaggle")
    except SystemExit:
        raise RuntimeError(
            "Kaggle authentication failed. Run 'kaggle auth login' again, "
            "or download kaggle.json again and put it in ~/.kaggle/."
        )
    except Exception as e:
        raise RuntimeError(f"Kaggle authentication failed: {e}")
    return api


_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _dest(path: str, leaf: str) -> Path:
    """Download destination, always inside the workspace — a path or
    competition/dataset name with "../" must not escape it."""
    from ..config import settings

    if not _SLUG.match(leaf or "") or ".." in leaf:
        raise ValueError(f"That name doesn't look valid: {leaf!r}")
    base = settings.workspace_dir
    dest = (base / str(path or "kaggle_data") / leaf).resolve()
    if not dest.is_relative_to(base):
        raise ValueError("Downloads must stay inside the workspace.")
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _fmt_competitions(items):
    if not items:
        return "No competitions found."
    lines = []
    for c in items[:20]:
        lines.append(
            f"- {getattr(c, 'ref', '?')} | {getattr(c, 'title', '')} | "
            f"deadline: {getattr(c, 'deadline', '')} | "
            f"reward: {getattr(c, 'reward', '')} | "
            f"teams: {getattr(c, 'teamCount', '')}"
        )
    return "\n".join(lines)


def _file_list(dest) -> str:
    """Downloaded file names, capped — a dataset with 100k files
    must not build a megabyte-long result string."""
    names = []
    total = 0
    for p in dest.iterdir():
        total += 1
        if len(names) < 50:
            names.append(p.name)
    out = ", ".join(names)
    if total > len(names):
        out += f", … and {total - len(names)} more"
    return out


def kaggle_list_competitions(search: str = "") -> str:
    """List Kaggle competitions, optionally filtered by a search term."""
    api = _api()
    search = str(search or "").strip()[:200]
    items = _timed(lambda: api.competitions_list(search=search or None),
                   "listing competitions")
    return _fmt_competitions(items)


def kaggle_list_datasets(search: str = "") -> str:
    """List Kaggle datasets, optionally filtered by a search term."""
    api = _api()
    search = str(search or "").strip()[:200]
    items = _timed(lambda: api.dataset_list(search=search or None),
                   "listing datasets")
    if not items:
        return "No datasets found."
    lines = []
    for d in items[:20]:
        lines.append(
            f"- {getattr(d, 'ref', '?')} | {getattr(d, 'title', '')} | "
            f"downloads: {getattr(d, 'downloadCount', '')}")
    return "\n".join(lines)


def kaggle_download_competition(competition: str, path: str = "kaggle_data") -> str:
    """Download a competition's data files into workspace/<path>/."""
    competition = str(competition or "").strip()
    dest = _dest(path, competition)
    api = _api()
    _timed(lambda: api.competition_download_files(
        competition, path=str(dest), quiet=False),
        "downloading competition data",
        timeout=_KAGGLE_DOWNLOAD_TIMEOUT)
    return f"Downloaded: {competition} -> {dest}\nFiles: {_file_list(dest)}"


def kaggle_download_dataset(dataset: str, path: str = "kaggle_data") -> str:
    """Download a dataset into workspace/<path>/<dataset>/ (unzipped)."""
    dataset = str(dataset or "").strip()
    dest = _dest(path, dataset.replace("/", "_"))
    api = _api()
    _timed(lambda: api.dataset_download_files(
        dataset, path=str(dest), unzip=True, quiet=False),
        "downloading dataset", timeout=_KAGGLE_DOWNLOAD_TIMEOUT)
    return f"Downloaded: {dataset} -> {dest}\nFiles: {_file_list(dest)}"


def kaggle_submit(competition: str, file: str, message: str) -> str:
    """Submit a CSV file to a competition. `file` is a workspace-relative path."""
    from ..config import settings

    competition = str(competition or "").strip()
    if not _SLUG.match(competition):
        raise ValueError("That competition name doesn't look valid.")
    target = (settings.workspace_dir / str(file or "")).resolve()
    if not target.is_relative_to(settings.workspace_dir):
        raise ValueError("The submission file must be inside the workspace.")
    if not target.exists():
        raise FileNotFoundError(f"Submission file not found: {file}")
    if not target.is_file():
        raise ValueError(f"'{file}' is a folder, not a submission file.")
    message = str(message or "")[:500]
    api = _api()
    result = _timed(
        lambda: api.competition_submit(str(target), message, competition),
        "submitting to Kaggle")
    return f"Submitted: {competition}\n{result}"
