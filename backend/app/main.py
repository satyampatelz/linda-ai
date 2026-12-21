"""Linda server — FastAPI backend + single-page chat UI.

One command to run (from the project root, venv active):
    python run.py

Then open http://127.0.0.1:8000 — the chat UI is served by this same server,
no separate frontend build step needed.

API:
  GET  /health                  backend + model status (always public)
  GET  /health/detailed         setup checks (Gemini, git, browser…)
  GET  /connections             WhatsApp / Instagram / Gmail status (from the same health checks)
  GET  /config                  active model/approval mode (no secrets)
  GET  /settings                current settings (keys masked)
  POST /settings                save settings to .env, applied live, no restart
  POST /settings/test-provider  one tiny call — is the saved key valid
                                for a provider? {"provider": "groq", ...}
  POST /settings/test-gemini    same check, Gemini only (kept for older clients)
  POST /settings/view-key       {"provider"} -> the saved key in full
                                (explicit Settings "View" tap only;
                                GET /settings always stays masked)
  POST /chat        {"message", "mode": "queue"|"replace"} start a
                    task, returns {"task_id", "queued"}. While a task
                    runs in the same chat, "queue" (default) parks the
                    message until it ends; "replace" stops the running
                    task first, then runs this message.
  GET  /conversations           side chats, most recently active first
  GET  /conversations/search    side chats matching ?q= (title/messages)
  PATCH /conversations/{id}     rename a side chat {"title"}
  POST /conversations/{id}/pin  pin/unpin a side chat {"pinned": bool}
  POST /conversations/{id}/truncate  drop messages after the first N
                                     {"keep": N} (edit-own-message flow)
  POST /chat/upload             upload a text/code file (max 2 MB)
  GET  /chat/history        saved chat transcript (v0.9 — the chat
                            survives closing and reopening the app)
  GET  /tasks/{id}              live task state (steps + pending approval)
  GET  /tasks                   recent tasks
  GET  /tasks/history           finished tasks from the saved log
  GET  /backup/export           one JSON file: all chats + facts + tasks
  POST /backup/restore          import a backup (merge, or replace with confirm)
  POST /browser/open            open a URL in the agent browser (active tab)
  GET  /browser/shot            latest live screenshot of the active tab
  POST /tasks/{id}/approve {"approve": true|false}   (ask mode only)
  POST /tasks/{id}/stop         ask a running task to stop
  GET  /browser/state           browser panel state (open/url/title/control
                                + tabs [{id,url,title,active}] + active_tab)
  POST /browser/control         {"action": "take"|"release"} panel Take control
  POST /browser/input           forward a panel interaction (control mode
                                only): click/type/key/scroll, navigate
                                (address bar), back/forward/reload,
                                new_tab, close_tab/switch_tab {"tab_id"}
  POST /browser/stop            panel "Stop task" — stop the running task
  GET  /memory                  saved facts ("What Linda remembers about you")
  POST /memory                  save/update one fact {"key", "value"}
  DELETE /memory/{key}          forget one fact
  GET  /messaging/pending       outstanding secure-box credential requests
  POST /messaging/credentials   save a messaging token/ID from the secure box
  GET  /webhook/whatsapp        Meta's WhatsApp webhook verification
  POST /webhook/whatsapp        inbound WhatsApp messages (auto-reply)
  GET  /webhook/instagram       Meta's Instagram webhook verification
  POST /webhook/instagram       inbound Instagram DMs (auto-reply)

API TOKEN (cloud servers only): set API_TOKEN in .env and every API
endpoint except /health requires `Authorization: Bearer <token>`. This
only stops strangers from using YOUR server — it never restricts what
the agent itself does. When API_TOKEN is empty (laptop use), everything
works exactly as before, no token needed.

The /webhook/* endpoints are deliberately NOT behind the API token —
Meta's servers call them and can't carry it. Their auth is Meta's own:
the verify token (GET handshake) and the HMAC-SHA256 app-secret
signature (POST body).

Every error the UI can see is a short English message — full tracebacks
go to the server log only, never to the user.
"""
import logging
import re
import secrets
import threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationInfo, field_validator
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect

from . import brain, health, memory
from .agent import redact_otp_text, run_task, task_store
from .approvals import approvals
from .config import (MESSAGING_CREDENTIAL_KEYS, PROVIDERS, mask_secret,
                     save_messaging_credentials, save_settings, settings)
from .messaging import store as messaging_store
from .messaging import webhooks as messaging_webhooks
from .tools import browser_tool, messaging_tool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("linda.server")


class _AccessLogRedactFilter(logging.Filter):
    """Strip secret query params (hub.verify_token, token, ...) from
    uvicorn access-log records before they are written."""

    _PARAM_RE = re.compile(
        r"((?:hub\.verify_token|verify_token|access_token|token|"
        r"api_key|key)=)[^&\s\"']+")

    def filter(self, record):
        try:
            msg = record.getMessage()
            if "=" in msg and ("token" in msg or "key=" in msg):
                record.msg = self._PARAM_RE.sub(r"\1••••", msg)
                record.args = ()
        except Exception:  # noqa: BLE001 — logging must never crash
            pass
        return True


logging.getLogger("uvicorn.access").addFilter(_AccessLogRedactFilter())

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# No interactive API docs: this is a personal agent with file/browser
# tools, and /docs + /openapi.json would hand any visitor a full map of
# the API even when an API token protects the endpoints themselves.
app = FastAPI(title="Linda", version=settings.app_version,
              docs_url=None, redoc_url=None, openapi_url=None)

# No CORS middleware on purpose: the UI and API are same-origin (phone
# on the same Wi-Fi opens this server's own page), and the Flutter app
# is native (no CORS). Wildcard CORS would let ANY website the user
# visits call this laptop API from their browser when no API token is
# set — a drive-by page must never be able to start agent tasks.


