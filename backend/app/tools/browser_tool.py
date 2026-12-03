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
import re
import time
from pathlib import Path

from ..config import settings

MAX_TEXT_CHARS = 8000

# Locators (in order) for finding an OTP field on a page.
_OTP_FIELD_SELECTORS = [
    'input[autocomplete="one-time-code"]',
    'input[name*="otp" i], input[id*="otp" i], input[placeholder*="otp" i]',
    'input[name*="verif" i], input[id*="verif" i], '
    'input[placeholder*="verif" i]',
    'input[name*="code" i][inputmode="numeric"], '
    'input[id*="code" i][inputmode="numeric"]',
]


class BrowserSession:
    """One reusable Chromium window, on a persistent profile. Launched
    lazily on first use; logins survive server restarts.

    Panel mode (v0.11): the browser runs headless by default and shows
    inside the chat as a live panel. The user can take control of it
    from the panel (clicks/typing/scrolling forwarded here); while
    `user_controlled` is set, the agent waits instead of driving."""

    # The page viewport the panel maps clicks into (CSS pixels).
    VIEWPORT_WIDTH = 1280
    VIEWPORT_HEIGHT = 800

    def __init__(self):
        self._playwright = None
        self._context = None
        self._page = None
        # True while the user is driving the browser from the chat panel.
        self._user_controlled = False

    @property
    def profile_dir(self) -> Path:
        """Chromium profile dir — cookies/logins live here. Under data/
        (git-ignored), so it never lands in a zip or a repo."""
        return settings.data_dir / "browser-profile"

    def _ensure_page(self):
        if self._page is not None:
            return self._page
        from playwright.sync_api import sync_playwright

        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            self._playwright = sync_playwright().start()
            self._context = self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=settings.browser_headless,
                viewport={"width": self.VIEWPORT_WIDTH,
                          "height": self.VIEWPORT_HEIGHT},
            )
            pages = self._context.pages
            self._page = pages[0] if pages else self._context.new_page()
        except Exception as e:
            raise RuntimeError(
                "Could not launch Chromium. Did you run 'playwright install chromium'? "
                f"Details: {e}"
            )
        return self._page

    # -- actions ------------------------------------------------------
    def _snapshot(self, page) -> str:
        """Page text + first links — what the model needs to act next."""
        text = page.inner_text("body")
        links = page.eval_on_selector_all(
            "a[href]",
            "els => els.slice(0, 30).map(a => (a.innerText.trim() || a.href).slice(0, 80) + ' -> ' + a.href)",
        )
        out = text[:MAX_TEXT_CHARS]
        if links:
            out += "\n\nLinks (first 30):\n" + "\n".join(links)
        return out

    def open(self, url: str) -> str:
        page = self._ensure_page()
        if not url.startswith(("http://", "https://", "file://", "data:")):
            url = "https://" + url
        page.goto(url, timeout=30000)
        page.wait_for_timeout(1200)
        # Include the page snapshot: with only "Opened: <title>" the model
        # has nothing to act on and often finishes right after opening.
        return f"Opened: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    def read(self) -> str:
        page = self._ensure_page()
        return f"Page: {page.title()} ({page.url})\n\n{self._snapshot(page)}"

    def click(self, selector: str) -> str:
        page = self._ensure_page()
        # Playwright accepts CSS selectors and "text=..." out of the box.
        page.click(selector, timeout=8000)
        page.wait_for_timeout(1000)
        return (
            f"Clicked: {selector} — now on page: {page.title()} ({page.url})"
            f"\n\n{self._snapshot(page)}"
        )

    def type(self, selector: str, text: str) -> str:
        page = self._ensure_page()
        try:
            page.fill(selector, text, timeout=8000)
        except Exception:
            # If fill doesn't work (non-input element), click + type instead.
            page.click(selector, timeout=8000)
            page.keyboard.type(text)
        return f"Typed '{text[:60]}' into {selector}"

    def press(self, key: str) -> str:
        page = self._ensure_page()
        page.keyboard.press(key)
        page.wait_for_timeout(800)
        return f"Pressed key: {key} — now on page: {page.title()} ({page.url})"

    def scroll(self) -> str:
        page = self._ensure_page()
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(600)
        return "Scrolled down."

    def screenshot(self, name: str = "shot.png") -> str:
        page = self._ensure_page()
        shots_dir = settings.workspace_dir / "screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        safe = Path(name).name or "shot.png"
        if not safe.endswith(".png"):
            safe += ".png"
        path = shots_dir / safe
        page.screenshot(path=str(path))
        return f"Screenshot saved: {path}"

    def live_shot(self) -> bool:
        """Capture the current page to screenshots/live.png for the chat's
        live browser view (the small browser window inside the chat).
        Best-effort and silent: returns False instead of raising, because a
        failed screenshot must never break the task."""
        try:
            page = self._page
            if page is None:
                return False
            shots_dir = settings.workspace_dir / "screenshots"
            shots_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shots_dir / "live.png"))
            return True
        except Exception:  # noqa: BLE001 — live view is decoration, not the task
            return False

    # -- user control (in-chat browser panel, v0.11) -------------------
    # The chat's browser panel can hand the browser to the user: while
    # `user_controlled` is set, the panel forwards the user's clicks,
    # typing and scrolling into the page, and the agent waits (agent.py
    # polls is_user_controlled() before every browser step). Coordinates
    # are in the 1280x800 viewport space — the UI maps its displayed
    # image size onto that.
    def take_control(self) -> dict:
        """Hand the browser to the user (panel "Take control")."""
        self._user_controlled = True
        return self.live_state()

    def release_control(self) -> dict:
        """Give the browser back to the agent ("Give back to Linda")."""
        self._user_controlled = False
        return self.live_state()

    def is_user_controlled(self) -> bool:
        return self._user_controlled

    def live_state(self) -> dict:
        """Panel state: is a page open, where is it, who is driving.
        Never raises — the panel polls this every second."""
        state = {
            "open": self._page is not None,
            "url": "",
            "title": "",
            "user_controlled": self._user_controlled,
        }
        if self._page is not None:
            try:
                state["url"] = self._page.url or ""
                state["title"] = self._page.title() or ""
            except Exception:  # noqa: BLE001 — page may be mid-navigation
                pass
        return state

    def _after_user_input(self):
        """Let the page react, then refresh the panel's live frame."""
        try:
            self._page.wait_for_timeout(350)
        except Exception:  # noqa: BLE001
            pass
        self.live_shot()

    def user_click(self, x: float, y: float) -> str:
        """A click from the panel, in 1280x800 viewport coordinates."""
        page = self._ensure_page()
        page.mouse.click(float(x), float(y))
        self._after_user_input()
        return f"Clicked at ({int(x)}, {int(y)})."

    def user_type(self, text: str) -> str:
        """Text typed in the panel's typing row, sent as keystrokes."""
        page = self._ensure_page()
        page.keyboard.type(str(text))
        self._after_user_input()
        return f"Typed {len(str(text))} characters."

    def user_key(self, key: str) -> str:
        """A single key from the panel (Enter, Tab, Escape, …)."""
        page = self._ensure_page()
        page.keyboard.press(str(key))
        self._after_user_input()
        return f"Pressed key: {key}."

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
        for field in fields or []:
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
                if ftype == "select":
                    try:
                        loc.select_option(value=str(value))
                    except Exception:
                        loc.select_option(label=str(value))
                elif ftype == "checkbox":
                    if value in (True, "true", "yes", "1", 1):
                        loc.check()
                    else:
                        loc.uncheck()
                else:
                    loc.fill(str(value))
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
                    loc.nth(i).fill(digit)
            else:
                loc.fill(code)
        except Exception as e:
            return f"Could not fill the code into the OTP field: {e}"
        return (f"OTP filled ({len(code)}-digit code, {source}). Now "
                f"click Verify/Submit, or tell me and I'll click it.")

    def close(self) -> str:
        # Closing the persistent context also closes its browser; the
        # profile dir (logins/cookies) stays on disk for next time.
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
        self._playwright = None
        self._context = None
        self._page = None
        self._user_controlled = False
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
    """Current panel state (open/url/title/user_controlled)."""
    return browser.live_state()


