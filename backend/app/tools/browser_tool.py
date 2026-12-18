"""Browser tools — Playwright-driven Chromium, inside the chat by default.

PANEL MODE (v0.11, the default): the browser runs headless in the
background and lives INSIDE the chat — the chat shows a live browser
panel with the current page, its URL, and a "Take control" button.
Tap "Take control" and your clicks, typing and scrolling go straight
into the browser (for CAPTCHAs, logins, anything only a human can do);
tap "Give back to Linda" and the agent continues where you left off.
While you have control, the agent waits — it never fights you for the
browser. Change visible/headless from the Settings screen (⚙️) in the
app — no file editing needed: switch to "Visible" and the browser
opens as a real window on screen instead (the panel still works).

The browser uses a PERSISTENT profile (data/browser-profile/, git-ignored):
logins and cookies survive restarts, so once you sign in to Google in the
agent's browser, "Sign in with Google" on other sites just works — no
re-typing passwords every time. First Google sign-in is done once by you,
in the browser panel (Take control) or the visible browser.

The agent drives sites generically: it opens a page, reads its text and
links, and plans the next click/type from what it sees. There are no
hardcoded selectors for any site — see site-profiles.yaml for optional
per-site notes you can fill in yourself.

Honest limits: CAPTCHAs cannot be solved by the agent — the user taps
"Take control" on the browser panel in the chat, solves the CAPTCHA
(or login) there, then taps "Give back to Linda". OTPs CAN be filled
by the agent, two ways:
EMAIL OTPs are read from the user's Gmail and filled automatically
(needs the Gmail setup from GMAIL_SETUP.md); SMS OTPs cannot be read
(Linda has no SMS access), so the agent ASKS the user in chat for the
code (asked in the user's own language) and fills it itself when the code comes
— the user never has to type anything into the browser. A user-provided
code is used once for the fill and never stored, logged, or echoed.
"""
import functools
import logging
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from ..config import settings

logger = logging.getLogger("linda.browser")

MAX_TEXT_CHARS = 8000


class BrowserTimeoutError(ValueError):
    """A browser call did not finish in time — the page's JavaScript
    is wedged (busy loop / hung renderer) and Playwright has no
    timeout for calls like mouse.click / keyboard.type / evaluate,
    so without this the dedicated browser thread (and every panel
    click, agent step and close() queued behind it) hung forever.

    Subclasses ValueError on purpose: the /browser/input endpoint
    surfaces ValueError messages to the panel as a plain 400, so the
    user sees this message instead of a silent hang."""


def _validate_url(url: str) -> str:
    """Normalise a URL for the agent browser.

    http(s), data: and local file: pages (file:/data: are how local
    test/demo pages load). javascript:, chrome:, view-source: etc.
    are refused, and credential files (.env, token.json, SSH keys)
    are never opened. Bare domains get https://."""
    url = str(url or "").strip()
    if not url:
        raise ValueError('browser_open needs a URL: args {"url": "https://..."}')
    if len(url) > 100000:
        raise ValueError("That URL is too long.")
    lowered = url.lower()
    if lowered.startswith("data:"):
        return url
    if lowered.startswith("file://"):
        # Local pages are how test/demo pages load — but file:// used
        # to open ANY local file (/etc/passwd, ~/.bash_history, the
        # token database...), readable through browser_read. Block
        # system files, hidden files/dirs (where credentials live:
        # .ssh, .kaggle, .linda, .env, ...) and known credential
        # filenames, whatever the path. Plain project/demo pages in a
        # normal folder still load.
        from urllib.parse import unquote

        raw_path = unquote(urlsplit(url).path)
        # Resolve symlinks BEFORE judging: an innocent-looking link
        # name must not smuggle a credential file past the checks.
        try:
            resolved = str(Path(raw_path).resolve())
        except (OSError, RuntimeError):
            resolved = raw_path
        path = resolved.lower().replace("\\", "/")
        parts = [p for p in path.split("/") if p]
        name = parts[-1] if parts else ""
        if (path.startswith(("/etc/", "/proc/", "/sys/", "/dev/",
                             "/root/", "/var/log/"))
                or "/.ssh/" in path or "/.kaggle/" in path
                or "/.linda/" in path
                or any(p.startswith(".") for p in parts)
                or name in (".env", "token.json", "client_secret.json",
                            "kaggle.json", "id_rsa", "id_ed25519")
                or name.startswith(("credentials", "token"))
                or any(w in name for w in ("credential", "password",
                                           "passwd", "secret",
                                           "api_key", "apikey"))
                or name.endswith((".db", ".sqlite", ".sqlite3", ".pem",
                                  ".key", ".p12", ".pfx", ".bak",
                                  ".backup", ".old", ".env"))
                or "browser-profile" in path):
            raise ValueError("Credential files can't be opened.")
        return url
    if lowered.startswith(("http://", "https://")):
        parts = urlsplit(url)
        if not parts.netloc:
            raise ValueError("That URL doesn't look complete.")
        if parts.username or parts.password:
            raise ValueError(
                "URLs with an embedded username/password aren't opened.")
        return url
    # Anything else with a scheme (file:, javascript:, ftp:, ...) or a
    # host:port-looking prefix is refused; a bare domain gets https://.
    head = url.split("/", 1)[0]
    if ":" in head and not head.rsplit(":", 1)[1].isdigit():
        raise ValueError(
            "Only http(s) pages can be opened in the browser.")
    if any(ch.isspace() for ch in url):
        raise ValueError("The URL can't contain spaces.")
    return "https://" + url

def _resolve_address_bar(text: str) -> str:
    """Resolve what the user typed in the panel address bar to a URL.

    Address-bar rules (deliberately simple, like a real browser):
    * a full http(s) / data: / file:// URL, or about:blank — used
      as-is, after the same safety checks as the agent's browser_open
      (_validate_url: no javascript:/chrome: schemes, no embedded
      credentials, no credential files);
    * a bare domain ("example.com", "example.com/page") — https://;
    * localhost / 127.0.0.1 (with or without a port) — http://, so a
      local dev server works from the address bar;
    * a known bare site name ("kaggle", "youtube", …) — its home page;
    * anything else — a single word with no dot, or any text with
      spaces — is a search: https://duckduckgo.com/?q=<query>.
    """
    text = str(text or "").strip()
    if not text:
        raise ValueError("Type a website address or a search first.")
    if len(text) > 10000:
        raise ValueError("That address is too long.")
    lowered = text.lower()
    if lowered == "about:blank":
        return "about:blank"
    if lowered.startswith(("http://", "https://", "data:", "file://")):
        return _validate_url(text)
    if any(ch.isspace() for ch in text):
        return "https://duckduckgo.com/?q=" + quote_plus(text)
    # A scheme-looking prefix (javascript:, chrome:, ftp:, …) is
    # refused plainly by _validate_url, never searched or opened.
    # host:port (example.com:8080, localhost:8000) is not a scheme.
    head = text.split("/", 1)[0]
    if ":" in head and not head.split(":", 1)[1][:1].isdigit():
        return _validate_url(text)
    host = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    hostname = host.rsplit(":", 1)[0].lower() if ":" in host else host.lower()
    if hostname in ("localhost", "127.0.0.1"):
        return _validate_url("http://" + text)
    if "." not in hostname:
        known = globals().get("_KNOWN_SITES", {})
        if lowered in known:
            return known[lowered]
        return "https://duckduckgo.com/?q=" + quote_plus(text)
    return _validate_url(text)


# Locators (in order) for finding an OTP field on a page.
_OTP_FIELD_SELECTORS = [
    'input[autocomplete="one-time-code"]',
    'input[name*="otp" i], input[id*="otp" i], input[placeholder*="otp" i]',
    'input[name*="verif" i], input[id*="verif" i], '
    'input[placeholder*="verif" i]',
    'input[name*="code" i][inputmode="numeric"], '
    'input[id*="code" i][inputmode="numeric"]',
]