# Paths that need the API token when one is set. /health stays public so
# uptime checks and the Oracle keep-alive cron work without a token. The
# static UI files are public too — the UI is useless without the token,
# because every API call behind it is protected.
_PROTECTED_PREFIXES = ("/chat", "/conversations", "/tasks", "/settings",
                       "/memory", "/health/detailed", "/config",
                       "/messaging", "/browser", "/connections", "/backup")


class _ApiTokenMiddleware(BaseHTTPMiddleware):
    """Bearer-token gate, active only when API_TOKEN is set in .env.

    This is a lock on the server's front door, not a rule on the agent:
    with the right token, everything works exactly as it does on the
    laptop — no approvals, no blocks, no restrictions on what the agent
    does. With no token configured, this middleware does nothing at all.
    """

    # Generous per-route request-body caps (bytes). A chat message, a
    # settings save or a Meta webhook is small; only a backup restore
    # or a file upload is legitimately large. Caps stop a stray or
    # hostile client from making the server buffer unbounded bodies.
    _BODY_CAPS = (
        ("/backup/restore", 25 * 1024 * 1024),
        ("/chat/upload", 3 * 1024 * 1024),
        ("/webhook/", 1024 * 1024),
        ("/chat", 256 * 1024),
        ("/settings", 64 * 1024),
        ("/memory", 64 * 1024),
        ("/messaging", 64 * 1024),
        ("/browser", 64 * 1024),
        ("/conversations", 64 * 1024),
        ("/tasks", 64 * 1024),
    )

    async def dispatch(self, request, call_next):
        path = request.url.path
        cap = None
        for prefix, c in self._BODY_CAPS:
            if path.startswith(prefix):
                cap = c  # most specific prefix first (upload < chat)
                break
        if cap is not None and request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length")
            if length is not None:
                try:
                    size = int(length)
                except ValueError:
                    size = -1
                if size > cap:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "That request is too large."})
            else:
                # No Content-Length (chunked transfer): the cap above
                # can't see the size, so count the body as it streams
                # in and stop over the cap. The bytes are cached on the
                # request (Starlette replays request._body downstream),
                # so the endpoint still sees the full body.
                body = bytearray()
                try:
                    async for chunk in request.stream():
                        body += chunk
                        if len(body) > cap:
                            return JSONResponse(
                                status_code=413,
                                content={"detail": "That request is too large."})
                except ClientDisconnect:
                    return JSONResponse(
                        status_code=400,
                        content={"detail": "The request was interrupted."})
                request._body = bytes(body)
        # Cross-origin drive-by guard: no-CORS stops other sites from
        # READING responses, but "simple" cross-origin requests (a
        # multipart upload form, a text/plain POST) still EXECUTE.
        # Any website the user visits must not be able to plant files
        # or stop tasks on this laptop server. Browsers always send
        # Origin on POSTs and Sec-Fetch-Site on fetch/form posts; the
        # native app and curl send neither and stay allowed. Meta
        # webhooks are exempt (server-to-server, own signature auth).
        if (request.method in ("POST", "PUT", "PATCH", "DELETE")
                and not path.startswith("/webhook/")):
            fetch_site = request.headers.get("sec-fetch-site", "")
            origin = request.headers.get("origin", "")
            host = request.headers.get("host", "")
            origin_host = origin.split("://", 1)[-1].split("/", 1)[0]
            if fetch_site == "cross-site" or (
                    origin and origin_host.lower() != host.lower()):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin requests are not "
                                       "allowed."})
        token = settings.api_token
        if token and any(path.startswith(p) for p in _PROTECTED_PREFIXES):
            auth = request.headers.get("Authorization", "")
            ok = auth.startswith("Bearer ") and secrets.compare_digest(
                auth[len("Bearer "):].encode("utf-8", "replace"),
                token.encode("utf-8"),
            )
            if not ok:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "API token wrong or missing — "
                                       "enter the correct server token in Settings."},
                )
        response = await call_next(request)
        # Cheap hardening headers for every response: no MIME sniffing,
        # no framing by other sites, no referrer leakage of local URLs.
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy", "frame-ancestors 'none'")
        # The app shell must never be served stale from the browser's
        # HTTP cache: with no Cache-Control, an old Last-Modified makes
        # the browser treat the shell as fresh for hours by heuristic,
        # and the service worker's network-first fetch would get the
        # stale copy too (reloads kept the old app.js after the server
        # file changed). no-cache still allows cheap ETag revalidation
        # (304 when nothing changed).
        if path in ("/", "/index.html", "/style.css", "/app.js",
                    "/manifest.json", "/sw.js"):
            response.headers["Cache-Control"] = "no-cache"
        return response


app.add_middleware(_ApiTokenMiddleware)

# Meta webhooks (WhatsApp + Instagram auto-reply) — public by design,
# authenticated by Meta's verify token + app-secret signature.
app.include_router(messaging_webhooks.router)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    # Turn FastAPI's technical 422 into one plain English message.
    problems = []
    for err in exc.errors():
        if err.get("type") == "json_invalid":
            problems.append("The request body is not valid JSON.")
            continue
        field = ".".join(
            str(p) for p in err.get("loc", [])
            if p not in ("body", "path", "query"))
        msg = err.get("msg", "")
        # Our own validators already write English ("Value error, <text>");
        # keep that text verbatim.
        if err.get("type") == "value_error" and msg.startswith("Value error, "):
            problems.append(msg[len("Value error, "):])
        elif field == "max_agent_steps":
            problems.append("Max steps must be between 1 and 50.")
        elif field:
            problems.append(f"'{field}' is invalid.")
    detail = " ".join(problems) or "Invalid input — check the values again."
    return JSONResponse(status_code=400, content={"detail": detail})


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    # Full details server-side only; the user gets one clean English line.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "A sudden server error occurred. Try again; "
                           "if it keeps happening, restart the server."},
    )


