"""Model router — the agent's brain.

Multi-provider (BYOK): the provider picked in Settings decides which
API answers — Google Gemini (default, free tier), Groq, OpenRouter,
Anthropic Claude or OpenAI ChatGPT. Every provider runs the SAME agent
flow: the same system prompt and the same JSON tool-call contract, so
switching brains never changes what the agent can do, only which
model answers.

  * Groq / OpenRouter / OpenAI: OpenAI-compatible chat completions
    (POST {base}/chat/completions, Bearer key, messages as-is).
  * Claude: the native Messages API (POST /v1/messages, x-api-key
    header, system prompt as a top-level field, max_tokens required).
  * Gemini: the existing generateContent path, untouched in behaviour
    (404 model fallback + nudged retry for empty replies).

API shapes verified against the providers' docs, Dec 2026. Keys live
in .env (see config.py) and are never logged or printed.
"""
import json
import logging
import re
from urllib.parse import quote
import time

import httpx

from .config import PROVIDERS, settings

logger = logging.getLogger("linda.brain")

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# OpenAI-compatible chat-completion bases ("/chat/completions" is
# appended by the adapter). Module-level so tests can point them at a
# local stub server, like GEMINI_API_URL.
GROQ_API_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_API_BASE_URL = "https://openrouter.ai/api/v1"
OPENAI_API_BASE_URL = "https://api.openai.com/v1"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
# Pinned API version for Claude's Messages API (the documented value).
ANTHROPIC_VERSION = "2023-06-01"
# Claude requires a max_tokens ceiling on every call; 4096 leaves room
# for the agent's JSON tool calls without runaway cost.
ANTHROPIC_MAX_TOKENS = 4096

# If the configured Gemini model id is gone (404 — Google retires free-tier
# model ids from time to time), try these known free-tier ids next, in
# order. Whichever one answers is saved as the new configured model.
GEMINI_FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

# One retry after a short pause, for errors that are usually temporary
# (network hiccup, model still loading, rate limit). Permanent errors
# (no key, unknown model, bad request) are never retried.
RETRY_BACKOFF_SECONDS = 1.5

# Hard caps on provider reply size. A malfunctioning (or hostile)
# endpoint streaming forever used to grow `accumulated` without bound
# until the server ran out of memory; a real agent reply is a few KB
# of JSON, so 1M chars is generous. Past the cap the text so far is
# returned and the agent's JSON parser decides what to do with it.
MAX_REPLY_CHARS = 1_000_000
MAX_ERROR_BODY_BYTES = 64 * 1024


def _read_capped(resp, cap: int = MAX_ERROR_BODY_BYTES) -> str:
    """Read an error response body, bounded — resp.read() on a huge
    error page buffered the whole thing just to log 300 chars."""
    chunks = []
    total = 0
    for chunk in resp.iter_bytes():
        chunks.append(chunk)
        total += len(chunk)
        if total >= cap:
            break
    return b"".join(chunks)[:cap].decode("utf-8", "replace")


# Key-shaped strings a provider error body might echo back (OpenAI's
# 401 body literally contains the key that was sent). Anything that
# reaches a log line or a user-facing message goes through
# _redact_secrets first — keys must never leak either way.
_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"gsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{8,}"),
)


def _redact_secrets(text) -> str:
    """Mask saved API keys and key-shaped tokens in provider text."""
    out = str(text or "")
    for pid in PROVIDERS:
        key = settings.key_for(pid)
        if key and len(key) >= 8:
            out = out.replace(key, "••••")
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("••••", out)
    return out


class BrainCancelled(Exception):
    """The user stopped the task mid-reply. Not an error: the agent
    loop turns this into a clean "stopped" finish, and chat_stream
    must never fall back to a plain call after it."""


class BrainError(Exception):
    """Raised when the model cannot be reached or refuses the request.

    `transient=True` means "worth retrying once" (network/timeout/5xx/429).
    `timed_out=True` means the failure was a reply timeout specifically —
    the provider was slow or dead, not merely glitching (used by
    chat_stream to avoid a third 90s wait after two timed-out attempts).
    The message is always user-facing English — never a raw traceback.
    """

    def __init__(self, message: str, transient: bool = False,
                 timed_out: bool = False):
        super().__init__(message)
        self.transient = transient
        self.timed_out = timed_out


def chat(messages: list, temperature: float = 0.2, timeout: int = 180) -> str:
    """Send a chat history ([{"role": ..., "content": ...}, ...]) and get text.

    Transient failures are retried once after a short backoff.
    """
    try:
        return _chat_once(messages, temperature, timeout)
    except BrainError as e:
        if not e.transient:
            raise
        logger.warning("Brain call failed (transient), retrying once: %s", e)
        time.sleep(RETRY_BACKOFF_SECONDS)
        return _chat_once(messages, temperature, timeout)