def _page_is_closed(page) -> bool:
    """True when a real Playwright page is closed. A handle WITHOUT
    is_closed() (a test double / fake page) counts as open — it has no
    liveness to check, and treating it as dead would relaunch a real
    browser underneath it. A check that itself raises also counts as
    dead: the connection is gone."""
    is_closed = getattr(page, "is_closed", None)
    if is_closed is None:
        return False
    try:
        return bool(is_closed())
    except Exception:  # noqa: BLE001 — dead handle
        return True


def _on_browser_thread(fn=None, *, timeout=None):
    """Run a BrowserSession method on the session's dedicated browser
    thread. Playwright's sync API pins its objects to the thread that
    created them — a call from any other thread (a uvicorn request
    thread, an agent task thread) dies with `greenlet.error: Cannot
    switch to a different thread`, which is exactly how the second
    browser open used to fail. Calls already on the browser thread run
    directly, so nested calls (fill_form -> open, user_click ->
    _after_user_input -> live_shot) stay deadlock-free.

    `timeout` bounds how long the CALLER waits (seconds, or a callable
    (self, *args, **kwargs) -> seconds for size-dependent work like
    fill_form). Past it, _run recovers the wedged browser instead of
    hanging forever — see BrowserTimeoutError."""
    def deco(f):
        @functools.wraps(f)
        def wrapper(self, *args, **kwargs):
            limit = (timeout(self, *args, **kwargs)
                     if callable(timeout) else timeout)
            return self._run(lambda: f(self, *args, **kwargs),
                             timeout=limit)
        return wrapper
    return deco(fn) if fn is not None else deco


def _wrap_result(session, value):
    """Wrap a Playwright object coming back from a dispatched call so
    the caller can keep using it from any thread (a Locator from
    page.locator(...), the pages list from context.pages, ...). Plain
    values (str, bool, numbers) pass through untouched; lists/tuples
    are wrapped element-wise."""
    if isinstance(value, (list, tuple)):
        wrapped = [_wrap_result(session, v) for v in value]
        return tuple(wrapped) if isinstance(value, tuple) else wrapped
    if type(value).__module__.split(".")[0] == "playwright":
        return _ThreadSafeHandle(session, lambda v=value: v)
    return value


class _ThreadSafeHandle:
    """Thread-safe view of one Playwright sync-API object (a Page, a
    Context, a Locator, a Mouse, ...). Every attribute read and method
    call is marshalled onto the session's browser thread, so code on
    ANY thread — a uvicorn request thread, an agent task thread, a
    test — can use the handle it got from `session._page` /
    `session._context` without hitting Playwright's thread-pinning
    (`greenlet.error: Cannot switch to a different thread`).

    The target is re-resolved on every access through `get_target`,
    so a handle keeps pointing at the session's CURRENT page/context
    across close + relaunch. Dunder attributes are never dispatched
    (copy/pickle/inspect probes must not touch the browser thread)."""

    def __init__(self, session, get_target):
        object.__setattr__(self, "_session", session)
        object.__setattr__(self, "_get_target", get_target)

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        session = object.__getattribute__(self, "_session")
        get_target = object.__getattribute__(self, "_get_target")
        # Resolve once, on the browser thread, to learn whether this
        # is a method or a plain value.
        value = session._run(lambda: getattr(get_target(), name))
        if callable(value):
            def call(*args, **kwargs):
                def do():
                    return getattr(get_target(), name)(*args, **kwargs)
                return _wrap_result(session, session._run(do))
            return call
        return _wrap_result(session, value)