class ChatRequest(BaseModel):
    message: str = Field(max_length=50000)
    # Which side chat this message belongs to. Optional for older
    # clients — the server falls back to the most recent chat.
    conversation_id: int | None = None
    # True when the client opened a fresh new chat (app first open /
    # New chat button): the server creates that chat on this first
    # message instead of dropping it into the most recent old chat.
    new_conversation: bool = False
    # What to do when a task is already running in this chat:
    # "queue" waits for it, "replace" stops it and runs this next.
    mode: str = "queue"

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v):
        v = (v or "queue").strip().lower()
        if v not in ("queue", "replace"):
            raise ValueError('mode must be "queue" or "replace".')
        return v


class RenameConversationRequest(BaseModel):
    title: str = Field(max_length=500)


class PinConversationRequest(BaseModel):
    pinned: bool


class TruncateConversationRequest(BaseModel):
    keep: int = Field(ge=0, le=100000)


class ApproveRequest(BaseModel):
    approve: bool


class BrowserOpenRequest(BaseModel):
    """Open a URL in the agent browser's active tab. The same
    bare-site handling as the agent's browser_open — "kaggle" maps to
    its home page; anything else needs http(s)."""

    url: str

    @field_validator("url")
    @classmethod
    def _check_url(cls, v):
        v = (v or "").strip()
        if not v or len(v) > 2048:
            raise ValueError("The URL is empty or too long.")
        if any(ch.isspace() for ch in v):
            raise ValueError("The URL can't contain spaces.")
        return v


class RestoreBackupRequest(BaseModel):
    """Import a backup file. mode "merge" (default) adds the backup's
    chats as new chats and upserts facts/tasks — nothing current is
    deleted. mode "replace" wipes everything first and restores the
    backup as-is; it only runs when confirm_replace is true, so a
    stray tap can never wipe the user's chats."""

    backup: dict
    mode: str = "merge"
    confirm_replace: bool = False

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v):
        v = (v or "").strip().lower()
        if v not in ("merge", "replace"):
            raise ValueError("mode must be 'merge' or 'replace'.")
        return v


class BrowserControlRequest(BaseModel):
    """Panel "Take control" / "Give back to Linda"."""

    action: str

    @field_validator("action")
    @classmethod
    def _check_action(cls, v):
        v = (v or "").strip().lower()
        if v not in ("take", "release"):
            raise ValueError("action must be 'take' or 'release'.")
        return v


class BrowserInputRequest(BaseModel):
    """One forwarded interaction from the browser panel. Coordinates are
    in the 1280x800 viewport space; only the fields for the given type
    are used.

    In-page: click (x/y), type (text), key (key), scroll (dy).
    Navigation (full-screen browser, user control only):
    navigate (text = address-bar text), back, forward, reload,
    new_tab (text = optional address; empty = blank tab),
    close_tab / switch_tab (tab_id = tab id from /browser/state)."""

    type: str
    x: float = Field(default=0, ge=0, le=1280)
    y: float = Field(default=0, ge=0, le=800)
    text: str = Field(default="", max_length=10000)
    key: str = Field(default="", max_length=100)
    dy: float = Field(default=0, ge=-10000, le=10000)
    tab_id: int | None = Field(default=None, ge=1)

    @field_validator("type")
    @classmethod
    def _check_type(cls, v):
        v = (v or "").strip().lower()
        if v not in ("click", "type", "key", "scroll", "navigate",
                     "back", "forward", "reload", "new_tab",
                     "close_tab", "switch_tab"):
            raise ValueError(
                "type must be 'click', 'type', 'key', 'scroll', "
                "'navigate', 'back', 'forward', 'reload', 'new_tab', "
                "'close_tab', or 'switch_tab'.")
        return v

    @field_validator("text")
    @classmethod
    def _check_text(cls, v, info: ValidationInfo):
        # Address-bar text gets its own limits (the plain "type" kind
        # keeps the generous 10000-char cap): an address/search is
        # short, and navigate with nothing typed is a mistake. A
        # data: page may legitimately be longer (local test pages).
        kind = (info.data or {}).get("type")
        if kind in ("navigate", "new_tab"):
            v = (v or "").strip()
            if kind == "navigate" and not v:
                raise ValueError(
                    "Type a website address or a search first.")
            if len(v) > 2048 and not v.lower().startswith("data:"):
                raise ValueError("That address is too long.")
        return v


