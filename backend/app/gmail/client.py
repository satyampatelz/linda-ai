"""Gmail API client — OAuth 2.0, read-only.

Files:
  * client_secret.json — downloaded from Google Cloud Console. Looked for
    at the project root first, then in data/. Both are git-ignored.
  * data/token.json — created by the one-time auth flow
    (python -m backend.app.gmail.auth). Refreshed automatically when it
    expires. Never committed (data/ is git-ignored).

Nothing in this module ever launches a browser on its own: if no valid
token exists, get_service() raises GmailNotConfigured with a clear
English message pointing at GMAIL_SETUP.md. The agent loop turns that
into a chat reply — the user then runs the one-time auth himself.
"""
import base64
import html as html_lib
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ..config import BASE_DIR, settings

logger = logging.getLogger("linda.gmail")

# Read-only: list + read messages. No send, no delete, no modify.
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

# Every Gmail API call (discovery fetch + list/get) goes through one
# httplib2 client with this timeout. The default client had NO timeout
# at all — a stalled network left get_service()/search_messages()
# hanging forever, and the agent task with it (Stop is only honoured
# between steps). 30s per call is generous for Gmail; a timeout
# surfaces as a clean "Gmail search failed" message, not a hang.
GMAIL_HTTP_TIMEOUT = 30


def _atomic_write_text(path: Path, text: str) -> None:
    """Write a file atomically (temp file in the same dir + rename),
    so a crash or kill mid-write can never leave a half-written
    token.json behind — a truncated token file used to read back as
    "corrupt token", forcing the user through the whole one-time
    auth again. The temp file is owner-only, like the token itself."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

CLIENT_SECRET_PATHS = [
    BASE_DIR / "client_secret.json",
    settings.data_dir / "client_secret.json",
]
TOKEN_PATH = settings.data_dir / "token.json"

SETUP_HINT = (
    "Gmail isn't set up. You'll need to do this once: create a Google "
    "Cloud project, enable the Gmail API, download client_secret.json "
    "into the project folder, then run in the terminal: "
    "python -m backend.app.gmail.auth — Google's consent screen will "
    "open, click Allow once, that's it. Steps are in GMAIL_SETUP.md."
)


class GmailNotConfigured(Exception):
    """Raised when Gmail cannot be used yet (no token / no secret)."""


def _find_client_secret() -> Path | None:
    for path in CLIENT_SECRET_PATHS:
        if path.is_file():
            return path
    return None


def is_configured() -> bool:
    """True when a token exists (auth already done once). Used by the
    Status panel check — never touches the network. Note: existence
    alone says nothing about whether the token still works — see
    token_is_usable()."""
    return TOKEN_PATH.is_file()


def token_is_usable() -> bool:
    """True when token.json parses as credentials AND could actually
    authorise a call: a still-valid access token, or an expired one
    with a refresh token (get_credentials refreshes it on use). A
    file that is corrupt, empty of credentials, or holds only an
    expired token with no refresh token is NOT usable — the health
    check must not call that "connected". Never touches the network
    and never raises."""
    if not TOKEN_PATH.is_file():
        return False
    try:
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(
            str(TOKEN_PATH), SCOPES)
    except Exception as e:  # noqa: BLE001 — corrupt file / missing lib
        logger.warning("token.json is not usable: %s", e)
        return False
    if creds is None:
        return False
    return bool(creds.valid or creds.refresh_token)


def has_client_secret() -> bool:
    """True when client_secret.json is present but auth is not done yet."""
    return _find_client_secret() is not None


def get_credentials():
    """Load saved credentials, refreshing them if expired. Returns None
    when no token exists yet (the caller must run the one-time auth)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not TOKEN_PATH.is_file():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    except Exception as e:  # noqa: BLE001 — corrupt token file
        logger.warning("Couldn't read token.json: %s", e)
        return None
    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        try:
            # google-auth's Request defaults to a 120s timeout, so a
            # stalled refresh is bounded (unlike the API calls below,
            # which needed an explicit client — see get_service).
            creds.refresh(Request())
        except Exception as e:  # noqa: BLE001 — refresh can fail
            logger.warning("Gmail token refresh failed: %s", e)
            return None
        try:
            _atomic_write_text(TOKEN_PATH, creds.to_json())
        except Exception as e:  # noqa: BLE001 — disk full / read-only
            # The refreshed credentials are valid in memory; failing
            # to persist them must not fail this call (the next call
            # simply refreshes again).
            logger.warning("Couldn't save refreshed token.json: %s", e)
        return creds
    return None


