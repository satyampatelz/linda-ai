"""Meta webhook endpoints — WhatsApp Cloud API + Instagram Messaging API.

GET  /webhook/whatsapp   Meta's verification handshake
POST /webhook/whatsapp   inbound messages + statuses
GET  /webhook/instagram  same, for Instagram
POST /webhook/instagram  same, for Instagram

These endpoints are PUBLIC by design (Meta's servers call them — they
can't carry the Linda API token, so they are deliberately not in the
token middleware's protected prefixes). Their auth is Meta's own:
  * GET: the verify token (a secret string you invent in the Meta
    dashboard and put in .env) must match.
  * POST: HMAC-SHA256 of the raw body with the app secret, sent as
    X-Hub-Signature-256. With no app secret configured, deliveries are
    refused (403) while auto-reply is ON and acked without dispatch
    while it is OFF — an unsigned delivery can never trigger a reply.

Every POST answers 200 immediately and does the reply work on a
background thread: Meta retries deliveries that take too long, and the
dedupe table makes a retry harmless anyway.
"""
import json
import logging
import secrets
import threading
import time
from collections import deque

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from ..config import settings
from . import autoreply, instagram, signature, whatsapp

logger = logging.getLogger("linda.messaging.webhooks")

router = APIRouter()


def _verify_token(platform: str) -> str:
    return (settings.whatsapp_verify_token if platform == "whatsapp"
            else settings.instagram_verify_token)


def _app_secret(platform: str) -> str:
    return (settings.whatsapp_app_secret if platform == "whatsapp"
            else settings.instagram_app_secret)


def _dispatch_and_handle(platform: str, message: dict,
                         _slot_held: bool = False):
    """One inbound message, handled on its worker thread. The semaphore
    caps concurrent auto-reply workers: each worker calls the brain
    (slow), and a Meta burst/redelivery storm used to spawn one thread
    per message with no bound at all. When saturated, this delivery is
    dropped — the message was NOT marked seen yet (dedupe happens
    inside handle_incoming), so Meta's redelivery brings it back
    instead of the server drowning in threads. Returns True when the
    message was handled, False when it was dropped for saturation.

    `_slot_held` is set by _dispatch, which claims the semaphore slot
    BEFORE spawning the thread (see below) — the worker then only
    releases it. Direct callers (tests) leave it False and the slot
    is claimed here, as before."""
    if not _slot_held and not _REPLY_SEMAPHORE.acquire(blocking=False):
        logger.warning(
            "%s webhook: reply workers saturated, dropping message %s "
            "(Meta will redeliver it)", platform, message["message_id"])
        return False
    try:
        autoreply.handle_incoming(
            platform, message["message_id"], message["contact_id"],
            message["text"], message["timestamp"])
    except Exception:  # noqa: BLE001 — a worker must never die loudly
        logger.exception("%s webhook: auto-reply worker failed", platform)
    finally:
        _REPLY_SEMAPHORE.release()
    return True


def _dispatch(platform: str, message: dict):
    """Hand one inbound message to the auto-reply engine on a thread.

    A module-level function (not inlined) so tests can replace it with
    a synchronous version and observe the full webhook -> reply path.

    The semaphore slot is claimed HERE, in the request thread, before
    the worker thread is spawned: claiming it inside the worker meant
    a burst payload spawned one thread per message (each mostly
    blocked on the semaphore) with no bound at all — and anyone can
    POST to this endpoint when no app secret is configured. Returns
    True when a worker was started (a monkeypatched test double
    returning None counts as started); False when saturated, in which
    case the message was never marked seen and Meta redelivers it.
    """
    if not _REPLY_SEMAPHORE.acquire(blocking=False):
        return False
    try:
        threading.Thread(
            target=_dispatch_and_handle,
            args=(platform, message),
            kwargs={"_slot_held": True},
            daemon=True,
        ).start()
    except Exception:  # noqa: BLE001 — thread limit hit, etc.
        # The slot was claimed but no worker will ever release it —
        # hand it back, or every later message is dropped forever.
        _REPLY_SEMAPHORE.release()
        logger.exception("%s webhook: could not start reply worker",
                         platform)
        return False
    return True


# Cap on concurrent auto-reply workers (see _dispatch_and_handle).
_MAX_CONCURRENT_REPLIES = 8
_REPLY_SEMAPHORE = threading.Semaphore(_MAX_CONCURRENT_REPLIES)

# Global flood guard, per platform: at most this many webhook POSTs per
# minute, across ALL senders. The per-contact loop guard (30 replies/hour)
# stops one contact flooding; this stops a flood of forged senders from
# burning brain quota when no app secret is configured (unsigned webhooks
# are accepted then, by design, with a warning). Real Meta traffic for a
# personal account is a handful of messages a minute — 120 is generous,
# and Meta retries a 429 later, so a real burst is delayed, never lost.
_WEBHOOK_RATE_LIMIT_PER_MINUTE = 120
_WEBHOOK_RATE_WINDOW_S = 60.0
_rate_lock = threading.Lock()
_rate_hits = {"whatsapp": deque(), "instagram": deque()}