class SettingsRequest(BaseModel):
    """Partial update — only the fields present are changed. Sending
    an api key as "" clears that provider's stored key; omitting it
    keeps it. "provider" picks the active brain (gemini / groq /
    openrouter / anthropic / openai)."""

    provider: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    groq_api_key: str | None = None
    groq_model: str | None = None
    openrouter_api_key: str | None = None
    openrouter_model: str | None = None
    anthropic_api_key: str | None = None
    anthropic_model: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    approval_mode: str | None = None
    browser_headless: bool | None = None
    max_agent_steps: int | None = Field(default=None, ge=1, le=50)
    # No messaging fields (v0.7): WhatsApp/Instagram tokens live in .env
    # only, and auto-reply is switched ON/OFF by talking to Linda in
    # chat — Settings has nothing to do with messaging any more.

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, v):
        if v is not None:
            v = v.strip().lower()
            if v not in PROVIDERS:
                raise ValueError(
                    "provider must be one of: "
                    + ", ".join(PROVIDERS) + ".")
        return v

    @field_validator("approval_mode")
    @classmethod
    def _check_approval(cls, v):
        if v is not None and v.strip().lower() not in ("auto", "ask"):
            raise ValueError("approval_mode must be 'auto' or 'ask'.")
        return v.strip().lower() if v is not None else None

    @field_validator("gemini_model", "groq_model", "openrouter_model",
                     "anthropic_model", "openai_model")
    @classmethod
    def _check_model_name(cls, v):
        if v is not None:
            v = v.strip()
            if not v or len(v) > 120:
                raise ValueError("The model name is empty or too long.")
            if any(ch.isspace() for ch in v):
                raise ValueError("The model name can't contain spaces.")
        return v

    @field_validator("gemini_api_key", "groq_api_key", "openrouter_api_key",
                     "anthropic_api_key", "openai_api_key")
    @classmethod
    def _check_key(cls, v, info: ValidationInfo):
        if v is not None:
            v = v.strip()
            if v and (len(v) < 10 or len(v) > 512
                      or any(ch.isspace() for ch in v)):
                label = PROVIDERS.get(
                    info.field_name.replace("_api_key", ""),
                    {}).get("label", "The")
                raise ValueError(
                    f"{label} key looks wrong — paste the full key.")
        return v


class MessagingCredentialsRequest(BaseModel):
    """One secure-box submission: the platform + the credential fields
    the user filled in. Only non-empty values are saved; anything
    omitted keeps its current value. Values are never logged and never
    echoed back in full — the response carries masked previews only.
    Validation lives in the endpoint (not Pydantic validators) so bad
    values come back as a 400 with a plain English message, like
    /settings does, instead of a 422 with a list."""

    platform: str
    values: dict = {}


@app.on_event("startup")
def _startup():
    memory.init_db()
    messaging_store.init_db()
    # Tasks that were "running" when the server last stopped never
    # finished — mark them honestly instead of leaving them looking
    # live in the history forever.
    try:
        interrupted = memory.mark_interrupted_tasks()
    except Exception:  # noqa: BLE001 — startup must not die on this
        logger.warning("Could not mark interrupted tasks", exc_info=True)
    else:
        if interrupted:
            logger.info("Marked %d task(s) as interrupted (server "
                        "stopped while they were running)", interrupted)


@app.get("/health")
def health_basic():
    return {
        "status": "online",
        "app": settings.app_name,
        "version": settings.app_version,
        "provider": settings.provider,
        "provider_label": settings.provider_label(),
        "model": settings.active_model(),
        # The header pill shows "Ready" only when a key is actually
        # set — without it the server is up but chat can't work, and
        # "Ready" on first run is a lie (the Status panel already
        # knew, the header didn't).
        "key_set": bool(settings.active_key()),
        "brain": brain.describe(),
        "approval_mode": settings.approval_mode,
        "browser_headless": settings.browser_headless,
    }


@app.get("/health/detailed")
def health_detailed():
    return health.run_all_checks()


@app.get("/connections")
def connections():
    """WhatsApp / Instagram / Gmail connection state for the Settings
    Connections card. Reuses the existing health checks — no new auth
    flows, no tokens in the response. status is one of
    "connected" (ok), "incomplete" (fail — started but missing
    something) or "not_connected" (skip — not set up at all)."""
    mapping = {"ok": "connected", "fail": "incomplete", "skip": "not_connected"}
    out = []
    for conn_id, name, check_fn in (
        ("whatsapp", "WhatsApp", health.check_whatsapp_autoreply),
        ("instagram", "Instagram", health.check_instagram_autoreply),
        ("gmail", "Gmail", health.check_gmail),
    ):
        try:
            check = check_fn()
        except Exception:  # noqa: BLE001 — panel must never 500
            logger.warning("Connection check %s failed", conn_id,
                           exc_info=True)
            check = {"status": "skip", "detail": "", "hint": ""}
        out.append({
            "id": conn_id,
            "name": name,
            "status": mapping.get(check["status"], "not_connected"),
            "detail": check.get("detail", ""),
            "hint": check.get("hint", ""),
        })
    return {"connections": out}


@app.get("/config")
def config():
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "provider": settings.provider,
        "provider_label": settings.provider_label(),
        "brain": brain.describe(),
        "approval_mode": settings.approval_mode,
        "browser_headless": settings.browser_headless,
        "workspace": str(settings.workspace_dir),
    }


@app.get("/settings")
def get_settings():
    # The Gemini key is masked here — the full key is never sent to the UI.
    return settings.public_dict()


@app.post("/settings")
def update_settings(req: SettingsRequest):
    values = req.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    try:
        save_settings(values)
    except Exception:  # noqa: BLE001
        logger.exception("Failed to save settings")
        raise HTTPException(
            status_code=500,
            detail="Settings couldn't be saved — there's a problem writing the .env file.",
        )
    logger.info("Settings updated: %s", sorted(values))
    return {
        "ok": True,
        "message": "Settings saved — applied without a restart.",
        "settings": settings.public_dict(),
    }


class TestProviderRequest(BaseModel):
    """Which provider to test — defaults to the active one."""

    provider: str | None = None

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, v):
        if v is not None:
            v = v.strip().lower()
            if v not in PROVIDERS:
                raise ValueError(
                    "provider must be one of: " + ", ".join(PROVIDERS) + ".")
        return v


@app.post("/settings/test-provider")
def test_provider_key(req: TestProviderRequest | None = None):
    """Settings "Test key" button: one tiny call with the SAVED key of
    the given provider (or the active one when omitted). Always
    answers 200 with {"ok", "message", "provider"} — a rejected key
    is a test result, not a server error. Under /settings, so the
    API-token middleware covers it on cloud servers."""
    provider = (req.provider if req else None) or settings.provider
    ok, message = brain.test_provider(provider)
    return {"ok": ok, "message": message, "provider": provider}


