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
import queue
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from urllib.parse import urlsplit

from ..config import settings

logger = logging.getLogger("linda.browser")

MAX_TEXT_CHARS = 8000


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

        path = unquote(urlsplit(url).path).lower().replace("\\", "/")
        parts = [p for p in path.split("/") if p]
        name = parts[-1] if parts else ""
        if (path.startswith(("/etc/", "/proc/", "/sys/", "/dev/",
                             "/root/", "/var/log/"))
                or "/.ssh/" in path or "/.kaggle/" in path
                or "/.linda/" in path
                or any(p.startswith(".") for p in parts)
                or name in (".env", "token.json", "client_secret.json",
                            "kaggle.json", "id_rsa", "id_ed25519")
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


def _on_browser_thread(fn):
    """Run a BrowserSession method on the session's dedicated browser
    thread. Playwright's sync API pins its objects to the thread that
    created them — a call from any other thread (a uvicorn request
    thread, an agent task thread) dies with `greenlet.error: Cannot
    switch to a different thread`, which is exactly how the second
    browser open used to fail. Calls already on the browser thread run
    directly, so nested calls (fill_form -> open, user_click ->
    _after_user_input -> live_shot) stay deadlock-free."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        return self._run(lambda: fn(self, *args, **kwargs))
    return wrapper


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
        self._browser_queue = queue.Queue()
        self._browser_thread_lock = threading.Lock()
        self._refresher_thread = None
        self._last_state = {"open": False, "url": "", "title": "",
                            "user_controlled": False}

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
    def _run(self, fn):
        """Run fn() on the browser thread and return its result (or
        raise its exception in the caller)."""
        if threading.get_ident() == self._browser_thread_id:
            return fn()
        self._ensure_browser_thread()
        fut = Future()
        self._browser_queue.put((fn, fut))
        return fut.result()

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
            fn, fut = self._browser_queue.get()
            try:
                fut.set_result(fn())
            except BaseException as e:  # noqa: BLE001 — must reach caller
                fut.set_exception(e)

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
                if self._browser_queue.qsize():
                    continue
                self._run(self._refresh_live_shot_if_open)
            except Exception:  # noqa: BLE001 — decoration only, never die
                pass

    def _refresh_live_shot_if_open(self):
        """Screenshot, but only when a live page actually exists. Runs
        on the browser thread (submitted via _run)."""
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
            logger.warning("Browser page was dead — relaunching Chromium.")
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
        page = self._ensure_page()
        try:
            page.goto(url, timeout=30000)
        except Exception as e:  # noqa: BLE001 — navigation can fail many ways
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
        page.wait_for_timeout(1200)
        # Refresh the panel frame right away: a direct open (bookmark
        # "reopen", /browser/open) used to leave live.png unwritten, so
        # the panel showed nothing — or an old frame — until the agent
        # happened to take a browser step.
        self.live_shot()
        # Include the page snapshot: with only "Opened: <title>" the model
        # has nothing to act on and often finishes right after opening.
        return f"Opened: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    @_on_browser_thread
    def read(self) -> str:
        page = self._ensure_page()
        if (page.url or "").startswith("chrome-error://"):
            # The last page didn't load — say so plainly instead of
            # returning an empty page the model can't act on.
            return ("The browser is showing an error page — the last "
                    "page didn't load. Open a working URL with "
                    "browser_open.")
        return f"Page: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    @_on_browser_thread
    def click(self, selector: str) -> str:
        page = self._ensure_page()
        # Playwright accepts CSS selectors and "text=..." out of the box.
        page.click(selector, timeout=8000)
        page.wait_for_timeout(1000)
        return (
            f"Clicked: {selector} — now on page: {page.title()} ({page.url})"
            f"\n\n{self._snapshot(page)}"
        )

    @_on_browser_thread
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

    @_on_browser_thread
    def press(self, key: str) -> str:
        page = self._ensure_page()
        page.keyboard.press(key)
        page.wait_for_timeout(800)
        return f"Pressed key: {key} — now on page: {page.title()} ({page.url})"

    @_on_browser_thread
    def scroll(self) -> str:
        page = self._ensure_page()
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(600)
        return "Scrolled down."

    @_on_browser_thread
    def screenshot(self, name: str = "shot.png") -> str:
        page = self._ensure_page()
        shots_dir = settings.workspace_dir / "screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(
            ch if ch.isalnum() or ch in "._-" else "_"
            for ch in Path(str(name or "shot.png")).name) or "shot.png"
        if not safe.endswith(".png"):
            safe += ".png"
        path = shots_dir / safe
        page.screenshot(path=str(path))
        return f"Screenshot saved: {path}"

    @_on_browser_thread
    def live_shot(self) -> bool:
        """Capture the current page to screenshots/live.png for the chat's
        live browser view (the small browser window inside the chat).
        Best-effort and silent: returns False instead of raising, because a
        failed screenshot must never break the task. A failure is logged
        at debug — silently returning False used to leave a stale frame
        on the panel with no trace of why."""
        try:
            page = self._page_impl
            if page is None:
                return False
            shots_dir = settings.workspace_dir / "screenshots"
            shots_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shots_dir / "live.png"))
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
    @_on_browser_thread
    def take_control(self) -> dict:
        """Hand the browser to the user (panel "Take control")."""
        self._user_controlled = True
        return self.live_state()

    @_on_browser_thread
    def release_control(self) -> dict:
        """Give the browser back to the agent ("Give back to Linda")."""
        self._user_controlled = False
        return self.live_state()

    def is_user_controlled(self) -> bool:
        # Plain attribute read on purpose: the agent's wait loop polls
        # this often, and a bool read needs no browser-thread hop.
        return self._user_controlled

    @_on_browser_thread
    def live_state(self) -> dict:
        """Panel state: is a page open, where is it, who is driving.
        Never raises — the panel polls this every second. A dead page
        reports open=False (it used to report open=True on a stale
        handle, so the panel kept polling a shot that would never
        refresh); a chrome-error page (last open failed) also reports
        open=False, so the panel hides instead of showing a
        "chrome-error://..." URL bar with a blank frame."""
        state = {
            "open": False,
            "url": "",
            "title": "",
            "user_controlled": self._user_controlled,
        }
        if self._page_impl is not None:
            try:
                if not _page_is_closed(self._page_impl):
                    url = self._page_impl.url or ""
                    # A chrome-error page is not a page: the last open
                    # failed, and the panel must hide instead of showing
                    # a "chrome-error://chromewebdata/" URL bar with a
                    # blank/stale frame. The browser itself stays alive
                    # for the next open.
                    if not url.startswith("chrome-error://"):
                        state["open"] = True
                        state["url"] = url
                        state["title"] = self._page_impl.title() or ""
            except Exception:  # noqa: BLE001 — page may be mid-navigation
                pass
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

    @_on_browser_thread
    def user_click(self, x: float, y: float) -> str:
        """A click from the panel, in 1280x800 viewport coordinates."""
        page = self._ensure_page()
        page.mouse.click(float(x), float(y))
        self._after_user_input()
        return f"Clicked at ({int(x)}, {int(y)})."

    @_on_browser_thread
    def user_type(self, text: str) -> str:
        """Text typed in the panel's typing row, sent as keystrokes."""
        page = self._ensure_page()
        page.keyboard.type(str(text))
        self._after_user_input()
        return f"Typed {len(str(text))} characters."

    @_on_browser_thread
    def user_key(self, key: str) -> str:
        """A single key from the panel (Enter, Tab, Escape, …)."""
        page = self._ensure_page()
        page.keyboard.press(str(key))
        self._after_user_input()
        return f"Pressed key: {key}."

    @_on_browser_thread
    def user_scroll(self, dy: float) -> str:
        """Mouse-wheel scroll from the panel (dy in CSS pixels)."""
        page = self._ensure_page()
        page.mouse.wheel(0, float(dy))
        self._after_user_input()
        return "Scrolled."

    # -- form filling -------------------------------------------------
    def _find_field(self, page, field: dict):
        """Locate one form field by label, name, or placeholder (in that
        order). Returns a Playwright locator, or None when nothing
        visible matches. Never raises."""
        label = (field.get("label") or "").strip()
        name = (field.get("name") or "").strip()
        placeholder = (field.get("placeholder") or "").strip()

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

    @_on_browser_thread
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
            ident = (field.get("label") or field.get("name")
                     or field.get("placeholder") or "?")
            loc = self._find_field(page, field)
            if loc is None:
                skipped.append(f"{ident} (field not found)")
                continue
            ftype = (field.get("type") or "").strip().lower()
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
            except Exception as e:
                skipped.append(f"{ident} (could not fill: {e})")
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
            except Exception as e:
                submitted = f" Error while submitting: {e}."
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

    @_on_browser_thread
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

            code = gmail_tool.get_otp_code(sender, minutes=minutes)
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
        except Exception as e:
            return f"Could not fill the code into the OTP field: {e}"
        return (f"OTP filled ({len(code)}-digit code, {source}). Now "
                f"click Verify/Submit, or tell me and I'll click it.")

    @_on_browser_thread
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
    if browser._browser_queue.qsize():
        state = dict(browser._last_state)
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
               key: str = "", dy: float = 0) -> str:
    """Forward one panel interaction into the page. The endpoint only
    calls this while the user has control."""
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
