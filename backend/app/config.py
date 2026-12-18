"""Linda configuration — everything comes from environment variables / .env.

No secrets are ever hardcoded here. The Settings screen in the app writes
changes to .env and applies them live (no restart needed for any setting
the UI offers). .env itself is git-ignored; copy .env.example to .env if
you prefer editing the file by hand.
"""
import os
import re
import tempfile
import threading
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

# Project root: linda-ai/ (this file lives at backend/app/config.py)
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Where settings live. LINDA_ENV_FILE lets tests point at a temp file.
ENV_PATH = Path(os.getenv("LINDA_ENV_FILE", str(BASE_DIR / ".env")))

# Every env key refresh() reads. The process-environment values are
# snapshotted BEFORE .env is loaded: refresh() must tell "set in the
# real environment" (cloud deploy) apart from "was in .env last time".
# The old refresh used load_dotenv(override=True) + os.getenv, so
# hand-deleting a key line from .env never took effect — the value
# stayed in os.environ and the "deleted" API key kept working (and
# Settings > View still revealed it) until a restart.
_KNOWN_ENV_KEYS = (
    "MODEL_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL",
    "GROQ_API_KEY", "GROQ_MODEL", "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL",
    "OPENAI_API_KEY", "OPENAI_MODEL", "APPROVAL_MODE",
    "BROWSER_HEADLESS", "MAX_AGENT_STEPS", "API_TOKEN",
    "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET",
    "INSTAGRAM_TOKEN", "INSTAGRAM_PAGE_ID",
    "INSTAGRAM_VERIFY_TOKEN", "INSTAGRAM_APP_SECRET",
)
_PROCESS_ENV = {k: os.environ[k] for k in _KNOWN_ENV_KEYS
                if k in os.environ}


def _read_env_file() -> dict:
    """The .env file's current values as a dict ({} when unreadable —
    a directory named .env or bad permissions must not block startup;
    process-env values and defaults then apply)."""
    try:
        values = dotenv_values(ENV_PATH)
    except Exception:  # noqa: BLE001 — startup must not die on this
        return {}
    return {k: (v or "") for k, v in values.items() if k}