@app.post("/settings/test-gemini")
def test_gemini_key():
    """Kept for older clients: the Gemini-only test. New clients use
    POST /settings/test-provider."""
    ok, message = brain.test_provider("gemini")
    return {"ok": ok, "message": message, "provider": "gemini"}


class ViewKeyRequest(BaseModel):
    """Which provider's saved key to reveal (Settings "View" tap)."""

    provider: str

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, v):
        v = (v or "").strip().lower()
        if v not in PROVIDERS:
            raise ValueError(
                "provider must be one of: " + ", ".join(PROVIDERS) + ".")
        return v


@app.post("/settings/view-key")
def view_saved_key(req: ViewKeyRequest):
    """Reveal one provider's saved API key in full — ONLY on this
    explicit request (the Settings "View" button); GET /settings
    always stays masked. Under /settings, so the API-token
    middleware covers it on cloud servers. The key is never logged.
    404 with a plain message when no key is saved for that provider
    yet (an invalid provider is a 400 from validation)."""
    key = settings.key_for(req.provider)
    logger.info("Saved key viewed for provider %s", req.provider)
    if not key:
        label = PROVIDERS[req.provider]["label"]
        raise HTTPException(
            status_code=404,
            detail=f"No key saved for {label} yet.")
    return JSONResponse(
        content={"provider": req.provider, "key": key},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/chat")
def chat(req: ChatRequest):
    message = (req.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")
    # Which side chat this belongs to. A fresh new chat is created
    # here, on its first message — opening the app never creates an
    # empty chat, and never reopens the last old one either.
    if req.new_conversation and req.conversation_id is None:
        conversation_id = memory.create_conversation()
    else:
        conversation_id = memory.resolve_conversation(req.conversation_id)
    # The task list stores the message — mask any one-time code in it
    # (e.g. an SMS OTP the user just typed). The running task still gets
    # the original message: the agent needs the digits to fill the form.
    active_id = task_store.active_task_id(conversation_id)
    queued = active_id is not None
    if queued and req.mode == "replace":
        # Stop the running task; this message starts as soon as it
        # reaches its next checkpoint and ends.
        approvals.cancel_for_task(active_id)
        task_store.request_stop(active_id)
    task_id = task_store.create(
        redact_otp_text(message), conversation_id=conversation_id,
        status="queued" if queued else "running")
    # The chat transcript (v0.9): the user's message is saved so the
    # chat survives closing and reopening the app. The agent's reply
    # is saved by the agent loop when the task finishes (agent.py).
    # Redacted first — a one-time code is never persisted.
    try:
        memory.log_message(
            "user", redact_otp_text(message),
            conversation_id=conversation_id)
    except Exception:  # noqa: BLE001 — transcript is a bonus, not the task
        logger.warning("Could not save user message to chat history",
                       exc_info=True)
    if queued:
        task_store.enqueue(task_id, message, conversation_id)
        return {"task_id": task_id, "conversation_id": conversation_id,
                "queued": True, "mode": req.mode}
    thread = threading.Thread(
        target=run_task, args=(task_id, message), daemon=True
    )
    try:
        thread.start()
    except Exception:  # noqa: BLE001 — thread limit, etc.
        # Without this the task sat "running" forever in the store
        # and the DB, and the user got a bare 500 with no task id.
        logger.exception("Could not start task thread")
        task_store.finish(
            task_id,
            error="The server couldn't start that task — try again; "
                  "if it keeps happening, restart the server.")
        raise HTTPException(
            status_code=500,
            detail="The server couldn't start that task — try again.")
    return {"task_id": task_id, "conversation_id": conversation_id,
            "queued": False, "mode": req.mode}


# --- Chat file upload -------------------------------------------------------
# Text/code files only — the agent can read them, nothing can execute.
ALLOWED_UPLOAD_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".log",
    ".html", ".css", ".xml", ".yaml", ".yml",
}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB


def _sanitise_upload_name(filename: str) -> str:
    """Strip directories and any character outside [A-Za-z0-9._-].
    The extension is kept (already validated); a name that sanitises
    to nothing becomes "upload" + extension."""
    raw = Path(filename or "").name
    ext = Path(raw).suffix.lower()
    stem = Path(raw).stem
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", stem).strip("._")[:100]
    if not stem:
        stem = "upload"
    return stem + ext


@app.post("/chat/upload")
async def upload_chat_file(file: UploadFile = File(None)):
    """Upload one text/code file for the chat (max 2 MB). Saved under
    the app workspace in uploads/ — never outside it, and the response
    carries only the relative path, never an absolute one. On a name
    clash the saved name gets -1, -2, ... appended."""
    if file is None or not (file.filename or "").strip():
        raise HTTPException(status_code=400,
                            detail="No file sent — attach a file and try again.")
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="That file type isn't allowed — text and code files "
                   "only (.txt, .md, .py, .js, .ts, .json, .csv, .log, "
                   ".html, .css, .xml, .yaml, .yml).")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400,
                            detail="That file is too big — the limit is 2 MB.")
    # Extension alone is not content: a binary (e.g. an .exe renamed
    # to .txt) used to be saved into uploads/ as if it were text.
    # NUL bytes don't occur in text/code files — except UTF-16/32
    # with a BOM (Windows Notepad), which stays allowed. No decode
    # check: a latin-1 .csv is still legit text.
    if b"\x00" in data and not data.startswith(
            (b"\xff\xfe", b"\xfe\xff")):
        raise HTTPException(
            status_code=400,
            detail="That file doesn't look like text — it may be a "
                   "binary file with a text extension. Text and code "
                   "files only.")
    uploads_dir = settings.workspace_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    # A pre-existing uploads/ symlink must not redirect writes outside
    # the workspace.
    if not uploads_dir.resolve().is_relative_to(settings.workspace_dir):
        raise HTTPException(
            status_code=500,
            detail="The uploads folder points outside the workspace.")
    name = _sanitise_upload_name(file.filename)
    stem, suffix = Path(name).stem, Path(name).suffix
    # Exclusive create: two simultaneous uploads of the same name must
    # not overwrite each other (exists-check + write would race).
    n = 0
    while True:
        target = uploads_dir / (name if n == 0 else f"{stem}-{n}{suffix}")
        try:
            with open(target, "xb") as fh:
                fh.write(data)
            break
        except FileExistsError:
            n += 1
    return {"name": target.name, "size": len(data),
            "path": f"uploads/{target.name}"}