def _chat_once(messages: list, temperature: float, timeout: int) -> str:
    provider = settings.provider
    if provider not in PROVIDERS:
        # settings.provider is validated on refresh(), but a direct
        # assignment (or a stale .env value) must never surface as a
        # raw KeyError that kills the task with a traceback.
        raise BrainError(
            f"Unknown provider '{provider}'. In Settings (⚙️), pick a "
            "provider from the list."
        )
    if provider == "gemini":
        # The Gemini path keeps its own 90s timeout + fallbacks.
        return _chat_gemini(messages, temperature, timeout=90)
    if provider == "anthropic":
        return _chat_anthropic(messages, temperature, timeout)
    # Groq / OpenRouter / OpenAI all speak OpenAI chat completions.
    base = {
        "groq": GROQ_API_BASE_URL,
        "openrouter": OPENROUTER_API_BASE_URL,
        "openai": OPENAI_API_BASE_URL,
    }[provider]
    return _chat_openai_compatible(
        messages, temperature, timeout, base_url=base, provider=provider)


# ---------------------------------------------------------------------------
# Streaming — the same providers, reply text as it arrives.
#
# chat_stream() is the streaming twin of chat(): it calls on_text with
# the accumulated reply after every chunk (the agent shows the
# user-visible slice live in the chat bubble) and returns the full
# text, so the JSON tool-call flow works exactly as before. Streaming
# is an enhancement, never a requirement: if a stream fails before
# any text arrives, chat_stream falls back to the plain chat() call
# (which has all the fallbacks and produces the user-facing error).
# If a stream dies after some text arrived, the text so far is
# returned and the agent's JSON parser decides what to do with it.
# ---------------------------------------------------------------------------
def chat_stream(messages: list, on_text=None, temperature: float = 0.2,
                timeout: int = 180, should_cancel=None) -> str:
    """Like chat(), but reports the reply as it streams in.

    on_text(accumulated) is called after every chunk that adds text
    (None = no live updates). Returns the full reply text.
    should_cancel() is polled between stream chunks: when it turns
    true the stream is abandoned at once (BrainCancelled) instead of
    making Stop wait for the whole reply — a long reply used to keep
    the composer locked for minutes after Stop was tapped."""
    _check_cancel(should_cancel)
    try:
        return _chat_stream_once(messages, temperature, timeout, on_text,
                                 should_cancel)
    except BrainError as e:
        _check_cancel(should_cancel)
        # No text arrived — streaming is unavailable for this call
        # (provider hiccup, a model without streaming, ...). The
        # plain call has all the fallbacks, so use it; its error (if
        # any) is the one the user sees.
        logger.warning("Streaming failed before any text (%s); "
                       "falling back to a normal call", e)
        if getattr(e, "timed_out", False):
            # Worst-case stall chain, measured at ~271.9s: the stream
            # already burned one full timeout (90s for Gemini), then
            # chat() burned two more (attempt + retry). The plain call
            # IS the retry after the stream attempt — one plain attempt
            # with its full timeout, no further retry. A slow-but-alive
            # reply still gets its whole timeout; only the third
            # consecutive timeout (after ~180s of silence) is cut.
            return _chat_once(messages, temperature, timeout)
        return chat(messages, temperature, timeout)


def _check_cancel(should_cancel):
    if should_cancel is not None:
        try:
            if should_cancel():
                raise BrainCancelled()
        except BrainCancelled:
            raise
        except Exception:  # noqa: BLE001 — a broken probe never blocks
            logger.warning("should_cancel probe failed", exc_info=True)


def _chat_stream_once(messages: list, temperature: float, timeout: int,
                      on_text, should_cancel=None) -> str:
    provider = settings.provider
    if provider not in PROVIDERS:
        raise BrainError(
            f"Unknown provider '{provider}'. In Settings (⚙️), pick a "
            "provider from the list."
        )
    if provider == "gemini":
        # The Gemini path keeps its own 90s timeout + fallbacks.
        return _stream_gemini(messages, temperature, timeout=90,
                              on_text=on_text,
                              should_cancel=should_cancel)
    if provider == "anthropic":
        return _stream_anthropic(messages, temperature, timeout, on_text,
                                 should_cancel)
    base = {
        "groq": GROQ_API_BASE_URL,
        "openrouter": OPENROUTER_API_BASE_URL,
        "openai": OPENAI_API_BASE_URL,
    }[provider]
    return _stream_openai_compatible(
        messages, temperature, timeout, base_url=base, provider=provider,
        on_text=on_text, should_cancel=should_cancel)


def _emit(on_text, accumulated: str):
    """Report streamed text so far. A broken UI callback must never
    break the brain call."""
    if on_text is not None:
        try:
            on_text(accumulated)
        except Exception:  # noqa: BLE001 — UI updates are best-effort
            logger.warning("on_text callback failed", exc_info=True)


def _stream_transport_error(provider: str, exc: Exception,
                            accumulated: str) -> str:
    """Mid-stream transport failure: keep the text already received,
    or raise a transient BrainError when nothing arrived yet (the
    caller then falls back to the plain call)."""
    if accumulated:
        logger.warning("%s stream cut off mid-reply; keeping %d chars",
                       provider, len(accumulated))
        return accumulated
    label = settings.provider_label(provider)
    if isinstance(exc, httpx.ConnectError):
        raise BrainError(
            f"Couldn't connect to the {label} API. Check your internet.",
            transient=True,
        )
    if isinstance(exc, httpx.TimeoutException):
        raise BrainError(
            f"The {label} API took too long to reply (timeout).",
            transient=True,
            timed_out=True,
        )
    logger.exception("%s stream transport error", provider)
    raise BrainError(
        f"An error occurred while talking to the {label} API. Check "
        "your internet and try again.",
        transient=True,
    )