class BrowserSession:
    """One reusable Chromium window, on a persistent profile. Launched
    lazily on first use; logins survive server restarts.

    Threading: ALL Playwright calls run on one dedicated browser
    thread (see _run / _on_browser_thread). The server otherwise calls
    into this session from many threads — uvicorn request threads for
    /browser/*, one thread per agent task — and sharing Playwright
    objects across them is what broke the second open. The queue also
    serialises concurrent opens, so two simultaneous opens can't race
    on _ensure_page.

    Panel mode (v0.11): the browser runs headless by default and shows
    inside the chat as a live panel. The user can take control of it
    from the panel (clicks/typing/scrolling forwarded here); while
    `user_controlled` is set, the agent waits instead of driving."""

    # The page viewport the panel maps clicks into (CSS pixels).
    VIEWPORT_WIDTH = 1280
    VIEWPORT_HEIGHT = 800

    # How often live.png is re-captured while a page is open, so the
    # panel's 700 ms poll shows a fresh frame even while the agent is
    # thinking (no browser step) or the user is driving.
    LIVE_SHOT_INTERVAL_S = 2.0

    def __init__(self):
        # The REAL handles live in *_impl and are only ever touched on
        # the browser thread. `_page` / `_context` below are properties
        # returning a cached _ThreadSafeHandle, so outside code (the
        # panel endpoints, tests) can hold and use them from any thread.
        self._playwright_impl = None
        self._context_impl = None
        self._page_impl = None
        self._page_proxy = None
        self._page_proxy_impl = None
        self._context_proxy = None
        self._context_proxy_impl = None
        # True while the user is driving the browser from the chat panel.
        self._user_controlled = False
        # Dedicated browser thread (started lazily on first use) + its
        # work queue. _browser_thread_id is the thread Playwright's
        # objects belong to; _run() uses it to skip the queue when
        # already on that thread.
        self._browser_thread = None
        self._browser_thread_id = None
        # True while the browser thread is executing a call. The
        # queue-length check alone missed this: while a long step
        # (30s goto) was RUNNING the queue was empty, so every panel
        # poll queued a live_state behind it — dozens of stale polls
        # replaying before the user's next input could run.
        self._browser_busy = False
        self._browser_queue = queue.Queue()
        # Bumped when a wedged call times out and the browser is
        # force-restarted: calls queued BEFORE the wedge belong to the
        # dead page and are dropped, never replayed into the fresh
        # browser (a stale queued "type" must not land in a new page).
        self._browser_generation = 0
        self._browser_thread_lock = threading.Lock()
        self._refresher_thread = None
        # Tabs: every open page in the context is a tab. Ids are
        # assigned once per page object and stay stable while that
        # page lives; the counter never reuses an id in this session,
        # so a stale id from the panel can never hit a different tab.
        # id(page) -> (page, tab_id): holding the page itself stops
        # Python reusing its id() for a new page while it is a tab.
        self._tab_registry = {}
        self._next_tab_id = 1
        self._last_state = {"open": False, "url": "", "title": "",
                            "user_controlled": False,
                            "tabs": [], "active_tab": None}
        # (page, url) of the last failed navigation. Chromium does
        # not always switch page.url to chrome-error:// on a failed
        # goto — it can keep reporting the PREVIOUS page's URL while
        # showing the error page, so live_state claimed the old page
        # was still open (with the live shot already cleared).
        self._nav_failed = None

    # -- thread-safe handle properties -------------------------------
    # `session._page` / `session._context` return the SAME proxy object
    # while the underlying handle is unchanged (callers may compare
    # with `is`), and None once the browser is closed. Assigning a
    # handle (a test double, or None to clear) stores it as the impl.
    @property
    def _page(self):
        impl = self._page_impl
        if impl is None:
            self._page_proxy = None
            self._page_proxy_impl = None
            return None
        if self._page_proxy is None or self._page_proxy_impl is not impl:
            self._page_proxy = _ThreadSafeHandle(
                self, lambda: self._page_impl)
            self._page_proxy_impl = impl
        return self._page_proxy

    @_page.setter
    def _page(self, value):
        self._page_impl = value
        self._page_proxy = None
        self._page_proxy_impl = None

    @property
    def _context(self):
        impl = self._context_impl
        if impl is None:
            self._context_proxy = None
            self._context_proxy_impl = None
            return None
        if (self._context_proxy is None
                or self._context_proxy_impl is not impl):
            self._context_proxy = _ThreadSafeHandle(
                self, lambda: self._context_impl)
            self._context_proxy_impl = impl
        return self._context_proxy

    @_context.setter
    def _context(self, value):
        self._context_impl = value
        self._context_proxy = None
        self._context_proxy_impl = None

    # -- dedicated browser thread -------------------------------------
    # Default caller wait for one browser call. Generous (a launch +
    # 30s goto + snapshot fits), but finite: a page whose JavaScript
    # busy-loops wedges Playwright calls that have no timeout of
    # their own (mouse.click, keyboard.type, evaluate, title), and
    # one such call used to hang the browser thread — and everything
    # queued behind it, including close() — forever.
    CALL_TIMEOUT_S = 120.0

    def _run(self, fn, timeout=None):
        """Run fn() on the browser thread and return its result (or
        raise its exception in the caller). Past `timeout` seconds
        (default CALL_TIMEOUT_S) the page is treated as wedged: the
        browser is force-restarted and BrowserTimeoutError is raised
        in the caller instead of hanging forever."""
        if threading.get_ident() == self._browser_thread_id:
            return fn()
        self._ensure_browser_thread()
        fut = Future()
        # The timeout must measure EXECUTION, not queue wait: a panel
        # tap queued behind a long legitimate step (fill_form) used
        # to time out and SIGKILL a healthy browser mid-form. A call
        # still queued at its deadline is simply dropped — only a
        # call that STARTED and then wedged triggers recovery.
        state = {"started": threading.Event(), "cancelled": False}
        self._browser_queue.put(
            (fn, fut, self._browser_generation, state))
        limit = timeout if timeout else self.CALL_TIMEOUT_S
        queue_deadline = time.monotonic() + limit
        exec_deadline = None
        while True:
            if fut.done():
                return fut.result()
            now = time.monotonic()
            if exec_deadline is None and state["started"].is_set():
                exec_deadline = now + limit
            if exec_deadline is None and now >= queue_deadline:
                state["cancelled"] = True
                raise BrowserTimeoutError(
                    "The browser is busy with another step, so that "
                    "action was dropped. Please try again.")
            if exec_deadline is not None and now >= exec_deadline:
                break
            time.sleep(0.02)
        if True:
            killed = self._recover_wedged_browser()
            if killed:
                raise BrowserTimeoutError(
                    "The page stopped responding, so the browser was "
                    "restarted (your logins are kept). Please try "
                    "again.")
            raise BrowserTimeoutError(
                "The page stopped responding and the browser could "
                "not be restarted automatically — close and reopen "
                "the browser, or restart Linda.")

    def _recover_wedged_browser(self) -> list:
        """Force-restart a wedged browser: drop every call queued
        before the wedge (generation bump) and kill the Chromium
        processes holding this profile, which makes the stuck
        Playwright call error out and frees the browser thread. The
        next _ensure_page then relaunches on the same profile, so
        cookies/logins survive. Returns the PIDs killed ([] when the
        processes could not be found/killed on this OS — the caller
        still gets a timeout instead of an infinite hang, and queued
        stale calls are still dropped if the thread ever frees)."""
        self._browser_generation += 1
        try:
            pids = self._leftover_chromium_pids()
            if not pids and sys.platform.startswith("win"):
                pids = self._windows_profile_chromium_pids()
        except Exception:  # noqa: BLE001 — recovery is best-effort
            pids = []
        killed = []
        for pid in pids:
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
                killed.append(pid)
            except OSError:
                pass
        logger.warning(
            "Browser call timed out (wedged page?); killed Chromium "
            "pids %s to restart the browser.", killed)
        return killed

    def _windows_profile_chromium_pids(self) -> list:
        """PIDs of chrome.exe processes whose command line carries
        this profile dir (Windows has no /proc for
        _leftover_chromium_pids). Only ever called after a wedge
        timeout; any failure returns [] and the timeout error still
        reaches the caller."""
        try:
            profile = str(self.profile_dir).replace("'", "''")
            script = (
                "Get-CimInstance Win32_Process "
                "-Filter \"Name='chrome.exe'\" | "
                f"Where-Object {{ $_.CommandLine -like '*{profile}*' }} "
                "| Select-Object -ExpandProperty ProcessId")
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True, text=True, timeout=15)
            return [int(line) for line in out.stdout.split()
                    if line.strip().isdigit()]
        except Exception:  # noqa: BLE001 — best-effort recovery only
            return []

    def _ensure_browser_thread(self):
        if (self._browser_thread is not None
                and self._browser_thread.is_alive()):
            return
        with self._browser_thread_lock:
            if (self._browser_thread is not None
                    and self._browser_thread.is_alive()):
                return
            self._browser_thread = threading.Thread(
                target=self._browser_thread_main, name="linda-browser",
                daemon=True)
            self._browser_thread.start()
            if (self._refresher_thread is None
                    or not self._refresher_thread.is_alive()):
                self._refresher_thread = threading.Thread(
                    target=self._live_shot_refresher,
                    name="linda-browser-shot", daemon=True)
                self._refresher_thread.start()

    def _browser_thread_main(self):
        self._browser_thread_id = threading.get_ident()
        while True:
            item = self._browser_queue.get()
            fn, fut, generation = item[0], item[1], item[2]
            state = item[3] if len(item) > 3 else None
            if state is not None and state.get("cancelled"):
                continue  # caller gave up while queued — never run it
            if generation != self._browser_generation:
                # Queued before a wedge recovery: it belongs to the
                # dead page. Drop it instead of replaying stale
                # input into the restarted browser.
                fut.set_exception(BrowserTimeoutError(
                    "The page stopped responding and the browser was "
                    "restarted, so that action was dropped. Please "
                    "try again."))
                continue
            self._browser_busy = True
            if state is not None:
                state["started"].set()
            try:
                fut.set_result(fn())
            except BaseException as e:  # noqa: BLE001 — must reach caller
                fut.set_exception(e)
            finally:
                self._browser_busy = False

    def _live_shot_refresher(self):
        """Re-capture live.png every couple of seconds while a page is
        open. The panel polls /browser/shot, but the file itself used
        to change only on browser steps — so while the agent thought or
        waited, the panel sat on a stale frame. The shot goes through
        the browser queue, so it serialises behind any step in flight
        instead of fighting it."""
        while True:
            time.sleep(self.LIVE_SHOT_INTERVAL_S)
            try:
                if self._page_impl is None:
                    continue
                # Never queue screenshots behind a long browser step —
                # the backlog would replay stale frames for minutes.
                if self._browser_queue.qsize() or self._browser_busy:
                    continue
                self._run(self._refresh_live_shot_if_open, timeout=20)
            except Exception:  # noqa: BLE001 — decoration only, never die
                pass

    def _refresh_live_shot_if_open(self):
        """Screenshot, but only when a live page actually exists. Runs
        on the browser thread (submitted via _run)."""
        self._sync_active_page()
        page = self._page_impl
        if page is None:
            return False
        if _page_is_closed(page):
            return False
        if type(page).__module__.split(".")[0] != "playwright":
            # A test double, not a real browser page: the panel has
            # nothing live to show for it, and a refresher left behind
            # by a finished test must never scribble fake bytes into
            # live.png while other tests run.
            return False
        return self.live_shot()

    def _live_shot_path(self) -> Path:
        return settings.workspace_dir / "screenshots" / "live.png"

    def _reset_handles(self):
        """Drop the Playwright handles, best-effort, and forget them.
        Only ever called on the browser thread (from _ensure_page /
        close), so the calls below can't hit the thread-pinning error.
        Failures are logged, not swallowed silently — a close that
        silently failed used to leave Chromium alive, and the next
        launch then hit the profile lock."""
        if self._context_impl is not None:
            try:
                self._context_impl.close()
            except Exception as e:  # noqa: BLE001
                logger.warning("Could not close browser context: %s", e)
        if self._playwright_impl is not None:
            try:
                self._playwright_impl.stop()
            except Exception as e:  # noqa: BLE001
                logger.warning("Could not stop Playwright: %s", e)
        self._playwright_impl = None
        self._context_impl = None
        self._page_impl = None
        self._nav_failed = None
        # All tabs are gone with the context. The id counter keeps
        # counting up (never reset) so ids are never reused.
        self._tab_registry = {}

    # -- tabs ----------------------------------------------------------
    def _tab_id_for(self, page) -> int:
        """The stable tab id for a page, assigning one on first sight.
        Browser thread only."""
        entry = self._tab_registry.get(id(page))
        if entry is not None and entry[0] is page:
            return entry[1]
        tab_id = self._next_tab_id
        self._next_tab_id += 1
        self._tab_registry[id(page)] = (page, tab_id)
        return tab_id

    def _open_pages(self) -> list:
        """Every live page in the context, in tab order — including
        popups / target=_blank pages a site opened, which Playwright
        already lists in context.pages. Browser thread only."""
        pages = []
        if self._context_impl is not None:
            try:
                pages = list(self._context_impl.pages)
            except Exception:  # noqa: BLE001 — dead context: no tabs
                pages = []
        pages = [p for p in pages if not _page_is_closed(p)]
        active = self._page_impl
        if (active is not None and not _page_is_closed(active)
                and all(p is not active for p in pages)):
            # No context (a test double) or the active page is not in
            # the context list — it is still a tab the panel must show.
            pages.append(active)
        live_ids = {id(p) for p in pages}
        self._tab_registry = {
            pid: entry for pid, entry in self._tab_registry.items()
            if pid in live_ids}
        for page in pages:
            self._tab_id_for(page)
        return pages

    def _sync_active_page(self) -> list:
        """Return the open pages, making sure the active page is one
        of them. If the active tab was closed (by the site, or the
        window), the most recent remaining tab becomes active — the
        agent and the live shot follow it. Browser thread only."""
        pages = self._open_pages()
        if pages and all(p is not self._page_impl for p in pages):
            self._page_impl = pages[-1]
        return pages

    def _set_active_page(self, page):
        """Make `page` the active tab (agent + live shot + panel)."""
        self._page_impl = page
        bring = getattr(page, "bring_to_front", None)
        if bring is not None:
            try:
                bring()
            except Exception:  # noqa: BLE001 — decoration in panel mode
                pass

    def _page_for_tab(self, tab_id) -> object:
        """The open page with this tab id, or None."""
        try:
            wanted = int(tab_id)
        except (TypeError, ValueError):
            return None
        for page in self._open_pages():
            if self._tab_id_for(page) == wanted:
                return page
        return None

    def _leftover_chromium_pids(self):
        """PIDs of Chromium processes still holding this profile dir
        (Linux /proc scan; empty elsewhere). Used after close() to
        verify the browser really went away."""
        try:
            profile = str(self.profile_dir)
            found = []
            for pid in Path("/proc").iterdir():
                if not pid.name.isdigit():
                    continue
                try:
                    cmdline = (pid / "cmdline").read_bytes()
                except Exception:  # noqa: BLE001 — process may be gone
                    continue
                if profile.encode() in cmdline and b"chrome" in cmdline:
                    found.append(int(pid.name))
            return found
        except Exception:  # noqa: BLE001 — /proc missing (not Linux)
            return []

    def _wait_for_browser_exit(self, timeout_s: float = 2.0):
        """Wait briefly for leftover Chromium processes to exit after
        close(). If one survives, the next launch can hit the profile
        lock — say so in the log instead of failing silently."""
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if not self._leftover_chromium_pids():
                return
            time.sleep(0.1)
        logger.warning(
            "Chromium processes still alive after close (pids %s) — "
            "the next launch may hit the profile lock.",
            self._leftover_chromium_pids())

    def _clear_live_shot(self):
        """Remove the stale panel frame so a closed browser never shows
        an old page when the panel opens again."""
        try:
            self._live_shot_path().unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not clear live shot: %s", e)

    @property
    def profile_dir(self) -> Path:
        """Chromium profile dir — cookies/logins live here. Under data/
        (git-ignored), so it never lands in a zip or a repo."""
        return settings.data_dir / "browser-profile"

    def _ensure_page(self):
        """Return a live page, launching Chromium if needed. Runs on
        the browser thread only (callers are @_on_browser_thread).

        A cached page is reused ONLY after a liveness check: a dead
        page (closed window, crashed Chromium) used to be handed back
        and the next goto died with 'Target page, context or browser
        has been closed'. A failed launch gets one short retry — a
        leftover Chromium can still hold the profile lock for a moment
        after a crash or close."""
        if self._page_impl is not None:
            if not _page_is_closed(self._page_impl):
                return self._page_impl
            # The active tab died, but other tabs may still be open —
            # switch to one instead of relaunching under them.
            pages = self._open_pages()
            if pages:
                self._page_impl = pages[-1]
                return self._page_impl
            if self._context_impl is not None:
                try:
                    self._page_impl = self._context_impl.new_page()
                    return self._page_impl
                except Exception:  # noqa: BLE001 — context is dead too
                    pass
            logger.warning("Browser page was dead — relaunching Chromium.")
            self._reset_handles()
        elif self._context_impl is not None:
            # No active page, but the browser is still running (tabs
            # exist, or the last one was closed) — reuse it instead
            # of launching a second Chromium on the same profile.
            pages = self._open_pages()
            if pages:
                self._page_impl = pages[-1]
                return self._page_impl
            try:
                self._page_impl = self._context_impl.new_page()
                return self._page_impl
            except Exception:  # noqa: BLE001 — context is dead
                self._reset_handles()
        from playwright.sync_api import sync_playwright

        last_error = None
        for attempt in (1, 2):
            try:
                self.profile_dir.mkdir(parents=True, exist_ok=True)
                self._playwright_impl = sync_playwright().start()
                self._context_impl = self._playwright_impl.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir),
                    headless=settings.browser_headless,
                    viewport={"width": self.VIEWPORT_WIDTH,
                              "height": self.VIEWPORT_HEIGHT},
                )
                pages = self._context_impl.pages
                self._page_impl = pages[0] if pages else self._context_impl.new_page()
                self._open_pages()  # assign tab ids to restored pages
                return self._page_impl
            except Exception as e:  # noqa: BLE001 — launch can fail many ways
                last_error = e
                self._reset_handles()
                if attempt == 1:
                    time.sleep(1.0)
        raise RuntimeError(
            "Could not launch Chromium. Did you run 'playwright install chromium'? "
            f"Details: {last_error}"
        )

    # -- actions ------------------------------------------------------
    def _snapshot(self, page) -> str:
        """Page text + first links — what the model needs to act next.
        Text is sliced in the page: inner_text("body") on a huge page
        would pull megabytes into memory just to keep 8000 chars."""
        try:
            text = page.evaluate(
                "() => (document.body ? document.body.innerText : '')"
                f".slice(0, {MAX_TEXT_CHARS * 2})")
        except Exception:  # noqa: BLE001 — fall back to the plain read
            text = page.inner_text("body", timeout=5000)
        if not isinstance(text, str):
            text = str(text or "")
        try:
            links = page.eval_on_selector_all(
                "a[href]",
                "els => els.slice(0, 30).map(a => (a.innerText.trim() || a.href).slice(0, 80) + ' -> ' + a.href)",
            )
        except Exception:  # noqa: BLE001 — links are a bonus; a page
            # whose link list can't be read (navigated away mid-read,
            # closed page) must not fail an otherwise good open/click.
            links = []
        out = text[:MAX_TEXT_CHARS]
        if links:
            out += "\n\nLinks (first 30):\n" + "\n".join(links)
        return out

    @_on_browser_thread
    def open(self, url: str) -> str:
        url = _validate_url(url)
        # The ACTIVE tab: if the user switched tabs while driving,
        # the agent continues in the tab they left active.
        page = self._ensure_page()
        try:
            page.goto(url, timeout=30000)
        except Exception as e:  # noqa: BLE001 — navigation can fail many ways
            self._nav_failed = (page, page.url or "")
            # Drop the stale panel frame: the browser is now on Chrome's
            # error page, whose screenshot comes out blank in headless
            # Chromium — showing a blank (or the previous page's) frame
            # as "live" would be worse than showing nothing. The panel
            # hides (live_state reports a chrome-error page as not open)
            # and the clear error below is what the user/agent sees.
            self._clear_live_shot()
            # Plain English, and honest about what failed: the browser
            # launched fine, the SITE didn't load. (The old message
            # reached the agent/UI as a raw Playwright error, and the
            # /browser/open endpoint reported "the browser didn't
            # start" for a dead site.)
            if "Timeout" in type(e).__name__:
                raise RuntimeError(
                    f"Couldn't open {url} — the site took too long to "
                    "load. Check your connection and try again."
                )
            raise RuntimeError(
                f"Couldn't open {url} — the site didn't load. Check the "
                "address and your connection, then try again."
            )
        self._nav_failed = None
        page.wait_for_timeout(1200)
        # Refresh the panel frame right away: a direct open
        # (/browser/open) used to leave live.png unwritten, so
        # the panel showed nothing — or an old frame — until the agent
        # happened to take a browser step.
        self.live_shot()
        # Include the page snapshot: with only "Opened: <title>" the model
        # has nothing to act on and often finishes right after opening.
        return f"Opened: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    def _nav_failed_for(self, page) -> bool:
        """True when `page` is showing a navigation error page,
        including the stale-URL case (see _nav_failed). Clears
        itself once the page moves to a different URL."""
        if self._nav_failed is None:
            return False
        failed_page, failed_url = self._nav_failed
        if failed_page is not page:
            return False
        try:
            current = page.url or ""
        except Exception:  # noqa: BLE001
            current = ""
        if current != failed_url and not current.startswith(
                "chrome-error://"):
            self._nav_failed = None
            return False
        return True

    @_on_browser_thread(timeout=45)
    def read(self) -> str:
        page = self._ensure_page()
        if (page.url or "").startswith("chrome-error://") \
                or self._nav_failed_for(page):
            # The last page didn't load — say so plainly instead of
            # returning an empty page the model can't act on.
            return ("The browser is showing an error page — the last "
                    "page didn't load. Open a working URL with "
                    "browser_open.")
        return f"Page: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    def _follow_popup(self, before_ids):
        """If a click/keypress opened a new tab (target=_blank,
        popup), make it active and return it — otherwise the agent
        keeps reading the old page while the real result sits in a
        tab it never looks at. Returns the active page."""
        for candidate in self._open_pages():
            if id(candidate) not in before_ids:
                self._set_active_page(candidate)
                return candidate
        return self._page_impl

    @_on_browser_thread(timeout=45)
    def click(self, selector: str) -> str:
        page = self._ensure_page()
        before = {id(p) for p in self._open_pages()}
        # Playwright accepts CSS selectors and "text=..." out of the box.
        page.click(selector, timeout=8000)
        page.wait_for_timeout(1000)
        page = self._follow_popup(before) or page
        return (
            f"Clicked: {selector} — now on page: {page.title()} ({page.url})"
            f"\n\n{self._snapshot(page)}"
        )

    @_on_browser_thread(timeout=30)
    def type(self, selector: str, text: str) -> str:
        page = self._ensure_page()
        try:
            page.fill(selector, text, timeout=8000)
        except Exception:
            # If fill doesn't work (non-input element), click + type instead.
            page.click(selector, timeout=8000)
            page.keyboard.type(text)
        # The typed text is never echoed back: it is often a password
        # (or a code), and this string lands in the step log + UI.
        return f"Typed {len(text)} characters into {selector}"

    @_on_browser_thread(timeout=30)
    def press(self, key: str) -> str:
        page = self._ensure_page()
        before = {id(p) for p in self._open_pages()}
        page.keyboard.press(key)
        page.wait_for_timeout(800)
        page = self._follow_popup(before) or page
        return f"Pressed key: {key} — now on page: {page.title()} ({page.url})"

    @_on_browser_thread(timeout=20)
    def scroll(self) -> str:
        page = self._ensure_page()
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(600)
        return "Scrolled down."

    def _shots_dir(self):
        """workspace/screenshots, refusing a symlinked dir that
        points outside the workspace (same guard as chat uploads)."""
        shots_dir = settings.workspace_dir / "screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        if not shots_dir.resolve().is_relative_to(settings.workspace_dir):
            raise ValueError(
                "The screenshots folder points outside the workspace.")
        return shots_dir

    @staticmethod
    def _shot(page, path, timeout_ms: int):
        """page.screenshot with a bound — the default (30s) let one
        wedged page stall the panel/agent far longer than a frame is
        worth. The TypeError fallback keeps minimal test doubles
        (screenshot(path=...) only) working."""
        try:
            page.screenshot(path=str(path), timeout=timeout_ms)
        except TypeError:
            page.screenshot(path=str(path))

    @_on_browser_thread(timeout=30)
    def screenshot(self, name: str = "shot.png") -> str:
        page = self._ensure_page()
        shots_dir = self._shots_dir()
        safe = "".join(
            ch if ch.isalnum() or ch in "._-" else "_"
            for ch in Path(str(name or "shot.png")).name) or "shot.png"
        if not safe.endswith(".png"):
            safe += ".png"
        path = shots_dir / safe
        self._shot(page, path, timeout_ms=15000)
        return f"Screenshot saved: {path}"

    @_on_browser_thread(timeout=20)
    def live_shot(self) -> bool:
        """Capture the current page to screenshots/live.png for the chat's
        live browser view (the small browser window inside the chat).
        Best-effort and silent: returns False instead of raising, because a
        failed screenshot must never break the task. A failure is logged
        at debug — silently returning False used to leave a stale frame
        on the panel with no trace of why."""
        try:
            # Always the ACTIVE tab: if it was closed, follow the
            # remaining tab instead of screenshotting a dead page.
            self._sync_active_page()
            page = self._page_impl
            if page is None or _page_is_closed(page):
                return False
            shots_dir = self._shots_dir()
            self._shot(page, shots_dir / "live.png", timeout_ms=8000)
            return True
        except Exception as e:  # noqa: BLE001 — live view is decoration, not the task
            logger.debug("live_shot failed: %s", e)
            return False

    # -- user control (in-chat browser panel, v0.11) -------------------
    # The chat's browser panel can hand the browser to the user: while
    # `user_controlled` is set, the panel forwards the user's clicks,
    # typing and scrolling into the page, and the agent waits (agent.py
    # polls is_user_controlled() before every browser step). Coordinates
    # are in the 1280x800 viewport space — the UI maps its displayed
    # image size onto that.
    @_on_browser_thread(timeout=15)
    def take_control(self) -> dict:
        """Hand the browser to the user (panel "Take control")."""
        self._user_controlled = True
        return self.live_state()

    @_on_browser_thread(timeout=15)
    def release_control(self) -> dict:
        """Give the browser back to the agent ("Give back to Linda")."""
        self._user_controlled = False
        return self.live_state()

    def is_user_controlled(self) -> bool:
        # Plain attribute read on purpose: the agent's wait loop polls
        # this often, and a bool read needs no browser-thread hop.
        return self._user_controlled

    @_on_browser_thread(timeout=15)
    def live_state(self) -> dict:
        """Panel state: is a page open, where is it, who is driving,
        and every open tab. Never raises — the panel polls this every
        second. A dead page reports open=False (it used to report
        open=True on a stale handle, so the panel kept polling a shot
        that would never refresh); a chrome-error page (last open
        failed) also reports open=False, so the panel hides instead
        of showing a "chrome-error://..." URL bar with a blank frame.

        Shape (open/url/title/user_controlled kept for older panels):
        {"open", "url", "title", "user_controlled",
         "tabs": [{"id", "url", "title", "active"}],
         "active_tab": id | None}
        url/title describe the ACTIVE tab."""
        state = {
            "open": False,
            "url": "",
            "title": "",
            "user_controlled": self._user_controlled,
            "tabs": [],
            "active_tab": None,
        }
        try:
            pages = self._sync_active_page()
        except Exception:  # noqa: BLE001 — panel poll must never raise
            pages = []
        for page in pages:
            try:
                tab_url = page.url or ""
            except Exception:  # noqa: BLE001 — mid-navigation/closed
                tab_url = ""
            try:
                tab_title = page.title() or ""
            except Exception:  # noqa: BLE001 — mid-navigation/closed
                tab_title = ""
            is_active = page is self._page_impl
            state["tabs"].append({
                "id": self._tab_id_for(page),
                # Capped: the panel polls this every second, and a
                # page title/URL can be arbitrarily long.
                "url": tab_url[:2048],
                "title": tab_title[:300],
                "active": is_active,
            })
            if is_active:
                state["active_tab"] = self._tab_id_for(page)
                # A chrome-error page is not a page: the last open
                # failed, and the panel must hide instead of showing
                # a "chrome-error://chromewebdata/" URL bar with a
                # blank/stale frame. The browser (and its tab list)
                # stays alive for the next open / retry.
                if not tab_url.startswith("chrome-error://") \
                        and not self._nav_failed_for(page):
                    state["open"] = True
                    state["url"] = tab_url[:2048]
                    state["title"] = tab_title[:300]
        self._last_state = dict(state)
        return state

    def _after_user_input(self):
        """Let the page react, then refresh the panel's live frame."""
        try:
            if self._page_impl is not None:
                self._page_impl.wait_for_timeout(350)
        except Exception:  # noqa: BLE001
            pass
        self.live_shot()

    @_on_browser_thread(timeout=20)
    def user_click(self, x: float, y: float) -> str:
        """A click from the panel, in 1280x800 viewport coordinates.
        A click that opens a new tab (target=_blank / popup) switches
        to it, like a real browser."""
        page = self._ensure_page()
        before = {id(p) for p in self._open_pages()}
        page.mouse.click(float(x), float(y))
        self._repair_click_focus(page, float(x), float(y))
        self._after_user_input()
        for candidate in self._open_pages():
            if id(candidate) not in before:
                self._set_active_page(candidate)
                self.live_shot()
                break
        return f"Clicked at ({int(x)}, {int(y)})."

    @staticmethod
    def _repair_click_focus(page, x: float, y: float):
        """Focus the editable field under a panel click when the
        click itself did not focus anything.

        Real pages break plain mouse.click focus three ways, and the
        user's next keystrokes then vanish into <body>: a wrapper
        that preventDefault()s mousedown (custom/Material fields), an
        overlay/label layer covering the input, and a click on the
        wrapper's padding just beside the input. When focus is
        already in an editable (or an iframe, whose inner field the
        click focused), do nothing. Otherwise focus the nearest
        editable at/under the click point (within 24px, so clicking
        a modal's text never steals focus to a far-off field)."""
        evaluate = getattr(page, "evaluate", None)
        if evaluate is None:
            return  # test double — nothing to focus
        try:
            evaluate(
                """([x, y]) => {
                  const editable = (el) => {
                    if (!el || el.disabled) return false;
                    if (el.isContentEditable) return true;
                    const t = (el.tagName || '').toLowerCase();
                    if (t === 'textarea' || t === 'select') return true;
                    if (t === 'input') return !['hidden', 'submit',
                      'button', 'reset', 'checkbox', 'radio', 'file',
                      'image'].includes((el.type || 'text').toLowerCase());
                    return false;
                  };
                  const ae = document.activeElement;
                  if (editable(ae) || (ae && ae.tagName === 'IFRAME'))
                    return false;
                  const near = (el) => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0 &&
                      x >= r.left - 24 && x <= r.right + 24 &&
                      y >= r.top - 24 && y <= r.bottom + 24;
                  };
                  for (const layer of document.elementsFromPoint(x, y)) {
                    const cands = editable(layer) ? [layer]
                      : (layer.querySelectorAll
                         ? layer.querySelectorAll(
                             'input, textarea, select, [contenteditable]')
                         : []);
                    for (const c of cands) {
                      if (editable(c) && near(c)) {
                        c.focus();
                        try {
                          const n = (c.value || '').length;
                          c.setSelectionRange(n, n);
                        } catch (e) { /* select/contenteditable */ }
                        return true;
                      }
                    }
                  }
                  return false;
                }""",
                [x, y])
        except Exception:  # noqa: BLE001 — click may have navigated
            pass

    @_on_browser_thread(timeout=20)
    def user_type(self, text: str) -> str:
        """Text typed in the panel's typing row, sent as keystrokes."""
        page = self._ensure_page()
        page.keyboard.type(str(text))
        self._after_user_input()
        return f"Typed {len(str(text))} characters."

    @_on_browser_thread(timeout=20)
    def user_key(self, key: str) -> str:
        """A single key from the panel (Enter, Tab, Escape, …)."""
        page = self._ensure_page()
        page.keyboard.press(str(key))
        self._after_user_input()
        return f"Pressed key: {key}."

    @_on_browser_thread(timeout=20)
    def user_scroll(self, dy: float) -> str:
        """Mouse-wheel scroll from the panel (dy in CSS pixels)."""
        page = self._ensure_page()
        page.mouse.wheel(0, float(dy))
        self._after_user_input()
        return "Scrolled."

    # -- user navigation + tabs (full-screen browser panel) ------------
    # Same control gate as click/type/key/scroll: the endpoint only
    # forwards these while the user has control.
    @_on_browser_thread(timeout=60)
    def user_navigate(self, text: str) -> str:
        """Address bar: go to a typed address/search in the active tab
        (see _resolve_address_bar for the rules)."""
        url = _resolve_address_bar(text)
        page = self._ensure_page()
        try:
            page.goto(url, timeout=30000)
        except Exception:  # noqa: BLE001 — navigation can fail many ways
            self._nav_failed = (page, page.url or "")
            self._clear_live_shot()
            raise ValueError(
                f"Couldn't open {url[:200]} — the site didn't load. "
                "Check the address and your connection, then try again.")
        self._nav_failed = None
        self._after_user_input()
        return f"Opened: {page.url}"

    @_on_browser_thread(timeout=30)
    def user_back(self) -> str:
        page = self._ensure_page()
        try:
            page.go_back(timeout=15000)
        except Exception:  # noqa: BLE001 — no history / load failure
            pass
        self._after_user_input()
        return "Went back."

    @_on_browser_thread(timeout=30)
    def user_forward(self) -> str:
        page = self._ensure_page()
        try:
            page.go_forward(timeout=15000)
        except Exception:  # noqa: BLE001 — no history / load failure
            pass
        self._after_user_input()
        return "Went forward."

    @_on_browser_thread(timeout=60)
    def user_reload(self) -> str:
        page = self._ensure_page()
        try:
            page.reload(timeout=30000)
        except Exception:  # noqa: BLE001 — load failure: stay put
            pass
        self._after_user_input()
        return "Reloaded."

    @_on_browser_thread(timeout=60)
    def user_new_tab(self, text: str = "") -> str:
        """Open a new tab and make it active. With no address it is a
        blank tab (about:blank) for the address bar to fill; with an
        address it goes straight there (same rules as navigate)."""
        url = _resolve_address_bar(text) if str(text or "").strip() else ""
        self._ensure_page()
        if self._context_impl is None:
            raise ValueError("The browser isn't open yet.")
        page = self._context_impl.new_page()
        self._set_active_page(page)
        self._tab_id_for(page)
        if url and url != "about:blank":
            try:
                page.goto(url, timeout=30000)
                self._nav_failed = None
            except Exception:  # noqa: BLE001 — keep the tab, say so
                self._nav_failed = (page, page.url or "")
                self._clear_live_shot()
                raise ValueError(
                    f"Couldn't open {url[:200]} — the site didn't load. "
                    "Check the address and your connection, then try "
                    "again.")
        self._after_user_input()
        return f"New tab: {page.url or 'about:blank'}"

    @_on_browser_thread(timeout=20)
    def user_close_tab(self, tab_id) -> str:
        """Close one tab. Closing the active tab activates its
        neighbour (next, else previous); closing the LAST tab opens
        a fresh blank tab so the browser stays usable."""
        pages = self._sync_active_page()
        page = self._page_for_tab(tab_id)
        if page is None:
            raise ValueError("That tab is already closed.")
        index = pages.index(page)
        was_active = page is self._page_impl
        try:
            page.close()
        except Exception:  # noqa: BLE001 — already gone is fine
            pass
        remaining = self._open_pages()
        if not remaining:
            if self._context_impl is not None:
                try:
                    fresh = self._context_impl.new_page()
                except Exception:  # noqa: BLE001 — context died too
                    self._page_impl = None
                    raise ValueError(
                        "That was the last tab and the browser "
                        "closed — open a page to start again.")
                self._set_active_page(fresh)
                self._tab_id_for(fresh)
            else:
                # No real browser behind this page (test double):
                # nothing to reopen a blank tab in.
                self._page_impl = None
        elif was_active:
            neighbour = remaining[min(index, len(remaining) - 1)]
            self._set_active_page(neighbour)
        self.live_shot()
        return "Tab closed."

    @_on_browser_thread(timeout=15)
    def user_switch_tab(self, tab_id) -> str:
        """Make a tab active — the agent and the live shot follow."""
        page = self._page_for_tab(tab_id)
        if page is None:
            raise ValueError("That tab is already closed.")
        self._set_active_page(page)
        self.live_shot()
        return f"Switched to tab: {page.url or 'about:blank'}"

    # -- form filling -------------------------------------------------
    def _find_field(self, page, field: dict):
        """Locate one form field by label, name, or placeholder (in that
        order). Returns a Playwright locator, or None when nothing
        visible matches. Never raises."""
        # Model-supplied args: a numeric label/name must degrade to
        # "field not found", not an AttributeError tool failure.
        label = str(field.get("label") or "").strip()
        name = str(field.get("name") or "").strip()
        placeholder = str(field.get("placeholder") or "").strip()

        candidates = []
        if label:
            try:
                candidates.append(page.get_by_label(label, exact=False))
            except Exception:
                pass
        if name:
            safe = name.replace("'", "\\'")
            candidates.append(page.locator(
                f"input[name='{safe}'], textarea[name='{safe}'], "
                f"select[name='{safe}']"))
        if placeholder:
            safe = placeholder.replace("'", "\\'")
            candidates.append(page.locator(
                f"input[placeholder*='{safe}'], "
                f"textarea[placeholder*='{safe}']"))
        for loc in candidates:
            try:
                first = loc.first
                if first.count() and first.is_visible():
                    return first
            except Exception:
                continue
        return None

    @_on_browser_thread(timeout=lambda self, url, fields, submit=True:
                       min(300, 90 + 10 * len(fields or [])))
    def fill_form(self, url: str, fields: list, submit: bool = True) -> str:
        """Open a page, fill a form, optionally submit it.

        `fields` is a list of dicts, each with a "value" and at least one
        of "label" / "name" / "placeholder" to find the field, plus an
        optional "type" ("select" / "checkbox" / anything else = text).
        Returns a plain summary of what was filled, what was skipped,
        and where the page ended up. Field VALUES are echoed back only
        truncated (passwords etc. stay out of long logs)."""
        page = self._ensure_page()
        self.open(url)
        filled, skipped = [], []
        last_loc = None
        for field in (fields or [])[:50]:
            if not isinstance(field, dict) or "value" not in field:
                skipped.append("(invalid field — no value)")
                continue
            ident = str(field.get("label") or field.get("name")
                        or field.get("placeholder") or "?")[:80]
            loc = self._find_field(page, field)
            if loc is None:
                skipped.append(f"{ident} (field not found)")
                continue
            ftype = str(field.get("type") or "").strip().lower()
            value = field["value"]
            try:
                # Explicit 8s timeouts (not Playwright's 30s default):
                # up to 50 fields × a hung field must never stall the
                # agent loop for 25 minutes on one form.
                if ftype == "select":
                    try:
                        loc.select_option(value=str(value), timeout=8000)
                    except Exception:
                        loc.select_option(label=str(value), timeout=8000)
                elif ftype == "checkbox":
                    if value in (True, "true", "yes", "1", 1):
                        loc.check(timeout=8000)
                    else:
                        loc.uncheck(timeout=8000)
                else:
                    loc.fill(str(value), timeout=8000)
                filled.append(ident)
                last_loc = loc
            except Exception as e:  # noqa: BLE001
                # No str(e): Playwright call logs can echo the value
                # being filled (often a password) into the step log.
                skipped.append(
                    f"{ident} (could not fill: {type(e).__name__})")
        submitted = ""
        if submit:
            try:
                btn = page.locator(
                    "button[type=submit], input[type=submit]").first
                if btn.count() and btn.is_visible():
                    btn.click(timeout=8000)
                    submitted = " Submit button clicked."
                elif last_loc is not None:
                    last_loc.press("Enter")
                    submitted = " Pressed Enter (no submit button found)."
                else:
                    submitted = " No submit button found."
                page.wait_for_timeout(1500)
            except Exception as e:  # noqa: BLE001
                submitted = (f" Error while submitting: "
                             f"{type(e).__name__}.")
        summary = [f"Form opened: {page.title()} ({page.url})."]
        if filled:
            summary.append(f"Filled: {', '.join(filled)}.")
        if skipped:
            summary.append(f"Skipped: {'; '.join(skipped)}.")
        if submitted:
            summary.append(submitted.strip())
        return " ".join(summary)

    # -- OTP auto-fill ------------------------------------------------
    def _find_otp_field(self, page):
        """Find the OTP input on the current page. Returns (locator, kind)
        where kind is 'single' or 'boxes' (multi-box OTP), or (None, None).
        Never raises."""
        for selector in _OTP_FIELD_SELECTORS:
            try:
                loc = page.locator(selector).first
                if loc.count() and loc.is_visible():
                    return loc, "single"
            except Exception:
                continue
        # Multi-box OTP: several single-char inputs in a row.
        try:
            boxes = page.locator('input[maxlength="1"]')
            if boxes.count() >= 4:
                return boxes, "boxes"
        except Exception:
            pass
        return None, None

    @_on_browser_thread(timeout=90)
    def fill_otp(self, sender: str = "", minutes: int = 10,
                 code: str | None = None) -> str:
        """Fill the OTP on the current page. Two sources:

        * `code` given — a code the USER just typed in chat (an SMS OTP
          the agent asked for). It is used directly, Gmail is never
          consulted, and it is used once for this fill and never stored,
          logged, or echoed back anywhere.
        * `code` omitted — read the code from the user's Gmail (email
          OTPs only; `sender` is the site the OTP came from,
          e.g. 'Internshala'; only emails from the last `minutes`
          minutes count).

        The code itself is NEVER echoed back in the result, whatever
        the source. The page stays open in the persistent browser
        session — the agent must NOT close the browser while waiting
        for the user to send an SMS code, or the OTP page is gone."""
        page = self._ensure_page()
        loc, kind = self._find_otp_field(page)
        if loc is None:
            return ("No OTP field found on this page — first look at the "
                    "page with browser_read, or get to the step where the OTP "
                    "appears, then try again.")
        if code is not None:
            code = str(code).strip()
            if not code.isdigit() or not 4 <= len(code) <= 8:
                return ("That code doesn't look right — it should be a 4 to "
                        "8 digit number. Ask the user for it again (in your "
                        "finish answer, in the user's language).")
            source = "code from the user"
        else:
            from . import gmail_tool

            try:
                code = gmail_tool.get_otp_code(sender, minutes=minutes)
            except RuntimeError as e:
                return (f"Couldn't read Gmail to find the OTP ({e}). "
                        "Ask the user for the code in chat instead, "
                        "then fill it with browser_fill_otp.")
            if not code:
                return (
                    f"No OTP email from '{sender}' in the last {minutes} "
                    f"minutes — this looks like an SMS OTP, which Gmail "
                    f"can't provide. Ask the user for the code in chat: in "
                    f"your finish answer, ask for the SMS OTP in the user's "
                    f"language — and don't close the browser, the OTP page "
                    f"will stay open. When the user sends the code, fill it "
                    f"yourself with browser_fill_otp."
                )
            source = f"taken from '{sender}'s email"
        try:
            if kind == "boxes":
                digits = list(code)[: loc.count()]
                for i, digit in enumerate(digits):
                    # Explicit timeout (not Playwright's 30s default):
                    # 8 boxes × a hung box must not stall the loop.
                    loc.nth(i).fill(digit, timeout=8000)
            else:
                loc.fill(code, timeout=8000)
        except Exception as e:  # noqa: BLE001
            # No str(e): a Playwright call log must never carry the
            # code into the step result / UI.
            return ("Could not fill the code into the OTP field "
                    f"({type(e).__name__}). Look at the page with "
                    "browser_read and try again.")
        return (f"OTP filled ({len(code)}-digit code, {source}). Now "
                f"click Verify/Submit, or tell me and I'll click it.")

    @_on_browser_thread(timeout=30)
    def close(self) -> str:
        """Close the browser window. Runs on the browser thread, so the
        context/playwright teardown happens on the thread that created
        the objects — a close() from any other thread used to die
        inside Playwright and get swallowed here, leaving Chromium
        alive to block the next launch with a profile lock. After
        closing, verify the browser process really went away and drop
        the stale panel frame, so the panel never shows an old page
        for a closed browser."""
        # Closing the persistent context also closes its browser; the
        # profile dir (logins/cookies) stays on disk for next time.
        self._reset_handles()
        self._user_controlled = False
        self._wait_for_browser_exit()
        self._clear_live_shot()
        return "Browser closed."