@app.get("/conversations")
def conversations():
    """All side chats, most recently active first."""
    return {"conversations": memory.list_conversations()}


@app.get("/conversations/search")
def search_conversations(q: str = Query("", max_length=200)):
    """Side chats whose title or messages match the query
    (case-insensitive). An empty query returns every chat."""
    return {"conversations": memory.search_conversations(q)}


@app.post("/conversations")
def new_conversation():
    """Start a new side chat. Returns its id and title."""
    cid = memory.create_conversation()
    return {"id": cid, "title": "New chat"}


@app.patch("/conversations/{conversation_id}")
def rename_conversation(conversation_id: int,
                        req: RenameConversationRequest):
    """Rename a side chat (title is trimmed, capped at 80 chars)."""
    if not memory.rename_conversation(conversation_id, req.title):
        raise HTTPException(status_code=404, detail="Chat not found.")
    conv = memory.get_conversation(conversation_id)
    return {"ok": True, "title": conv["title"] if conv else "New chat"}


@app.delete("/conversations/{conversation_id}")
def remove_conversation(conversation_id: int):
    """Delete a side chat and all its messages."""
    if not memory.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"ok": True}


@app.post("/conversations/{conversation_id}/pin")
def pin_conversation(conversation_id: int, req: PinConversationRequest):
    """Pin (or unpin) a side chat — pinned chats sort first in the
    list and in search results."""
    if not memory.set_conversation_pinned(conversation_id, req.pinned):
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"pinned": bool(req.pinned)}


@app.post("/conversations/{conversation_id}/truncate")
def truncate_conversation(conversation_id: int,
                          req: TruncateConversationRequest):
    """Drop every message after the first `keep` messages of a chat.
    The PWA "edit your own message" flow truncates here, then resends
    the edited message as new."""
    if req.keep < 0:
        raise HTTPException(status_code=400,
                            detail="keep must be 0 or more.")
    if not memory.get_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Chat not found.")
    kept, deleted = memory.truncate_conversation(
        conversation_id, req.keep)
    return {"kept": kept, "deleted": deleted}


@app.get("/chat/history")
def chat_history(conversation_id: int | None = None):
    """One side chat's saved transcript, oldest first — what the UI
    renders when the app opens, so the user gets their same chat back
    (v0.9). Only user messages + agent replies, never tool internals;
    capped at the newest 200 messages. With no conversation_id, the
    most recently active chat is used."""
    cid = memory.resolve_conversation(conversation_id)
    return {
        "messages": memory.recent_messages(cid),
        "conversation_id": cid,
    }


@app.get("/tasks/history")
def task_history(limit: int = 50):
    """Finished tasks from the saved log (SQLite) — what the Activity
    view shows. Unlike GET /tasks (in-memory, lost on restart), this
    survives a server restart. limit is clamped to 1–100.

    Defined BEFORE /tasks/{task_id}: FastAPI matches routes in
    registration order, and "history" would otherwise be read as a
    task id and 404."""
    limit = max(1, min(100, int(limit)))
    return {"tasks": memory.recent_tasks(limit)}


@app.get("/tasks/{task_id}")
def get_task(task_id: str):
    task = task_store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    task["pending_approval"] = approvals.pending_for_task(task_id)
    return task


@app.get("/browser/shot")
def browser_shot():
    """Latest screenshot of the agent's browser — the chat's live view.

    The agent refreshes workspace/screenshots/live.png after every browser
    step; browser steps carry this URL (cache-busted) so the UI can show
    the browser in a small window inside the chat.
    """
    path = settings.workspace_dir / "screenshots" / "live.png"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No browser screenshot yet.")
    # A planted live.png symlink must not serve files outside the
    # workspace (the screenshot writer refuses symlinked dirs too).
    if not path.resolve().is_relative_to(settings.workspace_dir):
        raise HTTPException(status_code=404, detail="No browser screenshot yet.")
    return FileResponse(
        path, media_type="image/png", headers={"Cache-Control": "no-store"}
    )


@app.get("/browser/state")
def browser_state():
    """State of the in-chat browser panel: whether a page is open, the
    active tab's URL + title, who is driving (agent or user), and
    every open tab (tabs: [{id, url, title, active}], active_tab).
    The panel polls this about once a second while it is visible."""
    return browser_tool.live_state()


