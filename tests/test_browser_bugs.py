"""Regression tests for Linda's two browser bugs (found 5 Dec 2026 while
filming the demo video, fixed 6 Dec 2026):

  Bug 1 — second browser open fails (400). Two root causes:
    * a cached page was reused without a liveness check, so a dead
      page died on the next goto with "Target page, context or browser
      has been closed";
    * Playwright sync-API objects are pinned to the thread that created
      them, so a browser call from a different uvicorn request thread
      died with "greenlet.error: Cannot switch to a different thread".
  Bug 2 — the panel showed a stale frame: live.png was only rewritten
    on browser steps, so while the agent thought (or the user drove)
    the panel sat on an old frame; after a direct /browser/open it
    showed nothing at all, and after close() the old frame stayed.

Run (venv active, from the project root):
    python tests/test_browser_bugs.py

Exit code 0 = all passed (skips are fine, they print SKIP). Chromium
must be installed; tests SKIP (not fail) when it is not.
"""
import os
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Point all runtime state at temp dirs BEFORE importing the app.
TMP = Path(tempfile.mkdtemp(prefix="linda-browser-bugs-"))
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["WORKSPACE_DIR"] = str(TMP / "workspace")
os.environ["APPROVAL_MODE"] = "auto"
os.environ["BROWSER_HEADLESS"] = "true"
# Settings writes go to a temp .env, never the project's real one.
os.environ["LINDA_ENV_FILE"] = str(TMP / ".env")

from backend.app.config import settings  # noqa: E402
from backend.app.tools.browser_tool import BrowserSession  # noqa: E402

PASSED, FAILED, SKIPPED = [], [], []


class _Skipped(Exception):
    pass


def check(name, fn):
    try:
        fn()
    except _Skipped as e:
        SKIPPED.append(name)
        print(f"SKIP  {name}: {e}")
    except Exception as e:  # noqa: BLE001
        FAILED.append(name)
        print(f"FAIL  {name}: {e}")
    else:
        PASSED.append(name)
        print(f"PASS  {name}")


def skip(name, reason):
    raise _Skipped(reason)


PAGE_ONE = "data:text/html,%3Ch1%3EPage%20One%3C%2Fh1%3E%3Cp%3Efirst%20page%3C%2Fp%3E"
PAGE_TWO = "data:text/html,%3Ch1%3EPage%20Two%3C%2Fh1%3E%3Cp%3Esecond%20page%3C%2Fp%3E"


def _on_thread(fn):
    """Run fn() on a fresh thread and return its result (or raise its
    exception here). Every call gets its own thread — exactly how the
    server behaves, where uvicorn request threads and agent task
    threads take turns calling into the one shared browser session."""
    out = {}

    def run():
        try:
            out["r"] = fn()
        except BaseException as e:  # noqa: BLE001 — re-raised in caller
            out["e"] = e

    t = threading.Thread(target=run)
    t.start()
    t.join(120)
    if t.is_alive():
        raise AssertionError("browser call hung for 120s")
    if "e" in out:
        raise out["e"]
    return out.get("r")


def _open_or_skip(session, url):
    """First open of a test: SKIP (don't fail) when Chromium is not
    installed here at all. Later opens must succeed — a failure there
    is the bug, not a missing binary."""
    try:
        return session.open(url)
    except Exception as e:  # noqa: BLE001
        if "Executable doesn't exist" in str(e):
            session.close()
            skip("browser_bugs", f"Chromium not installed/launchable here: {e}")
        raise


def _live_shot_path():
    return settings.workspace_dir / "screenshots" / "live.png"


# ---------------------------------------------------------------------------
def test_browser_reopen_after_close():
    """Bug 1, core case: open -> close -> open must work, with every
    call coming from a DIFFERENT thread (uvicorn + agent threads in
    production). Before the fix the second open died with
    'Playwright connection closed' / greenlet thread errors."""
    session = BrowserSession()
    try:
        opened = _on_thread(lambda: _open_or_skip(session, PAGE_ONE))
        assert "Page One" in opened, opened[:200]
        assert _on_thread(lambda: session.close()) == "Browser closed."
        opened2 = _on_thread(lambda: session.open(PAGE_TWO))
        assert "Page Two" in opened2, opened2[:200]
        text = _on_thread(lambda: session.read())
        assert "Page Two" in text, text[:200]
    finally:
        _on_thread(lambda: session.close())