def _stream_openai_compatible(messages: list, temperature: float,
                              timeout: int, base_url: str, provider: str,
                              on_text, should_cancel=None) -> str:
    """OpenAI-compatible streaming (Groq / OpenRouter / OpenAI): SSE
    `data:` lines, text in choices[0].delta.content."""
    key = _provider_key_or_raise(provider)
    payload = {
        "model": settings.model_for(provider),
        "messages": [{"role": m.get("role"), "content": m.get("content", "")}
                     for m in messages],
        "temperature": temperature,
        "stream": True,
    }
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://localhost"
        headers["X-Title"] = "Linda"
    accumulated = ""
    try:
        # trust_env=False for the same reason as _post_json.
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            with client.stream("POST", f"{base_url}/chat/completions",
                               headers=headers, json=payload) as resp:
                if resp.status_code != 200:
                    raise _http_error(provider, resp.status_code,
                                      _read_capped(resp))
                for line in resp.iter_lines():
                    _check_cancel(should_cancel)
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[len("data:"):].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        # OpenRouter sends mid-stream failures as an
                        # SSE error object, not an HTTP status. Keep
                        # text already received; otherwise report the
                        # real error instead of "reply was empty".
                        if accumulated:
                            return accumulated
                        raise _provider_error(provider, chunk)
                    choices = chunk.get("choices") or []
                    if not isinstance(choices, list) or not choices:
                        continue
                    first = choices[0] if isinstance(choices[0], dict) else {}
                    delta_obj = first.get("delta")
                    delta = delta_obj.get("content") if isinstance(
                        delta_obj, dict) else None
                    if isinstance(delta, str) and delta:
                        accumulated += delta
                        _emit(on_text, accumulated)
                        if len(accumulated) >= MAX_REPLY_CHARS:
                            break
    except (BrainError, BrainCancelled):
        raise
    except Exception as e:  # noqa: BLE001 — transport errors, cleanly
        return _stream_transport_error(provider, e, accumulated)
    if accumulated.strip():
        return accumulated
    raise BrainError(
        f"{settings.provider_label(provider)}'s reply was empty. "
        "Try the task again in a little while.",
        transient=True,
    )


def _stream_anthropic(messages: list, temperature: float, timeout: int,
                      on_text, should_cancel=None) -> str:
    """Claude streaming: SSE events; text arrives as content_block_delta
    events with delta.type == "text_delta"."""
    key = _provider_key_or_raise("anthropic")
    system_text, turns = _to_anthropic_messages(messages)
    payload = {
        "model": settings.model_for("anthropic"),
        "max_tokens": ANTHROPIC_MAX_TOKENS,
        "messages": turns,
        "temperature": temperature,
        "stream": True,
    }
    if system_text:
        payload["system"] = system_text
    accumulated = ""
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            with client.stream(
                "POST", ANTHROPIC_API_URL,
                headers={
                    "x-api-key": key,
                    "anthropic-version": ANTHROPIC_VERSION,
                },
                json=payload,
            ) as resp:
                if resp.status_code != 200:
                    raise _http_error("anthropic", resp.status_code,
                                      _read_capped(resp))
                for line in resp.iter_lines():
                    _check_cancel(should_cancel)
                    if not line or not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[len("data:"):].strip())
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    etype = event.get("type")
                    if etype == "content_block_delta":
                        delta = event.get("delta") or {}
                        if not isinstance(delta, dict):
                            delta = {}
                        if delta.get("type") == "text_delta" \
                                and isinstance(delta.get("text"), str) \
                                and delta.get("text"):
                            accumulated += delta["text"]
                            _emit(on_text, accumulated)
                            if len(accumulated) >= MAX_REPLY_CHARS:
                                break
                    elif etype == "error":
                        if accumulated:
                            return accumulated
                        err_obj = event.get("error") or {}
                        err = err_obj.get("message", "") if isinstance(
                            err_obj, dict) else ""
                        raise BrainError(
                            "Claude stream error: "
                            f"{_redact_secrets(err)[:200]}".strip(),
                            transient=True)
    except (BrainError, BrainCancelled):
        raise
    except Exception as e:  # noqa: BLE001 — transport errors, cleanly
        return _stream_transport_error("anthropic", e, accumulated)
    if accumulated.strip():
        return accumulated
    raise BrainError(
        "Claude's reply was empty. Try the task again in a little while.",
        transient=True,
    )