@app.post("/browser/open")
def open_browser_url(req: BrowserOpenRequest):
    """Open a URL in the agent browser's active tab — the page
    shows live in the chat panel, same as when the agent opens a page.
    The browser must actually launch, so a failure comes back as a
    plain-English 400 instead of a crash — and the message says what
    actually failed: a bad URL, a browser that wouldn't start, or a
    site that didn't load (those are three different fixes)."""
    if browser_tool.is_user_controlled():
        raise HTTPException(
            status_code=409,
            detail="You have control of the browser — tap 'Give back "
                   "to Linda' first.")
    try:
        result = browser_tool.browser_open(url=req.url)
    except ValueError as exc:
        # Plain-English validation from the tool itself (bad scheme,
        # credentials in the URL, ...) — the message is the answer.
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 — browser launch can fail many ways
        # Path only, no query string: a signed URL's token must not
        # land in the server log.
        logger.warning("Browser open failed for %s",
                       req.url.split("?", 1)[0][:200], exc_info=True)
        msg = str(exc)
        if "Could not launch Chromium" in msg:
            detail = "Couldn't open that page — the browser didn't start."
        elif msg.startswith("Couldn't open "):
            detail = msg  # plain-English navigation failure from the tool
        else:
            detail = ("Couldn't open that page — the site didn't load. "
                      "Check the address and your connection.")
        raise HTTPException(status_code=400, detail=detail)
    state = browser_tool.live_state()
    return {"ok": True, "result": result, "state": state}


@app.post("/browser/control")
def browser_control(req: BrowserControlRequest):
    """Take control / give it back. While the user has control, the
    agent waits before its next browser step (agent.py) and the panel
    forwards the user's clicks/typing via /browser/input."""
    if req.action == "take":
        return browser_tool.take_control()
    return browser_tool.release_control()


@app.post("/browser/input")
def browser_input(req: BrowserInputRequest):
    """Forward one panel interaction into the page: click/type/key/
    scroll, or navigation (navigate/back/forward/reload/new_tab/
    close_tab/switch_tab). Only honoured while the user has control
    — otherwise 409, so a stray tap can never fight the agent for
    the browser. Returns the fresh panel state either way; a plain
    user-facing problem (bad address, tab already closed) comes back
    as 400 with the message + state, so the panel can show it."""
    if not browser_tool.is_user_controlled():
        return JSONResponse(
            status_code=409,
            content={"detail": "You don't have control of the browser — "
                               "tap 'Take control' first.",
                     **browser_tool.live_state()},
        )
    try:
        browser_tool.user_input(
            req.type, x=req.x, y=req.y, text=req.text,
            key=req.key, dy=req.dy, tab_id=req.tab_id,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), **browser_tool.live_state()},
        )
    except Exception:  # noqa: BLE001 — panel input is best-effort
        logger.warning("Browser panel input failed", exc_info=True)
    return browser_tool.live_state()


@app.post("/browser/stop")
def browser_stop():
    """The browser panel's "Stop task" button: ask the running task
    to stop at its next checkpoint (same mechanism as
    POST /tasks/{id}/stop, but the panel doesn't know the task id —
    the UI only ever runs one task at a time). Also wakes a loop
    sitting on an approval, and the agent loop checks the flag while
    waiting for the user to give back browser control, so a stop
    lands even mid-wait."""
    stopped = task_store.request_stop_all()
    for task_id in stopped:
        approvals.cancel_for_task(task_id)
    if not stopped:
        return {"ok": False, "stopped": 0,
                "message": "No task is running — nothing to stop."}
    return {"ok": True, "stopped": len(stopped),
            "message": "Stopping the task — it will stop as "
                       "soon as the current step finishes."}


@app.get("/tasks")
def list_tasks():
    return {"tasks": task_store.list_recent()}


# --- Backup / export --------------------------------------------------------
# One JSON file with every chat + transcript, saved facts and the task
# history. No secrets ever — .env, API keys and messaging tokens are
# NOT in the backup, so the file is safe to keep or move around.
@app.get("/backup/export")
def export_backup():
    # Streamed, not built in memory: a long history (hundreds of chats
    # x 200 messages, 5000 tasks) used to be materialised twice over
    # (dict + serialised JSON) before the first byte left the server.
    return StreamingResponse(memory.iter_export_json(),
                             media_type="application/json")


