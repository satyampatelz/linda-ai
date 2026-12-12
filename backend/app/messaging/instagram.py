"""Instagram Messaging API client — official Meta API only.

Send: POST https://graph.facebook.com/v26.0/{page-id}/messages
Docs: developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login
      (Page-connected flow: Instagram Business/Creator account linked to
      a Facebook Page; the Page access token sends the DMs.)

No unofficial libraries, no login automation — this is the official
route, so there is no ban risk from the integration itself.
"""
import logging

import httpx

from .whatsapp import (GRAPH_BASE, GRAPH_VERSION, MessagingError,
                       _check_target_id, _error_detail)

logger = logging.getLogger("linda.messaging.instagram")

MAX_TEXT_LEN = 2000  # Instagram text-message limit


def parse_webhook(payload: dict):
    """Pull inbound TEXT messages out of an Instagram webhook payload.

    Returns a list of dicts: {message_id, contact_id, text, timestamp}.
    Skips echoes of our own sent messages (is_echo), delivery/read
    receipts, reactions, postbacks, and non-text messages — silently,
    like Meta expects (the webhook must still answer 200).

    Groups: the Instagram Messaging API does not support group messaging
    at all — a professional account only converses 1:1 — so every
    message here is a 1:1 DM.
    """
    messages = []
    if not isinstance(payload, dict):
        return messages
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return messages
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        events = entry.get("messaging")
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, dict):
                continue
            msg = event.get("message")
            if not isinstance(msg, dict):
                continue  # delivery / read / reaction / postback event
            if msg.get("is_echo"):
                continue  # our own sent message coming back — never reply
            text = msg.get("text", "")
            if not isinstance(text, str) or not text.strip():
                continue  # attachment-only message (share, sticker, ...)
            sender_obj = event.get("sender")
            sender = sender_obj.get("id", "") if isinstance(
                sender_obj, dict) else ""
            mid = msg.get("mid", "")
            if isinstance(sender, bool) or isinstance(mid, bool):
                continue
            if not isinstance(sender, (str, int)) or not isinstance(
                    mid, (str, int)):
                continue
            try:
                # Instagram timestamps are epoch MILLIseconds.
                ts = float(event.get("timestamp", 0) or 0) / 1000.0
            except (TypeError, ValueError):
                ts = 0.0
            if sender and mid:
                messages.append({
                    "message_id": str(mid)[:256],
                    "contact_id": str(sender)[:256],
                    "text": text[:10000],
                    "timestamp": ts,
                })
    return messages


def send_text(recipient_id: str, text: str, token: str, page_id: str,
              timeout: int = 30) -> str:
    """Send one DM. Returns Meta's message id."""
    body = (text or "").strip()
    if len(body) > MAX_TEXT_LEN:
        body = body[: MAX_TEXT_LEN - 3].rstrip() + "..."
    page_id = _check_target_id(page_id, "page ID")
    url = f"{GRAPH_BASE}/{GRAPH_VERSION}/{page_id}/messages"
    try:
        # trust_env=False: ignore proxy env vars — a malformed NO_PROXY
        # entry (e.g. bracketed IPv6) otherwise crashes Client
        # construction before any request (same reason as brain.py).
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "recipient": {"id": recipient_id},
                    "messaging_type": "RESPONSE",
                    "message": {"text": body},
                },
            )
    except httpx.TimeoutException as e:
        raise MessagingError(f"Instagram send timeout: {e}") from e
    except httpx.HTTPError as e:
        raise MessagingError(f"Instagram send failed (network): {e}") from e
    if resp.status_code >= 400:
        raise MessagingError(
            f"Instagram send rejected (HTTP {resp.status_code})"
            f"{_error_detail(resp)}")
    try:
        return resp.json()["message_id"]
    except (KeyError, TypeError, ValueError):
        logger.warning("Instagram send: unparseable success response: %s",
                       resp.text[:300])
        return ""