def test_browser_concurrent_open():
    """Bug 1, thread-pinning case: several opens fired at once from
    different threads used to fail with 'greenlet.error: Cannot switch
    to a different thread' — all but the one on the owning thread got
    a 400. Every concurrent open must now succeed."""
    session = BrowserSession()
    try:
        _on_thread(lambda: _open_or_skip(session, PAGE_ONE))
        results, errors = [], []

        def open_one(i):
            try:
                url = ("data:text/html,%3Ch1%3EConcurrent%20"
                       f"{i}%3C%2Fh1%3E")
                results.append(session.open(url))
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))

        threads = [threading.Thread(target=open_one, args=(i,))
                   for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(120)
        assert not errors, f"concurrent opens failed: {errors}"
        assert len(results) == 6, f"only {len(results)}/6 opens returned"
        assert all("Opened:" in r for r in results), results
    finally:
        _on_thread(lambda: session.close())


def test_browser_dead_page_relaunch():
    """Bug 1, liveness case: if the page dies out from under the
    session (closed window, crashed Chromium), the next open must
    detect the dead handle and relaunch instead of reusing it."""
    session = BrowserSession()
    try:
        _on_thread(lambda: _open_or_skip(session, PAGE_ONE))
        # (a) Page closed directly — the cached handle is now dead.
        session._run(lambda: session._page.close())
        assert session.live_state()["open"] is False
        opened = _on_thread(lambda: session.open(PAGE_TWO))
        assert "Page Two" in opened, opened[:200]
        # (b) Whole Chromium process killed — same relaunch must work.
        pids = session._leftover_chromium_pids()
        assert pids, "no Chromium process found to kill"
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        deadline = time.time() + 5
        while time.time() < deadline:
            if session.live_state()["open"] is False:
                break
            time.sleep(0.2)
        opened2 = _on_thread(lambda: session.open(PAGE_ONE))
        assert "Page One" in opened2, opened2[:200]
    finally:
        _on_thread(lambda: session.close())


def test_live_shot_refreshes_on_open():
    """Bug 2, open case: opening a page must write live.png right away
    (a direct open used to leave it unwritten, so the panel showed
    nothing until an agent browser step), and opening a different page
    must refresh it. Closing must clear it, so the panel never shows
    an old frame for a closed browser."""
    session = BrowserSession()
    try:
        _on_thread(lambda: _open_or_skip(session, PAGE_ONE))
        shot = _live_shot_path()
        assert shot.exists(), "live.png missing after open"
        assert shot.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
        first = shot.read_bytes()
        first_mtime = shot.stat().st_mtime_ns
        _on_thread(lambda: session.open(PAGE_TWO))
        assert shot.exists(), "live.png missing after second open"
        assert shot.stat().st_mtime_ns > first_mtime, "live.png not rewritten"
        assert shot.read_bytes() != first, "live.png still shows page one"
    finally:
        _on_thread(lambda: session.close())
    assert not _live_shot_path().exists(), "stale live.png left after close"


def test_live_shot_refreshes_while_open():
    """Bug 2, idle case: while a page sits open and nobody takes a
    browser step (agent thinking, user driving), live.png must still
    be re-captured — otherwise the panel's 700 ms poll keeps showing
    the same old frame."""
    session = BrowserSession()
    try:
        _on_thread(lambda: _open_or_skip(session, PAGE_ONE))
        shot = _live_shot_path()
        assert shot.exists(), "live.png missing after open"
        first_mtime = shot.stat().st_mtime_ns
        deadline = time.time() + 10
        refreshed = False
        while time.time() < deadline:
            time.sleep(0.5)
            if shot.stat().st_mtime_ns > first_mtime:
                refreshed = True
                break
        assert refreshed, "live.png was not refreshed within 10s of idle open"
    finally:
        _on_thread(lambda: session.close())


if __name__ == "__main__":
    check("browser_reopen_after_close", test_browser_reopen_after_close)
    check("browser_concurrent_open", test_browser_concurrent_open)
    check("browser_dead_page_relaunch", test_browser_dead_page_relaunch)
    check("live_shot_refreshes_on_open", test_live_shot_refreshes_on_open)
    check("live_shot_refreshes_while_open", test_live_shot_refreshes_while_open)
    print()
    print(f"PASSED {len(PASSED)}  FAILED {len(FAILED)}  SKIPPED {len(SKIPPED)}")
    if FAILED:
        print("failed:", ", ".join(FAILED))
        sys.exit(1)