def _stream_gemini(messages: list, temperature: float, timeout: int,
                   on_text, should_cancel=None) -> str:
    """Gemini streaming (:streamGenerateContent with alt=sse): each SSE
    chunk is a generateContent-shaped object whose parts carry the
    next slice of text. Same model-fallback list as _chat_gemini; the
    empty-reply nudge dance stays in the plain path (chat_stream falls
    back to it when a stream yields nothing)."""
    if not settings.gemini_api_key:
        raise BrainError(
            "Gemini API key not set. Open Settings (⚙️) in the app and add a "
            "Gemini key — a free key is available at aistudio.google.com "
            "(needs a Google account, no card)."
        )
    system_text, contents = _to_gemini_contents(messages)
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": temperature},
    }
    if system_text:
        payload["system_instruction"] = {"parts": [{"text": system_text}]}

    candidates = [settings.gemini_model] + [
        m for m in GEMINI_FALLBACK_MODELS if m != settings.gemini_model
    ]
    for model in candidates:
        url = f"{GEMINI_API_URL}/{quote(model, safe='')}:streamGenerateContent"
        accumulated = ""
        try:
            with httpx.Client(timeout=timeout, trust_env=False) as client:
                with client.stream(
                    "POST", url,
                    params={"alt": "sse"},
                    headers={"x-goog-api-key": settings.gemini_api_key},
                    json=payload,
                ) as resp:
                    if resp.status_code == 404:
                        logger.warning(
                            "Gemini model %s returned 404 (stream); "
                            "trying next candidate", model)
                        continue
                    if resp.status_code != 200:
                        raise _http_error("gemini", resp.status_code,
                                          _read_capped(resp))
                    for line in resp.iter_lines():
                        _check_cancel(should_cancel)
                        if not line or not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[len("data:"):].strip())
                        except ValueError:
                            continue
                        text, problem = _gemini_reply_text(data)
                        if problem and problem.startswith("blocked"):
                            raise BrainError(
                                "Gemini's safety filter blocked this "
                                "step. Try the task again with slightly "
                                "different wording."
                            )
                        if text:
                            accumulated += text
                            _emit(on_text, accumulated)
                            if len(accumulated) >= MAX_REPLY_CHARS:
                                break
        except (BrainError, BrainCancelled):
            raise
        except Exception as e:  # noqa: BLE001 — transport errors, cleanly
            return _stream_transport_error("gemini", e, accumulated)
        if accumulated.strip():
            if model != settings.gemini_model:
                logger.info(
                    "Gemini model %s works (stream); saving it as the "
                    "configured model", model)
                try:
                    from .config import save_settings

                    save_settings({"gemini_model": model})
                except Exception:  # noqa: BLE001 — reply matters more
                    logger.exception(
                        "Couldn't persist the working Gemini model")
            return accumulated
        logger.warning("Gemini stream empty (model %s); trying next "
                       "candidate", model)
    raise BrainError(
        "Gemini's streamed reply was empty on every model. "
        "Try the task again in a little while.",
        transient=True,
    )


def describe() -> str:
    """Human-readable description of the active brain, for the UI status line."""
    return f"{settings.provider_label()} ({settings.active_model()})"


def _provider_key_or_raise(provider: str) -> str:
    """The saved key for a provider, or a clean BrainError when unset."""
    key = settings.key_for(provider)
    if key:
        return key
    label = settings.provider_label(provider)
    hint = PROVIDERS[provider]["key_hint"]
    raise BrainError(
        f"The {label} API key is not set. Open Settings (⚙️) in the app, "
        f"pick {label}, and add a key — get one at {hint}."
    )


def _http_error(provider: str, status: int, body: str = "") -> BrainError:
    """Map an HTTP failure to a user-facing BrainError.

    401/403 = the key is wrong (never retry); 404 = the model id is
    gone (never retry); 429/5xx = transient (worth one retry).
    """
    label = settings.provider_label(provider)
    if status in (401, 403):
        return BrainError(
            f"The {label} key looks wrong (auth failed). Enter the "
            f"correct key in Settings (⚙️) — get one at "
            f"{PROVIDERS[provider]['key_hint']}."
        )
    if status == 404:
        return BrainError(
            f"{label} couldn't find the model '{settings.model_for(provider)}'. "
            "In Settings (⚙️), change the model name to one that "
            f"{label} currently offers."
        )
    if status == 402:
        # OpenRouter / paid providers: out of credits. Retrying
        # cannot help until the user tops up, so not transient.
        return BrainError(
            f"{label} says this account is out of credits (402). "
            f"Add credits, or pick a free provider in Settings (⚙️) "
            f"— get a key at {PROVIDERS[provider]['key_hint']}.")
    if status == 408:
        return BrainError(
            f"The {label} API took too long to reply (timeout).",
            transient=True,
            timed_out=True,
        )
    if status == 429:
        return BrainError(
            f"{label} rate limit hit (quota used up). Try again in a "
            "little while.",
            transient=True,
        )
    if status >= 500:
        return BrainError(
            f"{label} server error ({status}). Try again in a little while.",
            transient=True,
        )
    if status == 400:
        return BrainError(
            f"{label} rejected the request (400). The model or the "
            "request shape may not be supported — check the model "
            "name in Settings (⚙️)."
        )
    logger.warning("%s unexpected status %s: %s", label, status,
                   _redact_secrets(body[:300]))
    return BrainError(
        f"{label} error {status}. Try again in a little while.")


def _provider_error(provider: str, data) -> BrainError | None:
    """A provider error carried INSIDE an HTTP 200 body, or None.

    OpenRouter (and some gateways) answer 200 with
    {"error": {"code": 402, "message": "Insufficient credits..."}}
    instead of a non-200 status; the old code saw no choices, called
    it an "empty reply" and retried — the user was never told the
    real reason. Map the embedded code through _http_error when
    there is one; otherwise surface the provider's message with any
    echoed key redacted."""
    if not isinstance(data, dict):
        return None
    err = data.get("error")
    if not err:
        return None
    if isinstance(err, dict):
        code = err.get("code")
        message = str(err.get("message") or "")
        if isinstance(code, str) and code.isdigit():
            code = int(code)
        if isinstance(code, int) and 400 <= code <= 599:
            return _http_error(provider, code, message)
    else:
        message = str(err)
    label = settings.provider_label(provider)
    detail = _redact_secrets(message).strip()[:200]
    return BrainError(
        f"{label} error: {detail}" if detail else
        f"{label} returned an error. Try again in a little while.",
        transient=True,
    )


