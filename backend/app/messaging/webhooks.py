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

# Flood guards, per platform, across ALL senders. Two tiers:
#  * Dispatchable inbound TEXT messages: at most 120/minute. This is
#    the brain-quota guard (the per-contact loop guard, 30
#    replies/hour, stops one contact; this stops a flood of forged
#    senders). It counts parsed messages that would actually be
#    dispatched — NOT deliveries: Meta sends a status receipt
#    (sent/delivered/read) for every reply, and counting those
#    against the same budget let routine receipts crowd real
#    messages into 429s.
#  * Raw POSTs: a much higher cap so a flood of status/forged/
#    unsigned deliveries still can't burn unbounded CPU on
#    signature checks and JSON parsing. Bad-signature deliveries
#    are rejected before counting, so a forged flood against a
#    configured secret can't crowd out real Meta traffic either.
# Real Meta traffic for a personal account is a handful of messages
# a minute — both caps are generous, and Meta retries a 429 later,
# so a real burst is delayed, never lost.
_WEBHOOK_RATE_LIMIT_PER_MINUTE = 120
_WEBHOOK_RAW_LIMIT_PER_MINUTE = 600
_WEBHOOK_RATE_WINDOW_S = 60.0
_rate_lock = threading.Lock()
_rate_hits = {"whatsapp": deque(), "instagram": deque()}
_raw_hits = {"whatsapp": deque(), "instagram": deque()}


def _rate_limited(hits_by_platform: dict, platform: str,
                  limit: int) -> bool:
    """True when this platform already hit `limit` in the last
    minute. Counts the hit, so a caller must check the return
    before doing any work for it."""
    now = time.monotonic()
    with _rate_lock:
        hits = hits_by_platform[platform]
        while hits and hits[0] <= now - _WEBHOOK_RATE_WINDOW_S:
            hits.popleft()
        if len(hits) >= limit:
            return True
        hits.append(now)
        return False


def _webhook_rate_limited(platform: str) -> bool:
    """One dispatchable inbound text message against the 120/min
    brain-quota budget."""
    return _rate_limited(_rate_hits, platform,
                         _WEBHOOK_RATE_LIMIT_PER_MINUTE)


def _webhook_raw_limited(platform: str) -> bool:
    """One raw webhook POST against the generous flood cap."""
    return _rate_limited(_raw_hits, platform,
                         _WEBHOOK_RAW_LIMIT_PER_MINUTE)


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
    # Raw flood cap AFTER the signature check: a forged flood
    # against a configured secret is rejected 403 above and never
    # touches the budget, so it can't crowd out real Meta
    # deliveries. Unsigned floods still hit this cap.
    if _webhook_raw_limited(platform):
        logger.warning("%s webhook: raw flood cap hit, dropping "
                       "delivery (Meta will retry it)", platform)
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many webhook deliveries — "
                               "try again shortly."})
    if unsigned:
        # Fail closed when auto-reply is live: without an app secret
        # anyone who finds this public URL could forge an inbound
        # message and make Linda reply from the owner's account.
        # While the platform is OFF there is nothing to forge, so ack
        # quietly (Meta setup/test deliveries still work).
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
    rate_dropped = 0
    for message in messages:
        # Count only dispatchable inbound text (the parser already
        # dropped statuses/echoes/non-text): each message that
        # would be dispatched takes one slot of the 120/min budget.
        # Past the budget the message is NOT dispatched and NOT
        # marked seen, so Meta's redelivery after the 429 below
        # brings it back once the window clears.
        if _webhook_rate_limited(platform):
            rate_dropped += 1
            continue
        if _dispatch(platform, message) is False:
            dropped += 1
    if rate_dropped:
        logger.warning(
            "%s webhook: %d message(s) over the per-minute limit "
            "(asking Meta to redeliver)", platform, rate_dropped)
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many messages — redeliver shortly."})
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