# One shared session for the whole agent run.
browser = BrowserSession()


def live_shot_url() -> str:
    """Fresh screenshot of the agent's browser for the in-chat live view.

    Returns the (cache-busted) URL the UI should load, or "" when there is
    no open page to show. Called by the agent after every browser step.
    """
    if browser.live_shot():
        return f"/browser/shot?t={int(time.time() * 1000)}"
    return ""


# -- Panel control (used by the /browser/state|control|input endpoints) ---
def live_state() -> dict:
    """Current panel state (open/url/title/user_controlled).

    The panel polls this every second; while a long browser step is
    queued/running, answer from the last known state instead of
    piling poll requests onto the browser queue."""
    if browser._browser_queue.qsize() or browser._browser_busy:
        state = dict(browser._last_state)
        state.setdefault("tabs", [])
        state.setdefault("active_tab", None)
        state["user_controlled"] = browser.is_user_controlled()
        return state
    return browser.live_state()


def take_control() -> dict:
    """Hand the browser to the user from the chat panel. The flag
    flips immediately (the agent's wait loop sees it at once) even
    while a browser step is still finishing."""
    browser._user_controlled = True
    return live_state()


def release_control() -> dict:
    """Give the browser back to the agent."""
    browser._user_controlled = False
    return live_state()