def _webhook_rate_limited(platform: str) -> bool:
    """True when this platform already saw too many webhook POSTs in
    the last minute. Counts the delivery, so a caller must check the
    return before doing any work for it."""
    now = time.monotonic()
    with _rate_lock:
        hits = _rate_hits[platform]
        while hits and hits[0] <= now - _WEBHOOK_RATE_WINDOW_S:
            hits.popleft()
        if len(hits) >= _WEBHOOK_RATE_LIMIT_PER_MINUTE:
            return True
        hits.append(now)
        return False


async def _verify(request: Request, platform: str):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")
    expected = _verify_token(platform)
    if (mode == "subscribe" and expected and token
            and secrets.compare_digest(
                token.encode("utf-8", "replace"),
                expected.encode("utf-8")) and challenge):
        logger.info("%s webhook verified", platform)
        return PlainTextResponse(challenge)
    logger.warning("%s webhook verification failed (mode=%s)", platform, mode)
    return JSONResponse(status_code=403,
                        content={"detail": "Webhook verification failed."})


MAX_WEBHOOK_BYTES = 1024 * 1024


async def _receive(request: Request, platform: str):
    raw = await request.body()
    if len(raw) > MAX_WEBHOOK_BYTES:
        return JSONResponse(status_code=413,
                            content={"detail": "Webhook body too large."})
    secret = _app_secret(platform)
    if secret:
        sig = request.headers.get("X-Hub-Signature-256")
        if not signature.verify_signature(raw, sig, secret):
            logger.warning("%s webhook: bad signature", platform)
            return JSONResponse(status_code=403,
                                content={"detail": "Bad webhook signature."})
    unsigned = not secret
    # Flood guard AFTER the signature check: a forged flood against a
    # configured secret is rejected 403 above and never touches the
    # budget, so it can't crowd out real Meta deliveries.
    if _webhook_rate_limited(platform):
        logger.warning("%s webhook: rate limit hit, dropping delivery "
                       "(Meta will retry it)", platform)
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many webhook deliveries — "
                               "try again shortly."})
    if unsigned:
        # Fail closed when auto-reply is live: without an app secret
        # anyone who finds this public URL could forge an inbound
        # message and make Linda reply from the owner's account.
        # While the platform is OFF there is nothing to forge, so ack
        # quietly (Meta setup/test deliveries still work). Checked
        # after the flood guard so unsigned floods still hit the cap.
        if autoreply.is_active(platform):
            logger.warning(
                "%s webhook: auto-reply is ON but no app secret is "
                "configured — refusing unsigned delivery.", platform)
            return JSONResponse(
                status_code=403,
                content={"detail": "App secret required for auto-reply."})
        logger.warning(
            "%s webhook: no app secret configured and auto-reply is "
            "off — acking without dispatch.", platform)
        return {"ok": True}
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError, RecursionError):
        return JSONResponse(status_code=400,
                            content={"detail": "Webhook body is not JSON."})
    if not isinstance(payload, dict):
        return {"ok": True}  # malformed shape — ack, never 500 to Meta
    parser = (whatsapp.parse_webhook if platform == "whatsapp"
              else instagram.parse_webhook)
    try:
        messages = parser(payload)
    except Exception:  # noqa: BLE001 — a parser surprise must not 500
        logger.exception("%s webhook parse failed", platform)
        return {"ok": True}
    # Every message gets a dispatch attempt — there used to be a
    # [:20] slice here, so a burst payload silently lost every message
    # past the 20th (acked 200, so Meta never redelivered them). Now
    # the only drop is semaphore saturation, which is redeliverable
    # (the message was never marked seen) and logged once per payload
    # instead of once per message.
    dropped = 0
    for message in messages:
        if _dispatch(platform, message) is False:
            dropped += 1
    if dropped:
        logger.warning(
            "%s webhook: %d message(s) dropped, reply workers saturated "
            "(asking Meta to redeliver)", platform, dropped)
        # NOT a 200: acking would tell Meta the delivery succeeded and
        # it would never redeliver, silently losing those messages.
        # A 503 makes Meta retry the whole payload; the messages that
        # did dispatch are deduped by id on the retry.
        return JSONResponse(
            status_code=503,
            content={"detail": "Reply workers busy — redeliver shortly."})
    return {"ok": True}


@router.get("/webhook/whatsapp")
async def whatsapp_verify(request: Request):
    return await _verify(request, "whatsapp")


@router.post("/webhook/whatsapp")
async def whatsapp_receive(request: Request):
    return await _receive(request, "whatsapp")


@router.get("/webhook/instagram")
async def instagram_verify(request: Request):
    return await _verify(request, "instagram")


@router.post("/webhook/instagram")
async def instagram_receive(request: Request):
    return await _receive(request, "instagram")