def _post_json(url: str, headers: dict, payload: dict, timeout: int,
               provider: str) -> dict:
    """One POST with the shared transport error mapping.

    Raises BrainError (transient on connect/timeout/5xx). Never logs
    headers — they carry the API key.
    """
    status = None
    body_text = ""
    try:
        # trust_env=False: ignore proxy env vars — a malformed NO_PROXY
        # entry (e.g. bracketed IPv6) otherwise crashes Client
        # construction before any request (same reason as Gemini).
        # Streamed with a cap: resp.json() on an unbounded body would
        # buffer however much a broken endpoint chose to send.
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            with client.stream("POST", url, headers=headers,
                               json=payload) as resp:
                status = resp.status_code
                cap = (MAX_REPLY_CHARS * 4 if status == 200
                       else MAX_ERROR_BODY_BYTES)
                body_text = _read_capped(resp, cap)
    except httpx.ConnectError:
        raise BrainError(
            f"Couldn't connect to the {settings.provider_label(provider)} "
            "API. Check your internet.",
            transient=True,
        )
    except httpx.TimeoutException:
        raise BrainError(
            f"The {settings.provider_label(provider)} API took too long "
            "to reply (timeout).",
            transient=True,
            timed_out=True,
        )
    except BrainError:
        raise
    except Exception:  # noqa: BLE001 — any transport/config error, cleanly
        logger.exception("%s transport error", provider)
        raise BrainError(
            f"An error occurred while talking to the "
            f"{settings.provider_label(provider)} API. Check your "
            "internet and try again.",
            transient=True,
        )
    if status != 200:
        raise _http_error(provider, status, body_text)
    try:
        data = json.loads(body_text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def test_key(timeout: int = 15):
    """One tiny call to check the saved key of the ACTIVE provider
    (Settings "Test key"). Returns (ok, message): ok is True only
    when the provider accepts the key; the message is always plain
    English for the UI. Never raises."""
    return test_provider(settings.provider, timeout=timeout)


def test_provider(provider: str, timeout: int = 15):
    """Check one provider's SAVED key. Returns (ok, message), never
    raises. provider must be a known id; anything else is a plain
    "unknown provider" result, not a crash.

    Gemini / Groq / OpenRouter / OpenAI are tested with a models-list
    call (validates the key without spending generation quota).
    Claude has no key-check-only endpoint we can rely on, so it gets
    one tiny real call (a one-word reply, a few tokens).
    """
    provider = (provider or "").strip().lower()
    if provider not in PROVIDERS:
        return False, f"Unknown provider: {provider}."
    label = settings.provider_label(provider)
    key = settings.key_for(provider)
    if not key:
        return False, (f"{label} API key not set — pick {label} in "
                       f"Settings, paste a key (get one at "
                       f"{PROVIDERS[provider]['key_hint']}) and Save first.")
    try:
        if provider == "gemini":
            return _test_gemini_key(timeout)
        if provider == "anthropic":
            return _test_anthropic_key(timeout)
        return _test_openai_compatible_key(provider, timeout)
    except Exception:  # noqa: BLE001 — any transport error, cleanly
        return False, f"Couldn't connect to {label} — check your internet."



def _model_list_verdict(label: str, model: str, model_ids):
    """(ok, message) for a models-list key test. The old test only
    checked the key and then CLAIMED the selected model works —
    a retired/typo'd model id passed "Test key" and failed every
    real task. Now: selected model in the list -> verified; list
    readable and model absent -> honest failure; list empty/
    unreadable/incomplete -> key ok, model explicitly unverified.
    `model_ids` is None when the list couldn't be fully read."""
    if not model_ids:
        return True, (f"Key works — but I couldn't verify the "
                      f"selected model ({model}) is available. If "
                      f"tasks fail with a model error, pick another "
                      f"model in Settings.")
    wanted = model.removeprefix("models/")
    if any(str(mid).removeprefix("models/") == wanted
           for mid in model_ids):
        return True, f"Key works — model {model} is available."
    return False, (f"Key works, but the selected model ({model}) "
                   f"is not in {label}'s model list for this key — "
                   f"pick an available model in Settings.")


def _test_gemini_key(timeout: int):
    """Models-list call — validates the Gemini key, no generation
    quota, and checks the SELECTED model is actually in the list
    (paginated, capped: pageSize=1 used to "verify" a model it
    never looked for)."""
    model_ids = []
    page_token = None
    complete = False
    try:
        # trust_env=False for the same reason as the chat call: a
        # malformed proxy env var must not crash the request.
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            for _page in range(5):
                params = {"pageSize": 100}
                if page_token:
                    params["pageToken"] = page_token
                resp = client.get(
                    GEMINI_API_URL,
                    params=params,
                    headers={"x-goog-api-key": settings.gemini_api_key},
                )
                if resp.status_code != 200:
                    break
                try:
                    data = resp.json()
                except ValueError:
                    data = {}
                models = data.get("models") if isinstance(data, dict) \
                    else None
                if isinstance(models, list):
                    model_ids += [m.get("name") for m in models
                                  if isinstance(m, dict) and m.get("name")]
                page_token = (data.get("nextPageToken")
                              if isinstance(data, dict) else None)
                if not page_token:
                    complete = True
                    break
    except Exception:  # noqa: BLE001 — any transport error, cleanly
        return False, "Couldn't connect to Google — check your internet."
    if resp.status_code == 200:
        # Incomplete pagination + not found = unverified, not absent.
        if not complete and settings.gemini_model.removeprefix(
                "models/") not in [str(m).removeprefix("models/")
                                    for m in model_ids]:
            model_ids = []
        return _model_list_verdict("Google", settings.gemini_model,
                                   model_ids)
    if resp.status_code in (400, 401, 403):
        return False, ("Key rejected by Google (auth failed) — paste the "
                       "full key again, or make a new free key at "
                       "aistudio.google.com.")
    if resp.status_code == 402:
        return False, ("The key is accepted, but this account is out "
                       "of credits — add credits or use a free key.")
    if resp.status_code == 429:
        return False, ("The key is accepted, but the free-tier quota is "
                       "used up right now — try again in a little while.")
    return False, f"Google replied: HTTP {resp.status_code} — try again in a little while."


def _test_openai_compatible_key(provider: str, timeout: int):
    """Models-list call for Groq / OpenRouter / OpenAI (Bearer key)."""
    base = {
        "groq": GROQ_API_BASE_URL,
        "openrouter": OPENROUTER_API_BASE_URL,
        "openai": OPENAI_API_BASE_URL,
    }[provider]
    label = settings.provider_label(provider)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.get(
                f"{base}/models",
                headers={"Authorization": f"Bearer {settings.key_for(provider)}"},
            )
    except Exception:  # noqa: BLE001 — any transport error, cleanly
        return False, f"Couldn't connect to {label} — check your internet."
    if resp.status_code == 200:
        try:
            data = resp.json()
        except ValueError:
            data = {}
        entries = data.get("data") if isinstance(data, dict) else None
        model_ids = [e.get("id") for e in entries
                     if isinstance(e, dict) and e.get("id")] \
            if isinstance(entries, list) else []
        return _model_list_verdict(label, settings.model_for(provider),
                                   model_ids)
    if resp.status_code in (400, 401, 403):
        return False, (f"Key rejected by {label} (auth failed) — paste "
                       f"the full key again, or make a new key at "
                       f"{PROVIDERS[provider]['key_hint']}.")
    if resp.status_code == 402:
        return False, (f"The key is accepted, but {label} says this "
                       "account is out of credits — add credits or "
                       "pick a free provider.")
    if resp.status_code == 429:
        return False, (f"The key is accepted, but {label}'s quota is "
                       "used up right now — try again in a little while.")
    return False, (f"{label} replied: HTTP {resp.status_code} — try "
                   "again in a little while.")


def _test_anthropic_key(timeout: int):
    """One tiny Claude call (one-word reply) — the only reliable
    key check for Anthropic. Costs a few tokens."""
    try:
        data = _post_json(
            ANTHROPIC_API_URL,
            headers={
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": ANTHROPIC_VERSION,
            },
            payload={
                "model": settings.model_for("anthropic"),
                "max_tokens": 8,
                "messages": [{"role": "user",
                              "content": "Reply with the single word OK."}],
            },
            timeout=timeout,
            provider="anthropic",
        )
    except BrainError as e:
        # _http_error already wrote a plain-English message; a wrong
        # key is a test result, not a crash — report it as one.
        return False, str(e)
    text = _anthropic_reply_text(data)
    if text is not None:
        return True, f"Key works — model: {settings.model_for('anthropic')}."
    return False, "Claude replied but with no text — try again in a little while."


# ---------------------------------------------------------------------------
# OpenAI-compatible chat completions (Groq / OpenRouter / OpenAI)
# ---------------------------------------------------------------------------
def _chat_openai_compatible(messages: list, temperature: float,
                            timeout: int, base_url: str, provider: str) -> str:
    key = _provider_key_or_raise(provider)
    payload = {
        "model": settings.model_for(provider),
        "messages": [{"role": m.get("role"), "content": m.get("content", "")}
                     for m in messages],
        "temperature": temperature,
    }
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "openrouter":
        # OpenRouter asks for these attribution headers; they also keep
        # free-model requests out of the most restrictive rate tier.
        headers["HTTP-Referer"] = "https://localhost"
        headers["X-Title"] = "Linda"
    data = _post_json(f"{base_url}/chat/completions", headers, payload,
                      timeout, provider)
    error = _provider_error(provider, data)
    if error is not None:
        raise error
    choices = data.get("choices") or []
    content = None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict):
            content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    # A 200 with no text is a glitch, not an answer — transient, so the
    # outer chat() retries once (same as Gemini's empty-reply retry).
    raise BrainError(
        f"{settings.provider_label(provider)}'s reply was empty. "
        "Try the task again in a little while.",
        transient=True,
    )