def _write_env_text_atomically(text: str) -> None:
    """Replace .env with `text` in one atomic step: write a temp file
    in the same directory, fsync, then os.replace() over .env.

    The old save loop called dotenv set_key once per key, so a crash
    or disk error mid-save persisted a PARTIAL mix (e.g. provider
    switched to Groq but its API key never written — broken on next
    start), and a crash inside a rewrite could truncate .env and
    lose every key including messaging tokens. With temp+rename the
    file is always either the complete old version or the complete
    new one. The temp file is created owner-only (0o600) so the
    secrets are never briefly world-readable."""
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(ENV_PATH.parent), prefix=".env.tmp.")
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass  # Windows: ACLs, no chmod — best effort only
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as tmp:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, ENV_PATH)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    # Best-effort directory fsync so the rename itself survives a
    # power cut (not available on Windows).
    try:
        dir_fd = os.open(str(ENV_PATH.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def _format_env_value(value: str) -> str:
    """Quote a value exactly like dotenv set_key(quote_mode="always")
    did, so values round-trip through dotenv_values unchanged
    (single-quoted, backslash and quote escaped)."""
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def _apply_env_updates(text: str, updates: dict) -> str:
    """Return `text` with every KEY in `updates` set, in one pass.
    Comments, blank lines, unknown keys (HOST/PORT, messaging
    tokens, ...) and key order are preserved; a duplicated key line
    collapses to the first occurrence so the saved value is the one
    dotenv_values reads back; new keys append at the end."""
    remaining = dict(updates)
    out_lines = []
    for line in text.splitlines():
        match = re.match(r"^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_]*)(\s*=)",
                         line)
        if match and match.group(2) in updates:
            key = match.group(2)
            if key in remaining:
                out_lines.append(
                    f"{match.group(1)}{key}="
                    f"{_format_env_value(remaining.pop(key))}")
            # else: duplicate line for a key just written — drop it
            continue
        out_lines.append(line)
    for key, value in remaining.items():
        out_lines.append(f"{key}={_format_env_value(value)}")
    return "\n".join(out_lines) + "\n"


def _heal_env_encoding() -> None:
    """Re-encode a legacy-encoded .env to UTF-8, if needed.

    Older builds on Windows could write .env in the locale codec
    (cp1252) — Path.write_text() without an encoding does that — and
    python-dotenv reads UTF-8, so load_dotenv would raise
    UnicodeDecodeError and the app would not start. Heal once, quietly;
    never block startup on this.
    """
    try:
        if ENV_PATH.exists():
            ENV_PATH.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            text = ENV_PATH.read_text(encoding="cp1252")
            _write_env_text_atomically(text)
        except Exception:  # noqa: BLE001 — startup must not die on this
            pass
    except OSError:
        # .env unreadable for another reason (a directory named .env,
        # missing permissions) — never block startup on this either;
        # load_dotenv below just finds nothing and defaults apply.
        pass


_heal_env_encoding()
load_dotenv(ENV_PATH)

# Keys the Settings UI may change, with their .env names.
# NOTE: WhatsApp/Instagram tokens and IDs are deliberately NOT here
# (v0.7) — they come only from .env, and auto-reply is switched ON/OFF
# by talking to Linda in chat, never from Settings.
SETTABLE_KEYS = {
    "provider": "MODEL_PROVIDER",
    "gemini_api_key": "GEMINI_API_KEY",
    "gemini_model": "GEMINI_MODEL",
    "groq_api_key": "GROQ_API_KEY",
    "groq_model": "GROQ_MODEL",
    "openrouter_api_key": "OPENROUTER_API_KEY",
    "openrouter_model": "OPENROUTER_MODEL",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "anthropic_model": "ANTHROPIC_MODEL",
    "openai_api_key": "OPENAI_API_KEY",
    "openai_model": "OPENAI_MODEL",
    "approval_mode": "APPROVAL_MODE",
    "browser_headless": "BROWSER_HEADLESS",
    "max_agent_steps": "MAX_AGENT_STEPS",
}


# --- Brain providers (BYOK — bring your own key) -------------------------
# The provider dropdown in Settings is the source of truth: whichever
# provider is picked here is the one the agent talks to. Keys live only
# in .env (via the Settings save path) — never in code, never logged.
# "free" is honest, not a price promise: Gemini / Groq / OpenRouter all
# have a free tier or free models; Claude / ChatGPT need paid credits.
# Default models are real ids, verified against the providers' docs
# Dec 2026; each can be overridden in .env (e.g. GROQ_MODEL=...).
PROVIDERS = {
    "gemini": {
        "label": "Gemini",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-2.5-flash",
        "free": True,
        "key_hint": "aistudio.google.com → Get API key",
    },
    "groq": {
        "label": "Groq",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "llama-3.3-70b-versatile",
        "free": True,
        "key_hint": "console.groq.com → API Keys",
    },
    "openrouter": {
        "label": "OpenRouter",
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "free": True,
        "key_hint": "openrouter.ai → Keys",
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "key_env": "ANTHROPIC_API_KEY",
        "model_env": "ANTHROPIC_MODEL",
        "default_model": "claude-sonnet-4-5",
        "free": False,
        "key_hint": "console.anthropic.com → API Keys",
    },
    "openai": {
        "label": "OpenAI ChatGPT",
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "default_model": "gpt-4o-mini",
        "free": False,
        "key_hint": "platform.openai.com → API Keys",
    },
}

# Key prefixes that identify a provider RELIABLY. Anything else is a
# hint at most: a bare "sk-..." key is ambiguous (OpenAI and Groq both
# use it), so it must never auto-pick a provider — the dropdown decides.
_KEY_PREFIX_HINTS = (
    ("AIza", "gemini"),
    ("gsk_", "groq"),
    ("sk-or-", "openrouter"),
    ("sk-ant-", "anthropic"),
    ("sk-proj-", "openai"),
)


def detect_provider_hint(key: str):
    """Guess a provider from a pasted key's prefix, or None.

    Only used to pre-fill the Settings dropdown — never to pick the
    provider on its own. Returns None for ambiguous/unknown keys."""
    key = (key or "").strip()
    for prefix, provider in _KEY_PREFIX_HINTS:
        if key.startswith(prefix):
            return provider
    return None


def _int_env(name: str, default: int) -> int:
    """Read an int from the environment, falling back safely on junk."""
    return _int_value(os.getenv(name), default)


def _int_value(value, default: int) -> int:
    """Parse an int from a raw env value, falling back safely on junk."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def mask_secret(value: str) -> str:
    """Mask a secret for display: 'AIza••••••••3f9a'. Empty stays empty."""
    if not value:
        return ""
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:4]}{'•' * 8}{value[-4:]}"


def _default_data_dir() -> Path:
    """Where chat history + task history live when DATA_DIR isn't set.

    An existing app-folder database wins (older installs keep their
    history exactly where it is). Otherwise use a stable per-user home
    (~/.linda/data) so re-downloading the app into a fresh folder
    doesn't look like a brand-new user with no chat history.
    """
    legacy = BASE_DIR / "data"
    if (legacy / "satyam.db").exists():
        return legacy
    return Path.home() / ".linda" / "data"


class Settings:
    app_name = "Linda"
    app_version = "0.11.0"

    # Class-level defaults (also used before __init__ runs). Live values
    # always live on the instance — refresh() updates instance attributes,
    # so direct assignment (tests, one-off overrides) and refresh() can
    # never disagree about which value is current.
    # The brain is Google Gemini's free-tier API (needs GEMINI_API_KEY,
    # no card). Leftover keys in an old .env (OLLAMA_*) are simply never
    # read, so startup can't crash on them. Other providers (Groq,
    # OpenRouter, Claude, ChatGPT) are picked in Settings — see PROVIDERS.
    provider = "gemini"
    gemini_api_key = ""
    gemini_model = "gemini-2.5-flash"
    groq_api_key = ""
    groq_model = "llama-3.3-70b-versatile"
    openrouter_api_key = ""
    openrouter_model = "meta-llama/llama-3.3-70b-instruct:free"
    anthropic_api_key = ""
    anthropic_model = "claude-sonnet-4-5"
    openai_api_key = ""
    openai_model = "gpt-4o-mini"
    approval_mode = "auto"
    browser_headless = True
    max_steps = 15
    host = "127.0.0.1"
    port = 8000
    # Server API token (env API_TOKEN). Empty = no auth (laptop use).
    # Set on the cloud server so strangers can't use YOUR agent — this is
    # not a restriction on the agent itself, only a lock on the front door.
    # Never settable from the Settings UI (that would defeat the point).
    api_token = ""
    # WhatsApp / Instagram auto-reply (v0.6) — official Meta APIs only.
    # Tokens/IDs are env-only (v0.7): they come from .env, never from the
    # Settings UI, never from chat. The ON/OFF switch lives in SQLite
    # (messaging.store) and is flipped by chat commands, not by .env.
    whatsapp_token = ""
    whatsapp_phone_number_id = ""
    whatsapp_verify_token = ""
    whatsapp_app_secret = ""
    instagram_token = ""
    instagram_page_id = ""
    instagram_verify_token = ""
    instagram_app_secret = ""

    def __init__(self):
        # --- Brain settings (Gemini key/model, approval, browser) -------
        self.refresh()
        # --- Paths (server-level, not in the Settings UI) ---------------
        self.workspace_dir = Path(
            os.getenv("WORKSPACE_DIR", str(BASE_DIR / "workspace"))
        ).resolve()
        self.data_dir = Path(
            os.getenv("DATA_DIR", str(_default_data_dir()))
        ).resolve()
        self.host = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
        port = _int_env("PORT", 8000)
        self.port = port if 1 <= port <= 65535 else 8000

    def refresh(self):
        """Re-read .env and update all settings live. No restart needed.

        The .env file is the source of truth for the Settings UI, so it
        overrides process env vars here. A key absent from .env falls
        back to the value the process started with (cloud deploy env
        vars) — never to a stale value an earlier .env load left in
        os.environ, so hand-deleting a key line from .env really
        removes that key.
        """
        file_values = _read_env_file()

        def env(name, default=""):
            if name in file_values:
                return file_values[name]
            return _PROCESS_ENV.get(name, default)

        # Keep os.environ truthful too (child processes inherit it):
        # file value when present, else the original process value,
        # else absent.
        for name in _KNOWN_ENV_KEYS:
            if name in file_values:
                os.environ[name] = file_values[name]
            elif name in _PROCESS_ENV:
                os.environ[name] = _PROCESS_ENV[name]
            else:
                os.environ.pop(name, None)
        provider = env("MODEL_PROVIDER", "gemini").strip().lower()
        # An unknown provider name in .env (typo, old value) must never
        # break startup — fall back to Gemini, the default.
        self.provider = provider if provider in PROVIDERS else "gemini"
        self.gemini_api_key = env("GEMINI_API_KEY", "").strip()
        # Free-tier model (verified Nov 2026). If Google ever rejects this id,
        # try gemini-3.8-flash or gemini-3.5-flash-lite — both also have a free tier.
        self.gemini_model = (env("GEMINI_MODEL", "gemini-2.5-flash").strip()
                             or PROVIDERS["gemini"]["default_model"])
        self.groq_api_key = env("GROQ_API_KEY", "").strip()
        self.groq_model = (env(
            "GROQ_MODEL", PROVIDERS["groq"]["default_model"]).strip()
            or PROVIDERS["groq"]["default_model"])
        self.openrouter_api_key = env("OPENROUTER_API_KEY", "").strip()
        self.openrouter_model = (env(
            "OPENROUTER_MODEL", PROVIDERS["openrouter"]["default_model"]).strip()
            or PROVIDERS["openrouter"]["default_model"])
        self.anthropic_api_key = env("ANTHROPIC_API_KEY", "").strip()
        self.anthropic_model = (env(
            "ANTHROPIC_MODEL", PROVIDERS["anthropic"]["default_model"]).strip()
            or PROVIDERS["anthropic"]["default_model"])
        self.openai_api_key = env("OPENAI_API_KEY", "").strip()
        self.openai_model = (env(
            "OPENAI_MODEL", PROVIDERS["openai"]["default_model"]).strip()
            or PROVIDERS["openai"]["default_model"])
        # "auto" (default): every action runs immediately, no prompts.
        # "ask": external actions (git push/clone, Kaggle submit) pause and
        # wait for a one-click Approve/Reject in the UI. Nothing else is
        # ever blocked.
        approval = env("APPROVAL_MODE", "auto").strip().lower()
        self.approval_mode = approval if approval in ("auto", "ask") else "auto"
        # Headless (panel mode) by default: the browser lives inside the
        # chat as a live panel with a "Take control" button, so no
        # separate window pops up. Settings can switch it back to a
        # visible on-screen window.
        headless = env("BROWSER_HEADLESS", "true").strip().lower()
        # Empty or unrecognised = the default (headless panel mode);
        # only an explicit false-ish value opens a visible window.
        self.browser_headless = headless not in (
            "false", "0", "no", "off")
        # Same 1-50 range the Settings UI enforces — a hand-edited .env
        # must not make tasks effectively unbounded (or zero-step).
        self.max_steps = max(1, min(50, _int_value(env("MAX_AGENT_STEPS"), 15)))
        # Server API token — env-only, never in the Settings UI.
        self.api_token = env("API_TOKEN", "").strip()
        # WhatsApp / Instagram auto-reply (v0.6). Tokens/secrets are
        # env-only (v0.7) — read from .env, never settable from the UI.
        self.whatsapp_token = env("WHATSAPP_TOKEN", "").strip()
        self.whatsapp_phone_number_id = env(
            "WHATSAPP_PHONE_NUMBER_ID", "").strip()
        self.whatsapp_verify_token = env(
            "WHATSAPP_VERIFY_TOKEN", "").strip()
        self.whatsapp_app_secret = env("WHATSAPP_APP_SECRET", "").strip()
        self.instagram_token = env("INSTAGRAM_TOKEN", "").strip()
        self.instagram_page_id = env("INSTAGRAM_PAGE_ID", "").strip()
        self.instagram_verify_token = env(
            "INSTAGRAM_VERIFY_TOKEN", "").strip()
        self.instagram_app_secret = env("INSTAGRAM_APP_SECRET", "").strip()

    def provider_label(self, provider: str | None = None) -> str:
        """Display name of a provider id ("Groq"); unknown ids echo back."""
        pid = str(provider or self.provider or "gemini").strip().lower()
        return PROVIDERS.get(pid, {}).get("label", pid)

    def key_for(self, provider: str) -> str:
        """The saved API key for a provider id ("" when none is set)."""
        pid = str(provider or "").strip().lower()
        return getattr(self, f"{pid}_api_key", "") if pid in PROVIDERS else ""

    def model_for(self, provider: str) -> str:
        """The model id for a provider id (its default when unset)."""
        pid = str(provider or "").strip().lower()
        if pid not in PROVIDERS:
            return PROVIDERS["gemini"]["default_model"]
        return getattr(self, f"{pid}_model", "") or PROVIDERS[pid]["default_model"]

    def active_key(self) -> str:
        """The saved API key for the currently selected provider."""
        return self.key_for(self.provider)

    def active_model(self) -> str:
        """The model id for the currently selected provider."""
        return self.model_for(self.provider)

    def public_dict(self) -> dict:
        """Settings safe to send to the UI — secrets are masked.

        No messaging fields (v0.7): messaging is controlled from chat,
        and its tokens live in .env only — the Settings UI shows neither.
        The legacy gemini_* fields stay so older clients keep working;
        "provider" / "model" / "key_set" describe the ACTIVE provider.
        """
        out = {
            "provider": self.provider,
            "provider_label": self.provider_label(),
            "model": self.active_model(),
            "key_set": bool(self.active_key()),
            "key_masked": mask_secret(self.active_key()),
            "gemini_api_key_masked": mask_secret(self.gemini_api_key),
            "gemini_key_set": bool(self.gemini_api_key),
            "gemini_model": self.gemini_model,
            "approval_mode": self.approval_mode,
            "browser_headless": self.browser_headless,
            "max_agent_steps": self.max_steps,
        }
        for pid in PROVIDERS:
            out[f"{pid}_key_set"] = bool(self.key_for(pid))
            out[f"{pid}_key_masked"] = mask_secret(self.key_for(pid))
            out[f"{pid}_model"] = self.model_for(pid)
        return out


settings = Settings()
settings.workspace_dir.mkdir(parents=True, exist_ok=True)
settings.data_dir.mkdir(parents=True, exist_ok=True)

# Seed site-profiles.yaml into the workspace once: the agent reads it
# with files_read, which is sandboxed to the workspace — the copy at
# the project root was unreachable, so the per-site notes never
# applied and every named-site task burned a step on "File not
# found". Seeding (not overwriting) keeps the user's workspace copy
# authoritative after the first run, and works in Docker where the
# workspace is a volume shadowing the image copy.
try:
    _profiles_src = BASE_DIR / "site-profiles.yaml"
    _profiles_dst = settings.workspace_dir / "site-profiles.yaml"
    if _profiles_src.exists() and not _profiles_dst.exists():
        _profiles_dst.write_bytes(_profiles_src.read_bytes())
except OSError:
    pass  # notes are optional; never block startup on them


# Serialises .env writes: Settings save, secure-box save and the
# Gemini fallback-model save can run on different threads, and
# interleaved read-modify-write saves could lose each other's values.
_ENV_WRITE_LOCK = threading.Lock()


def _restrict_env_permissions() -> None:
    """Best-effort owner-only .env (it holds API keys/tokens).
    A no-op where chmod doesn't apply (Windows ACLs)."""
    try:
        os.chmod(ENV_PATH, 0o600)
    except OSError:
        pass


def _ensure_env_file(header: str) -> None:
    """Make sure .env exists and is readable as UTF-8.

    On Windows, Path.write_text() without an encoding uses the locale
    codec (cp1252), which turns the em dash in the header into a byte
    python-dotenv (UTF-8) cannot read back — the Settings save then
    fails with "problem writing the .env file". Always write UTF-8,
    and heal a .env an older build already wrote in a legacy encoding
    by re-encoding it once.
    """
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not ENV_PATH.exists():
        _write_env_text_atomically(header)
        return
    _heal_env_encoding()


def save_settings(values: dict) -> None:
    """Persist validated settings to .env (creating it if needed) and
    apply them live. Only keys in SETTABLE_KEYS are written; everything
    else in .env (comments, HOST/PORT, etc.) is left untouched.

    `values` uses the UI field names (e.g. "gemini_model"); a value of
    None means "leave this key alone". An empty string for gemini_api_key
    clears the key.
    """
    updates = {}
    for field, env_key in SETTABLE_KEYS.items():
        if field not in values or values[field] is None:
            continue
        value = values[field]
        if isinstance(value, bool):
            value = "true" if value else "false"
        updates[env_key] = str(value)
    with _ENV_WRITE_LOCK:
        _ensure_env_file("# Linda settings — created by the Settings screen.\n")
        # ONE atomic write for the whole save: a crash/error anywhere
        # leaves the previous .env fully intact, never a partial mix
        # (provider switched but its key missing, etc.).
        _write_env_text_atomically(
            _apply_env_updates(ENV_PATH.read_text(encoding="utf-8"),
                               updates))
        _restrict_env_permissions()
        settings.refresh()


# --- Messaging credentials (v0.7, secure box) -------------------------------
# Field names the secure-box endpoint accepts, mapped to .env keys.
# These are deliberately NOT in SETTABLE_KEYS: the Settings UI can never
# write them — only the in-chat secure box (or editing .env by hand).
MESSAGING_CREDENTIAL_KEYS = {
    "whatsapp": {
        "token": "WHATSAPP_TOKEN",
        "target_id": "WHATSAPP_PHONE_NUMBER_ID",
        "verify_token": "WHATSAPP_VERIFY_TOKEN",
        "app_secret": "WHATSAPP_APP_SECRET",
    },
    "instagram": {
        "token": "INSTAGRAM_TOKEN",
        "target_id": "INSTAGRAM_PAGE_ID",
        "verify_token": "INSTAGRAM_VERIFY_TOKEN",
        "app_secret": "INSTAGRAM_APP_SECRET",
    },
}


def save_messaging_credentials(platform: str, values: dict) -> list:
    """Persist messaging credentials from the secure box to .env and
    apply them live. `values` maps field names ("token", "target_id",
    "verify_token", "app_secret") to values; empty/None values are
    skipped (existing values stay). Returns the list of fields actually
    saved. Values are NEVER logged — only field names leave this
    function."""
    mapping = MESSAGING_CREDENTIAL_KEYS.get(platform, {})
    updates = {}
    saved = []
    for field, env_key in mapping.items():
        value = values.get(field)
        if value is None:
            continue
        value = str(value).strip()
        if not value:
            continue
        updates[env_key] = value
        saved.append(field)
    with _ENV_WRITE_LOCK:
        _ensure_env_file("# Linda settings — created by the secure box.\n")
        # Same single atomic write as save_settings (see there).
        _write_env_text_atomically(
            _apply_env_updates(ENV_PATH.read_text(encoding="utf-8"),
                               updates))
        _restrict_env_permissions()
        settings.refresh()
    return saved
