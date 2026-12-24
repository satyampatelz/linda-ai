"""Health checks — the Status panel in the app.

Each check returns a dict:
  {"id", "label", "status", "detail", "hint"}
status is "ok" | "fail" | "skip" (skip = not relevant right now, e.g. an
optional feature that isn't set up). Every failed check carries a
short English "how to fix it" hint. Nothing here ever raises — a check
that itself errors reports "fail" with a hint.

The Gemini key check validates with a tiny models-list call (no generation,
no quota burned). Its result is cached for 60 seconds so the panel can be
re-opened without re-hitting Google.
"""
import hashlib
import shutil
import threading
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import settings

# When this process started — recorded once at import, so the Health
# panel can show uptime. started_at is UTC ISO-8601; uptime_seconds is
# derived from the monotonic clock (immune to wall-clock changes).
_PROCESS_STARTED_AT = datetime.now(timezone.utc)
_PROCESS_STARTED_MONOTONIC = time.monotonic()

_PROVIDER_KEY_CACHE = {"at": 0.0, "provider": None, "result": None,
                       "fingerprint": None}
_PROVIDER_KEY_LOCK = threading.Lock()
_PROVIDER_KEY_CACHE_TTL = 60.0

CHECK_TIMEOUT = 5  # seconds per network check — the panel must stay snappy


def _check(check_id, label, status, detail="", hint=""):
    return {
        "id": check_id,
        "label": label,
        "status": status,  # ok | fail | skip
        "detail": detail,
        "hint": hint,
    }


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------
def check_provider_key():
    """The ACTIVE provider's key, set + valid (Settings "Test key"
    logic, reused). The result is cached for 60 seconds so the panel
    can be re-opened without re-hitting the provider. The check id is
    "<provider>_key" — "gemini_key" while Gemini is the provider."""
    from . import brain
    from .config import PROVIDERS

    provider = settings.provider
    if provider not in PROVIDERS:
        return _check(
            "provider_key", "Brain provider", "fail",
            f"Unknown provider '{provider}'.",
            "Pick a provider from the list in Settings (⚙️).")
    label = settings.provider_label()
    check_id = f"{provider}_key"
    check_label = f"{label} key set + valid"
    if not settings.active_key():
        return _check(
            check_id, check_label, "fail",
            f"{label} key not set.",
            f"Add a {label} key in Settings (⚙️) — get one at "
            f"{PROVIDERS[provider]['key_hint']}.",
        )
    # Fingerprint (never the key itself): a key/model change must not
    # serve the previous key's cached verdict for up to a minute.
    fingerprint = hashlib.sha256(
        f"{provider}|{settings.active_key()}|{settings.active_model()}"
        .encode()).hexdigest()
    now = time.monotonic()
    cached = _PROVIDER_KEY_CACHE["result"]
    if (cached is not None
            and _PROVIDER_KEY_CACHE["provider"] == provider
            and _PROVIDER_KEY_CACHE["fingerprint"] == fingerprint
            and now - _PROVIDER_KEY_CACHE["at"] < _PROVIDER_KEY_CACHE_TTL):
        return cached
    # One test call at a time — parallel panel opens share the result.
    with _PROVIDER_KEY_LOCK:
        cached = _PROVIDER_KEY_CACHE["result"]
        if (cached is not None
                and _PROVIDER_KEY_CACHE["fingerprint"] == fingerprint
                and time.monotonic() - _PROVIDER_KEY_CACHE["at"]
                < _PROVIDER_KEY_CACHE_TTL):
            return cached
        ok, message = brain.test_provider(provider, timeout=CHECK_TIMEOUT)
    if ok:
        # The test message itself (it says whether the selected
        # model was verified in the provider's list, or only the
        # key) — not a blanket "key valid, model X" claim.
        result = _check(check_id, check_label, "ok", message)
    else:
        result = _check(
            check_id, check_label, "fail",
            message,
            f"Check the {label} key in Settings (⚙️) — get a new key at "
            f"{PROVIDERS[provider]['key_hint']}.",
        )
    _PROVIDER_KEY_CACHE["at"] = time.monotonic()
    _PROVIDER_KEY_CACHE["provider"] = provider
    _PROVIDER_KEY_CACHE["fingerprint"] = fingerprint
    _PROVIDER_KEY_CACHE["result"] = result
    return result