def take_control() -> dict:
    """Hand the browser to the user from the chat panel."""
    return browser.take_control()


def release_control() -> dict:
    """Give the browser back to the agent."""
    return browser.release_control()


def is_user_controlled() -> bool:
    return browser.is_user_controlled()


def user_input(kind: str, x: float = 0, y: float = 0, text: str = "",
               key: str = "", dy: float = 0) -> str:
    """Forward one panel interaction into the page. The endpoint only
    calls this while the user has control."""
    if kind == "click":
        return browser.user_click(x, y)
    if kind == "type":
        return browser.user_type(text)
    if kind == "key":
        return browser.user_key(key)
    if kind == "scroll":
        return browser.user_scroll(dy)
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
    return browser.click(sel)


def browser_type(selector: str = "", text: str = "", value: str = "",
                 element: str = "", **_extra) -> str:
    """Type text into a field (CSS selector, e.g. 'input[name=q]')."""
    sel = selector or element
    if not sel:
        raise ValueError('browser_type needs args {"selector": "...", "text": "..."}')
    return browser.type(sel, text or value)


def browser_press(key: str = "", keys: str = "", **_extra) -> str:
    """Press a keyboard key, e.g. 'Enter', 'Tab', 'Escape'."""
    k = key or keys
    if not k:
        raise ValueError('browser_press needs args {"key": "Enter"}')
    return browser.press(k)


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
    return browser.fill_form(url or link, fields or [], submit=submit)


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