@app.post("/backup/restore")
def restore_backup(req: RestoreBackupRequest):
    """Import a backup file. Merge (default) only adds — current chats
    are never deleted. Replace wipes everything first and needs the
    explicit confirm_replace flag, so it can never happen by accident."""
    if req.mode == "replace" and not req.confirm_replace:
        raise HTTPException(
            status_code=400,
            detail="Replace wipes all current chats, tasks and saved "
                   "facts — confirm it first.",
        )
    try:
        counts = memory.restore_data(req.backup, req.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if req.mode == "replace":
        message = ("Backup restored — everything was replaced with the "
                   "backup's chats.")
    else:
        message = ("Backup imported — the backup's chats were added "
                   "alongside your current ones.")
    return {"ok": True, "mode": req.mode, "restored": counts,
            "message": message}


@app.post("/tasks/{task_id}/approve")
def approve_task(task_id: str, req: ApproveRequest):
    pending = approvals.pending_for_task(task_id)
    if not pending:
        raise HTTPException(
            status_code=404, detail="There is no pending approval for this task."
        )
    if not approvals.decide(pending["id"], req.approve):
        # The approval was already decided or cancelled (Stop, timeout)
        # between the check above and this call — say so honestly
        # instead of claiming the click approved something.
        raise HTTPException(
            status_code=409,
            detail="That approval was already decided or cancelled — "
                   "the task has moved on.",
        )
    return {"ok": True, "approved": req.approve}


@app.post("/tasks/{task_id}/stop")
def stop_task(task_id: str):
    task = task_store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if task["status"] not in ("running", "waiting_approval", "queued"):
        raise HTTPException(
            status_code=400,
            detail="This task has already finished — there's nothing to stop.",
        )
    # Wake the loop up if it is sitting on an approval, then flag the stop.
    approvals.cancel_for_task(task_id)
    if not task_store.request_stop(task_id):
        # Finished between the status check and here.
        raise HTTPException(
            status_code=400,
            detail="This task has already finished — there's nothing to stop.")
    return {"ok": True, "message": "Stopping the task — it will stop as "
                                   "soon as the current step finishes."}


@app.get("/memory")
def list_memory():
    """Everything Linda remembers about the user — the Settings
    "What Linda remembers about you" list. Plain key/value facts,
    newest first; the user can add and delete them right there."""
    return {"memories": memory.list_memories_detailed()}


class MemoryFactRequest(BaseModel):
    """One fact to remember (from Settings). The key is a short name
    ("name", "github_username"); the value is the fact itself."""

    key: str
    value: str

    @field_validator("key")
    @classmethod
    def _check_key(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Give the fact a short name (like 'name').")
        if len(v) > 64:
            raise ValueError("That name is too long — 64 characters max.")
        return v

    @field_validator("value")
    @classmethod
    def _check_value(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("The fact itself is empty — type what to remember.")
        if len(v) > 500:
            raise ValueError("That fact is too long — 500 characters max.")
        return v


@app.post("/memory")
def add_memory(req: MemoryFactRequest):
    """Save (or update) one remembered fact from Settings. The agent
    sees it from the next task on."""
    # Same safety net as the agent's memory_remember: a one-time
    # code is never persisted, whoever typed it.
    memory.remember(req.key, redact_otp_text(req.value))
    return {"ok": True, "memories": memory.list_memories_detailed()}


@app.delete("/memory/{key:path}")
def remove_memory(key: str):
    """Forget one fact. The agent stops knowing it from the next
    task on."""
    if not memory.delete_memory(key):
        raise HTTPException(status_code=404, detail="That fact isn't saved.")
    return {"ok": True, "memories": memory.list_memories_detailed()}


@app.get("/messaging/pending")
def messaging_pending():
    """Outstanding secure-box credential requests — what the chat UI
    shows a masked input card for. Recomputed live: a field that got
    filled (secure box or .env by hand) drops out, and a fully
    satisfied request is cleared. Only field NAMES leave the server."""
    pending = []
    for req in messaging_store.get_pending_credentials():
        platform = req["platform"]
        still = [f for f in req["fields"]
                 if f in messaging_tool.missing_fields(platform)]
        if still:
            pending.append({"platform": platform, "fields": still})
        else:
            messaging_store.clear_pending_credential(platform)
    return {"pending": pending}


@app.post("/messaging/credentials")
def save_messaging_credentials_endpoint(req: MessagingCredentialsRequest):
    """Save messaging credentials from the in-chat secure box. Values go
    to .env (same pattern as the Gemini key) and apply live. The moment
    a platform has its token + target id, auto-reply switches ON by
    itself — the user pastes once and it just starts. The response
    never contains a full secret, only masked previews."""
    platform = (req.platform or "").strip().lower()
    if platform not in ("whatsapp", "instagram"):
        raise HTTPException(
            status_code=400,
            detail="Platform must be 'whatsapp' or 'instagram'.",
        )
    if not isinstance(req.values, dict):
        raise HTTPException(status_code=400,
                            detail="Values must be an object.")
    for field, value in req.values.items():
        if field not in ("token", "target_id", "verify_token", "app_secret"):
            raise HTTPException(
                status_code=400, detail=f"Unknown credential field: {field}.")
        if value is None:
            continue
        value = str(value).strip()
        if not value:
            continue
        if field == "target_id":
            if len(value) > 120 or any(ch.isspace() for ch in value):
                raise HTTPException(
                    status_code=400,
                    detail="The ID looks wrong — copy-paste the full ID "
                           "from the Meta dashboard.")
        elif (len(value) < 10 or len(value) > 4096
              or any(ch.isspace() for ch in value)):
            raise HTTPException(
                status_code=400,
                detail="The token/secret looks wrong — paste the full "
                       "value (available from the Meta dashboard).")
    req.platform = platform
    values = {k: str(v).strip() for k, v in (req.values or {}).items()
              if v is not None and str(v).strip()}
    # Only fields this platform actually has (unknown keys are dropped).
    allowed = MESSAGING_CREDENTIAL_KEYS.get(req.platform, {})
    values = {k: v for k, v in values.items() if k in allowed}
    if not values:
        raise HTTPException(
            status_code=400,
            detail="Enter something — all fields are empty.",
        )
    try:
        saved = save_messaging_credentials(req.platform, values)
    except Exception:  # noqa: BLE001
        logger.exception("Failed to save messaging credentials")
        raise HTTPException(
            status_code=500,
            detail="Couldn't save — there's a problem writing the .env file.",
        )
    # Field names only in the log — never values.
    logger.info("Messaging credentials saved: %s %s", req.platform, saved)
    result = messaging_tool.complete_setup(req.platform)
    name = "WhatsApp" if req.platform == "whatsapp" else "Instagram"
    if result["enabled"] and not result["still_missing"]:
        message = (f"Done — {name} auto-reply is on. From now on I'll "
                   f"reply to incoming messages myself.")
    elif result["enabled"]:
        if "verify_token" in result["still_missing"]:
            message = (f"Saved, and {name} auto-reply is on — only the "
                       f"verify token is still missing; add that too and the "
                       f"webhook will work (otherwise no messages will arrive).")
        else:
            message = (f"Saved, and {name} auto-reply is on. "
                       f"(The app secret is still missing — it's optional, "
                       f"used for the webhook signature check.)")
    else:
        missing = ", ".join(result["still_missing"]) or "some fields"
        message = (f"Saved — {missing} still missing. Add those too, "
                   f"then auto-reply will turn on.")
    return {
        "ok": True,
        "platform": req.platform,
        "saved": saved,
        "masked": {f: mask_secret(values[f]) for f in saved},
        "enabled": result["enabled"],
        "still_missing": result["still_missing"],
        "message": message,
    }


# Serve the chat UI (index.html, app.js, style.css, PWA files) at /.
# Mounted last so API routes above take precedence.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