def get_service():
    """Build the Gmail API service. Raises GmailNotConfigured when the
    one-time auth has not been done yet."""
    import httplib2

    from googleapiclient.discovery import build

    creds = get_credentials()
    if creds is None:
        raise GmailNotConfigured(SETUP_HINT)
    # An explicit httplib2 client with a timeout: build() with no http
    # uses a default client with NO timeout, so the discovery fetch
    # (first call) and every API call could hang forever on a stalled
    # network. googleapiclient honours the passed http for both the
    # discovery fetch and the API calls, and authorises it with the
    # given credentials.
    try:
        return build("gmail", "v1", credentials=creds,
                     http=httplib2.Http(timeout=GMAIL_HTTP_TIMEOUT))
    except Exception as e:  # noqa: BLE001 — discovery fetch / network
        # Callers handle GmailNotConfigured (setup) and RuntimeError
        # (clean failure) — a raw discovery exception used to escape
        # both and surface as a traceback-y tool error.
        raise RuntimeError(
            f"Couldn't connect to Gmail: {e}. Check your internet "
            "and try again.") from e


# ---------------------------------------------------------------------------
# Message parsing — Gmail API payloads are nested MIME parts.
# ---------------------------------------------------------------------------
# A text/plain part can be a multi-MB attachment in disguise; only
# the beginning is ever shown/searched, so decode a bounded prefix.
_MAX_BODY_B64_CHARS = 1_400_000  # ~1 MB decoded


def _decode_body(data: str) -> str:
    """Base64url-decode a Gmail body part (padding is often missing)."""
    if not data or not isinstance(data, str):
        return ""
    data = data[:_MAX_BODY_B64_CHARS]
    data += "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(data).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 — bad encoding, skip the part
        return ""


def _strip_html(text: str) -> str:
    """Best-effort HTML -> plain text (links/paragraphs kept readable)."""
    text = re.sub(r"(?i)<(br|/p|/div|/li|/tr)\b[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _walk_parts(payload: dict, plain: list, html_parts: list, depth=0):
    """Collect text/plain and text/html bodies from a (possibly nested)
    MIME payload. Attachments are ignored — we only need readable text."""
    if depth > 10 or not isinstance(payload, dict):
        return
    mime = payload.get("mimeType", "")
    body = payload.get("body", {}) or {}
    if not isinstance(body, dict):
        body = {}
    if mime == "text/plain":
        plain.append(_decode_body(body.get("data", "")))
    elif mime == "text/html":
        html_parts.append(_decode_body(body.get("data", "")))
    parts = payload.get("parts", []) or []
    if isinstance(parts, list):
        for part in parts[:50]:
            _walk_parts(part, plain, html_parts, depth + 1)


def parse_message(raw: dict) -> dict:
    """Turn one Gmail API `messages.get(format='full')` response into a
    plain dict: id, sender, subject, date, snippet, body, received_at
    (UTC datetime, from internalDate). Never raises — a malformed
    message becomes an empty-body entry instead of crashing the search."""
    if not isinstance(raw, dict):
        raw = {}
    headers = {}
    try:
        payload = raw.get("payload", {}) or {}
        for h in payload.get("headers", []) or []:
            if isinstance(h, dict):
                headers[str(h.get("name", "")).lower()] = str(
                    h.get("value", ""))
    except Exception:  # noqa: BLE001 — headers are best-effort
        pass
    plain, html_parts = [], []
    try:
        _walk_parts(raw.get("payload", {}) or {}, plain, html_parts)
    except Exception:  # noqa: BLE001 — body is best-effort
        pass
    body = "\n".join(p for p in plain if p).strip()
    if not body and html_parts:
        body = _strip_html("\n".join(html_parts))
    received_at = None
    try:
        ms = int(raw.get("internalDate", 0))
        if ms:
            received_at = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        received_at = None
    return {
        "id": raw.get("id", ""),
        "sender": headers.get("from", "(unknown sender)"),
        "subject": headers.get("subject", "(no subject)"),
        "date": headers.get("date", ""),
        "snippet": raw.get("snippet", "")
        if isinstance(raw.get("snippet", ""), str) else "",
        "body": body,
        "received_at": received_at,
    }


def search_messages(service, query: str, max_results: int = 5) -> list:
    """Search the mailbox (Gmail search syntax — e.g. 'from:internshala',
    'newer_than:1d', or plain words) and return parsed messages, newest
    first. `service` is injectable so tests can pass a stub."""
    try:
        max_results = max(1, min(int(max_results), 20))
    except (TypeError, ValueError):
        max_results = 5
    try:
        resp = (
            service.users().messages().list(
                userId="me", q=query or "", maxResults=max_results
            ).execute()
        )
    except Exception as e:  # noqa: BLE001 — API errors become a clear message
        raise RuntimeError(f"Gmail search failed: {e}")
    messages = []
    items = resp.get("messages", []) if isinstance(resp, dict) else []
    for item in items or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue  # malformed list entry — skip, never crash
        try:
            raw = (
                service.users().messages().get(
                    userId="me", id=item["id"], format="full"
                ).execute()
            )
        except Exception as e:  # noqa: BLE001 — one bad message, skip it
            logger.warning("Couldn't read message %s: %s",
                           item.get("id"), e)
            continue
        messages.append(parse_message(raw))
    return messages