def is_user_controlled() -> bool:
    return browser.is_user_controlled()


def user_input(kind: str, x: float = 0, y: float = 0, text: str = "",
               key: str = "", dy: float = 0,
               tab_id: int | None = None) -> str:
    """Forward one panel interaction into the page. The endpoint only
    calls this while the user has control.

    Kinds: click / type / key / scroll (in-page), plus navigation —
    navigate (text = address-bar text), back, forward, reload,
    new_tab (text = optional address, blank tab when empty),
    close_tab and switch_tab (tab_id = the tab; x is accepted as a
    fallback tab id for older panels)."""
    if kind == "click":
        return browser.user_click(
            max(0.0, min(1280.0, float(x or 0))),
            max(0.0, min(800.0, float(y or 0))))
    if kind == "type":
        return browser.user_type(str(text or "")[:10000])
    if kind == "key":
        return browser.user_key(str(key or "")[:100])
    if kind == "scroll":
        return browser.user_scroll(
            max(-10000.0, min(10000.0, float(dy or 0))))
    if kind == "navigate":
        return browser.user_navigate(str(text or "")[:10000])
    if kind == "back":
        return browser.user_back()
    if kind == "forward":
        return browser.user_forward()
    if kind == "reload":
        return browser.user_reload()
    if kind == "new_tab":
        return browser.user_new_tab(str(text or "")[:10000])
    if kind in ("close_tab", "switch_tab"):
        wanted = tab_id if tab_id is not None else x
        try:
            wanted = int(wanted)
        except (TypeError, ValueError):
            wanted = 0
        if wanted < 1:
            raise ValueError("Which tab? No tab id was sent.")
        if kind == "close_tab":
            return browser.user_close_tab(wanted)
        return browser.user_switch_tab(wanted)
    raise ValueError(f"Unknown browser input type: {kind!r}")