# ---------------------------------------------------------------------------
# Anthropic Claude (native Messages API)
# ---------------------------------------------------------------------------
def _to_anthropic_messages(messages: list):
    """Split the system prompt out, merge consecutive same-role turns
    (Claude requires alternating user/assistant roles)."""
    system_text = None
    turns = []
    for msg in messages:
        role = msg.get("role")
        text = msg.get("content", "")
        if not isinstance(text, str):
            text = str(text or "")
        if role == "system":
            system_text = text
            continue
        anthropic_role = "assistant" if role == "assistant" else "user"
        if turns and turns[-1]["role"] == anthropic_role:
            turns[-1]["content"] += "\n\n" + text
        else:
            turns.append({"role": anthropic_role, "content": text})
    return system_text, turns


def _anthropic_reply_text(data: dict):
    """Join the text blocks of a Messages API response (non-text
    blocks, e.g. tool_use, are ignored — the agent uses plain JSON
    replies, not native tool calls). None when there is no text."""
    blocks = data.get("content") or []
    if not isinstance(blocks, list):
        return None
    text = "".join(
        b.get("text", "") for b in blocks
        if isinstance(b, dict) and b.get("type") == "text"
        and isinstance(b.get("text"), str)
    )
    return text if text.strip() else None


def _chat_anthropic(messages: list, temperature: float, timeout: int) -> str:
    key = _provider_key_or_raise("anthropic")
    system_text, turns = _to_anthropic_messages(messages)
    payload = {
        "model": settings.model_for("anthropic"),
        "max_tokens": ANTHROPIC_MAX_TOKENS,
        "messages": turns,
        "temperature": temperature,
    }
    if system_text:
        payload["system"] = system_text
    data = _post_json(
        ANTHROPIC_API_URL,
        headers={
            "x-api-key": key,
            "anthropic-version": ANTHROPIC_VERSION,
        },
        payload=payload,
        timeout=timeout,
        provider="anthropic",
    )
    error = _provider_error("anthropic", data)
    if error is not None:
        raise error
    text = _anthropic_reply_text(data)
    if text is not None:
        return text
    raise BrainError(
        "Claude's reply was empty. Try the task again in a little while.",
        transient=True,
    )