def check_gemini_key():
    """Backwards-compatible name — the provider check above covers
    Gemini too when Gemini is the active provider."""
    return check_provider_key()


def check_git(repo_dir=None):
    """Git installed + identity configured. Identity is read as the
    EFFECTIVE config (repo-local, then global) in the project folder:
    the old check read --global only, so a user with identity set
    per-repo (common on shared machines) got a false "not configured"
    even though git commit worked fine. repo_dir is injectable so
    tests can point it at a temp repo."""
    from .config import BASE_DIR

    if not shutil.which("git"):
        return _check(
            "git", "Git installed + configured", "fail",
            "Git not found.",
            "Install Git from git-scm.com, then set your name and email in "
            "the terminal (see the hint below).",
        )
    try:
        name = subprocess.run(
            ["git", "config", "user.name"],
            cwd=str(repo_dir or BASE_DIR),
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        email = subprocess.run(
            ["git", "config", "user.email"],
            cwd=str(repo_dir or BASE_DIR),
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return _check(
            "git", "Git installed + configured", "fail",
            "Couldn't read the Git config.",
            "Run in the terminal: 'git config --global user.name \"Your Name\"' and "
            "'git config --global user.email \"you@email.com\"'.",
        )
    if name and email:
        return _check(
            "git", "Git installed + configured", "ok",
            f"{name} <{email}>",
        )
    return _check(
        "git", "Git installed + configured", "fail",
        "Git is there, but name/email aren't set.",
        "Run this in the terminal: git config --global user.name \"Your Name\" "
        "and git config --global user.email \"you@email.com\"",
    )


def check_chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return _check(
            "chromium", "Playwright Chromium installed", "fail",
            "Playwright package not found.",
            "Run setup again (setup.bat or bash setup.sh).",
        )
    try:
        with sync_playwright() as p:
            exe = Path(p.chromium.executable_path)
    except Exception:  # noqa: BLE001 — executable_path raises when missing
        return _check(
            "chromium", "Playwright Chromium installed", "fail",
            "Chromium browser not downloaded.",
            "Run in the terminal (venv active): playwright install chromium",
        )
    if exe.exists():
        return _check(
            "chromium", "Playwright Chromium installed", "ok",
            "Browser is ready.",
        )
    return _check(
        "chromium", "Playwright Chromium installed", "fail",
        "Chromium browser not downloaded.",
        "Run in the terminal (venv active): playwright install chromium",
    )


def check_messaging(platform: str):
    """WhatsApp / Instagram auto-reply readiness. OFF is a "skip"
    (messaging is optional — no setup failure). ON but anything
    missing — token, target id, verify token OR app secret, even
    all of them — is a "fail" with a hint: the user asked for
    replies and none can go out. The ON/OFF state comes from the
    SQLite control table (v0.7) — the user flips it by talking to
    Linda in chat, not from Settings."""
    from .messaging import store as messaging_store

    if platform == "whatsapp":
        enabled = messaging_store.get_platform_enabled("whatsapp")
        token = settings.whatsapp_token
        target = settings.whatsapp_phone_number_id
        target_name = "phone number ID"
        verify = settings.whatsapp_verify_token
        secret = settings.whatsapp_app_secret
        label = "WhatsApp auto-reply"
        setup_hint = ("Steps are in MESSAGING_SETUP.md: add the WhatsApp "
                      "product in the Meta app, then say in chat 'watch my "
                      "WhatsApp messages' — put the token + IDs in the "
                      "secure box (or in .env by hand).")
    else:
        enabled = messaging_store.get_platform_enabled("instagram")
        token = settings.instagram_token
        target = settings.instagram_page_id
        target_name = "page ID"
        verify = settings.instagram_verify_token
        secret = settings.instagram_app_secret
        label = "Instagram auto-reply"
        setup_hint = ("Steps are in MESSAGING_SETUP.md: make Instagram a "
                      "Business/Creator account, link it to a Facebook Page, "
                      "then say in chat 'watch my Instagram messages' — put "
                      "the token + IDs in the secure box (or in .env by hand).")

    check_id = f"{platform}_autoreply"
    if not enabled:
        pretty = {"whatsapp": "WhatsApp", "instagram": "Instagram"}.get(
            platform, platform.capitalize())
        return _check(check_id, label, "skip",
                      "Auto-reply is off — say in chat "
                      f"'watch my {pretty} messages' to turn "
                      "it on.")
    # All four are required for a reply to actually happen: token +
    # target id to send, verify token for Meta to deliver at all,
    # app secret because unsigned deliveries are refused while
    # auto-reply is on (fail closed). Enabled-but-partial is a
    # fail — including enabled with NOTHING set, which used to
    # report "skip / not set up" while the user believed it was on.
    missing = [name for name, v in (("token", token),
                                    (target_name, target),
                                    ("verify token", verify),
                                    ("app secret", secret)) if not v]
    if missing:
        return _check(
            check_id, label, "fail",
            f"Auto-reply is ON but setup is incomplete — missing: "
            f"{', '.join(missing)}. No replies will go out until "
            f"these are added (secure box).",
            setup_hint,
        )
    detail = "Ready — incoming DMs will be answered automatically."
    return _check(check_id, label, "ok", detail)


def check_whatsapp_autoreply():
    return check_messaging("whatsapp")


def check_instagram_autoreply():
    return check_messaging("instagram")


def check_gmail():
    """Gmail read access (v0.8). Optional, so "not set up at all" is a
    skip, not a failure. client_secret present but no token = the user
    started the setup and did not finish the one-time auth. A token
    file that exists but doesn't parse (or has no usable credential
    in it) is a FAIL, not an "ok": the old check only asked whether
    the file exists, so a corrupt token.json showed "Gmail connected"
    while every Gmail call failed with "not configured"."""
    from .gmail.client import (has_client_secret, is_configured,
                               token_is_usable)

    if is_configured():
        if token_is_usable():
            return _check(
                "gmail", "Gmail connected", "ok",
                "token.json is ready — Linda can read emails.",
            )
        return _check(
            "gmail", "Gmail connected", "fail",
            "token.json is there, but it is damaged or has no usable "
            "credential in it — Gmail calls will fail.",
            "Run the one-time auth again: python -m "
            "backend.app.gmail.auth — Google's consent screen will "
            "open, click Allow once. Steps are in GMAIL_SETUP.md.",
        )
    if has_client_secret():
        return _check(
            "gmail", "Gmail connected", "fail",
            "client_secret.json is there, but the one-time auth hasn't been done.",
            "Run this in the terminal (project folder, venv active): "
            "python -m backend.app.gmail.auth — Google's consent screen will "
            "open, click Allow once. Steps are in GMAIL_SETUP.md.",
        )
    return _check(
        "gmail", "Gmail connected", "skip",
        "Gmail isn't set up — set it up from GMAIL_SETUP.md if you want "
        "(for reading emails + email OTP auto-fill).",
    )


def check_workspace_writable():
    try:
        settings.workspace_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=settings.workspace_dir, delete=True
        ) as f:
            f.write(b"ok")
        return _check(
            "workspace", "Workspace is writable", "ok",
            str(settings.workspace_dir),
        )
    except Exception as e:  # noqa: BLE001
        return _check(
            "workspace", "Workspace is writable", "fail",
            f"Couldn't write to the workspace: {e}",
            "Check the project folder's permissions, or copy the folder "
            "somewhere else (like the Desktop) and run it from there.",
        )


# ---------------------------------------------------------------------------
def run_all_checks() -> dict:
    """Run every check. Never raises — a broken check reports 'fail'."""
    checks = []
    for fn in (check_provider_key, check_git, check_chromium,
               check_workspace_writable, check_gmail,
               check_whatsapp_autoreply,
               check_instagram_autoreply):
        try:
            checks.append(fn())
        except Exception:  # noqa: BLE001
            checks.append(_check(fn.__name__, fn.__name__, "fail",
                                 "The check itself couldn't run.",
                                 "Restart the server and try again."))

    failed = [c for c in checks if c["status"] == "fail"]
    return {
        "all_ok": not failed,
        "provider": settings.provider,
        "provider_label": settings.provider_label(),
        "model": settings.active_model(),
        "provider_key_set": bool(settings.active_key()),
        "gemini_key_set": bool(settings.gemini_api_key),
        "uptime_seconds": int(time.monotonic() - _PROCESS_STARTED_MONOTONIC),
        "started_at": _PROCESS_STARTED_AT.isoformat(),
        "checks": checks,
    }