# -- Plain functions the agent calls --------------------------------------
# Small models sometimes guess a wrong arg name ("link" for "url",
# "element" for "selector"). The wrappers below accept the common aliases
# (and ignore unknown extras) so one guessed name doesn't waste a step.
_KNOWN_SITES = {
    "kaggle": "https://www.kaggle.com",
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "internshala": "https://internshala.com",
}


def browser_open(url: str = "", link: str = "", website: str = "",
                 address: str = "", href: str = "", site: str = "",
                 page: str = "", domain: str = "", **_extra) -> str:
    """Open a URL in the browser (shown live in the chat panel)."""
    target = (url or link or website or address or href
              or site or page or domain).strip()
    if not target:
        raise ValueError('browser_open needs a URL: args {"url": "https://..."}')
    # A bare site name ("kaggle") maps to its home page.
    target = _KNOWN_SITES.get(target.lower(), target)
    return browser.open(target)


def browser_read(**_extra) -> str:
    """Read the current page's text plus its first 30 links."""
    return browser.read()


def browser_click(selector: str = "", element: str = "", target: str = "",
                  text: str = "", **_extra) -> str:
    """Click something: a CSS selector ('button.submit') or text ('text=Login')."""
    sel = selector or element or target
    if not sel and text:
        sel = f"text={text}"
    if not sel:
        raise ValueError('browser_click needs args {"selector": "text=Login"}')
    return browser.click(str(sel)[:500])