# ---------------------------------------------------------------------------
# Google Gemini (free tier, REST)
# ---------------------------------------------------------------------------
def _to_gemini_contents(messages: list):
    """Convert OpenAI-style messages to Gemini's contents + system instruction."""
    system_text = None
    contents = []
    for msg in messages:
        role = msg.get("role")
        text = msg.get("content", "")
        if not isinstance(text, str):
            text = str(text or "")
        if role == "system":
            system_text = text
            continue
        # Gemini uses "model" where others use "assistant".
        gemini_role = "model" if role == "assistant" else "user"
        # Gemini requires alternating roles; merge consecutive same-role turns.
        if contents and contents[-1]["role"] == gemini_role:
            contents[-1]["parts"][0]["text"] += "\n\n" + text
        else:
            contents.append({"role": gemini_role, "parts": [{"text": text}]})
    return system_text, contents


def _gemini_reply_text(data: dict):
    """Pull the reply text out of a Gemini generateContent response.

    Returns (text, problem): text is the joined reply (or None), problem is
    None on success or a short reason — "blocked: <reason>" when the safety
    filter refused the prompt (retrying the same prompt won't help), or
    "empty" when the model returned no text (usually transient — worth one
    retry). Gemini sometimes returns 200 with no candidates at all, a
    candidate with finishReason SAFETY and no parts, or parts with no text;
    the old code crashed on all of those and killed the whole task.
    """
    if not isinstance(data, dict):
        return None, "empty"
    feedback = data.get("promptFeedback") or {}
    if not isinstance(feedback, dict):
        feedback = {}
    block = feedback.get("blockReason")
    if block:
        return None, f"blocked: {block}"
    candidates = data.get("candidates") or []
    if not candidates:
        return None, "empty"
    cand = candidates[0] if isinstance(candidates[0], dict) else {}
    content = cand.get("content") or {}
    parts = content.get("parts") or [] if isinstance(content, dict) else []
    if not isinstance(parts, list):
        parts = []
    # Gemini 3 thinking models can put a "thought" part first — the reply
    # text lives in the non-thought parts. (The old code read parts[0] only
    # and called every such reply "empty".)
    text = "".join(
        p.get("text", "") for p in parts
        if isinstance(p, dict) and not p.get("thought")
        and isinstance(p.get("text"), str)
    )
    if text.strip():
        return text, None
    if cand.get("finishReason") == "SAFETY":
        return None, "blocked: SAFETY"
    finish = cand.get("finishReason")
    return None, f"empty (finishReason: {finish})" if finish else "empty"


def _chat_gemini(messages: list, temperature: float, timeout: int) -> str:
    if not settings.gemini_api_key:
        raise BrainError(
            "Gemini API key not set. Open Settings (⚙️) in the app and add a "
            "Gemini key — a free key is available at aistudio.google.com "
            "(needs a Google account, no card)."
        )

    system_text, contents = _to_gemini_contents(messages)
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": temperature},
    }
    if system_text:
        payload["system_instruction"] = {"parts": [{"text": system_text}]}

    # Nudge variant for empty-reply retries: the same conversation plus one
    # short instruction. Re-sending an identical prompt that just came back
    # empty usually fails identically; a slightly different prompt (and,
    # after that, a different model) often breaks through.
    _, nudge_contents = _to_gemini_contents(
        messages + [{"role": "user", "content":
                     "Reply with ONLY the JSON object for the next step — "
                     "no other text."}]
    )
    nudge_payload = dict(payload, contents=nudge_contents)

    # Try the configured model first; if Google says it doesn't exist
    # (404 — free-tier model ids get retired), fall back to the other
    # known free-tier ids and remember whichever one works.
    candidates = [settings.gemini_model] + [
        m for m in GEMINI_FALLBACK_MODELS if m != settings.gemini_model
    ]
    last_problem = None
    for model in candidates:
        url = f"{GEMINI_API_URL}/{quote(model, safe='')}:generateContent"
        empty_attempts = 0
        while True:
            try:
                # trust_env=False: ignore proxy env vars — a malformed
                # NO_PROXY entry (e.g. bracketed IPv6) otherwise crashes
                # Client construction before any request.
                with httpx.Client(timeout=timeout, trust_env=False) as client:
                    resp = client.post(
                        url,
                        headers={"x-goog-api-key": settings.gemini_api_key},
                        # First try: the plain prompt. Retry after an empty
                        # reply: the nudged prompt (see nudge_payload above).
                        json=nudge_payload if empty_attempts else payload,
                    )
            except httpx.ConnectError:
                raise BrainError(
                    "Couldn't connect to the Gemini API. Check your internet.",
                    transient=True,
                )
            except httpx.TimeoutException:
                raise BrainError(
                    "The Gemini API took too long to reply (timeout).",
                    transient=True,
                    timed_out=True,
                )
            except BrainError:
                raise
            except Exception as e:  # noqa: BLE001 — any transport/config error, cleanly
                logger.exception("Gemini transport error")
                raise BrainError(
                    "An error occurred while talking to the Gemini API. Check your "
                    "internet and try again.",
                    transient=True,
                )

            if resp.status_code == 404:
                # Model id not found for this key/API version — try the next one.
                logger.warning(
                    "Gemini model %s returned 404; trying next candidate", model
                )
                break
            if resp.status_code == 400:
                raise BrainError(
                    f"Gemini rejected the request (400). The model id "
                    f"'{model}' may no longer be on the free tier — in "
                    "Settings (⚙️), change the Gemini model and try gemini-3.8-flash "
                    "or gemini-3.5-flash-lite."
                )
            if resp.status_code in (401, 403):
                raise BrainError(
                    "The Gemini key looks wrong (auth failed). Enter the correct key "
                    "in Settings (⚙️) — a free key is available at aistudio.google.com."
                )
            if resp.status_code == 429:
                raise BrainError(
                    "Gemini free-tier quota is used up (rate limit). Try again in a "
                    "little while.",
                    transient=True,
                )
            if resp.status_code >= 500:
                raise BrainError(
                    f"Gemini server error ({resp.status_code}). Try again in a little while.",
                    transient=True,
                )
            if resp.status_code != 200:
                logger.warning("Gemini unexpected status %s: %s", resp.status_code, _redact_secrets(resp.text[:300]))
                raise BrainError(
                    f"Gemini error {resp.status_code}. Try again in a little while."
                )

            if len(resp.content) > MAX_REPLY_CHARS * 4:
                raise BrainError(
                    "Gemini's reply was unreasonably large. "
                    "Try the task again in a little while.",
                    transient=True)
            try:
                data = resp.json()
            except ValueError:
                data = {}
            error = _provider_error("gemini", data)
            if error is not None:
                raise error
            text, problem = _gemini_reply_text(data)
            if text:
                # Success. If a fallback model answered, remember it so the
                # next call goes straight to a model that works.
                if model != settings.gemini_model:
                    logger.info(
                        "Gemini model %s works; saving it as the configured model", model
                    )
                    try:
                        from .config import save_settings

                        save_settings({"gemini_model": model})
                    except Exception:  # noqa: BLE001 — reply matters more than the save
                        logger.exception("Couldn't persist the working Gemini model")
                return text
            if problem and problem.startswith("blocked"):
                # The safety filter refused this exact prompt — an identical
                # retry would be refused too, so don't burn one.
                raise BrainError(
                    "Gemini's safety filter blocked this step. Try the task "
                    "again with slightly different wording."
                )
            # Empty reply with no block reason. First retry: same model,
            # nudged prompt. Still empty: fall through to the next model —
            # an empty reply can be a quirk of one model on one prompt
            # (this used to kill the whole task mid-way, e.g. right after
            # the browser opened a login page).
            logger.warning(
                "Gemini empty reply (model %s, %s): %s",
                model, problem, _redact_secrets(resp.text[:500]),
            )
            empty_attempts += 1
            if empty_attempts > 1:
                last_problem = problem
                break
            logger.warning(
                "Retrying model %s with a nudged prompt", model
            )

    if last_problem:
        raise BrainError(
            f"Gemini's reply was empty on every model ({last_problem}). "
            "Try the task again in a little while.",
            transient=True,
        )
    # Every candidate model 404'd.
    raise BrainError(
        f"Gemini couldn't find any of these models for your key: "
        f"{', '.join(candidates)}. They may have been retired from the free "
        "tier. Open Settings (⚙️) and set a current Gemini model name."
    )