def browser_type(selector: str = "", text: str = "", value: str = "",
                 element: str = "", **_extra) -> str:
    """Type text into a field (CSS selector, e.g. 'input[name=q]')."""
    sel = selector or element
    if not sel:
        raise ValueError('browser_type needs args {"selector": "...", "text": "..."}')
    return browser.type(str(sel)[:500], str(text or value or "")[:10000])


def browser_press(key: str = "", keys: str = "", **_extra) -> str:
    """Press a keyboard key, e.g. 'Enter', 'Tab', 'Escape'."""
    k = key or keys
    if not k:
        raise ValueError('browser_press needs args {"key": "Enter"}')
    return browser.press(str(k)[:100])


def browser_scroll(**_extra) -> str:
    """Scroll the page down."""
    return browser.scroll()


def browser_screenshot(name: str = "shot.png", **_extra) -> str:
    """Save a screenshot to workspace/screenshots/."""
    return browser.screenshot(name)


def browser_fill_form(url: str = "", fields: list | None = None,
                      submit: bool = True, link: str = "", **_extra) -> str:
    """Open a page, fill a form, optionally submit it. fields: a list of
    {"label"|"name"|"placeholder", "value", "type"?} dicts."""
    if isinstance(submit, str):
        submit = submit.strip().lower() not in ("false", "no", "off", "0", "")
    return browser.fill_form(url or link, fields or [],
                             submit=bool(submit))


def browser_fill_otp(sender: str = "", minutes: int = 10,
                     code: str | None = None, **_extra) -> str:
    """Fill the OTP on the current page. No `code`: read it from Gmail
    (email OTPs only — `sender` = the site, e.g. 'Internshala'). `code`
    given: fill the user-provided code directly (SMS OTP the user just
    typed in chat) — Gmail is never consulted, and the code is used
    once and never stored, logged, or echoed."""
    return browser.fill_otp(sender, minutes=minutes, code=code)


def browser_close(**_extra) -> str:
    """Close the browser window."""
    return browser.close()
