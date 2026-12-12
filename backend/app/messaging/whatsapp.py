"""WhatsApp Cloud API client — official Meta API only.

Send: POST https://graph.facebook.com/v26.0/{phone-number-id}/messages
Docs: developers.facebook.com/docs/whatsapp/cloud-api

No unofficial libraries, no WhatsApp Web automation — this is the
official route, so there is no ban risk from the integration itself.
"""
import logging

import httpx

logger = logging.getLogger("linda.messaging.whatsapp")

GRAPH_BASE = "https://graph.facebook.com"
GRAPH_VERSION = "v26.0"  # pinned; Meta keeps old versions working for years

MAX_TEXT_LEN = 4096  # WhatsApp text-message limit


class MessagingError(Exception):
    """Raised when Meta rejects a send (or the network fails)."""


def _check_target_id(target_id: str, what: str) -> str:
    """A phone-number/page id goes straight into the request URL path,
    so it must be a plain id — a value with "/" or ".." in it (from a
    mistyped .env line, or a poisoned setting) would rewrite the URL
    Meta gets called on. Meta ids are numeric; letters/_/- are allowed
    for safety, nothing else."""
    target_id = str(target_id or "").strip()
    if not target_id or any(
            ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            "0123456789_-" for ch in target_id):
        raise MessagingError(
            f"The {what} doesn't look like an id — check it in .env.")
    return target_id


def _error_detail(resp) -> str:
    """The human-readable bit of a Meta error response, or "". Meta's
    error body is a dict {"error": {"message", "code"}} — but a proxy
    or outage can return a bare list/string instead, and .get() on
    that used to raise AttributeError out of the send (masking the
    real HTTP error)."""
    try:
        data = resp.json()
    except ValueError:
        return f" — {resp.text[:200]}"
    if isinstance(data, dict):
        err = data.get("error", {})
        if isinstance(err, dict):
            return (f" — {err.get('message', '')} "
                    f"(code {err.get('code', '?')})")
    return f" — {resp.text[:200]}"


def parse_webhook(payload: dict):
    """Pull inbound TEXT messages out of a WhatsApp webhook payload.

    Returns a list of dicts: {message_id, contact_id, text, timestamp}.
    Skips delivery receipts (statuses), non-text messages (image/audio/
    sticker/...), and anything malformed — silently, like Meta expects
    (the webhook must still answer 200).

    Groups: the WhatsApp Cloud API does not deliver group messages to
    business webhooks at all, so every message here is a 1:1 chat.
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
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            if value.get("messaging_product") != "whatsapp":
                continue
            msgs = value.get("messages")
            if not isinstance(msgs, list):
                continue
            for msg in msgs:
                if not isinstance(msg, dict) or msg.get("type") != "text":
                    continue
                text_obj = msg.get("text")
                body = text_obj.get("body", "") if isinstance(
                    text_obj, dict) else ""
                if not isinstance(body, str) or not body.strip():
                    continue
                try:
                    ts = float(msg.get("timestamp", 0) or 0)
                except (TypeError, ValueError):
                    ts = 0.0
                mid, sender = msg.get("id", ""), msg.get("from", "")
                # bool is an int subclass — a JSON true is not an id.
                if isinstance(mid, bool) or isinstance(sender, bool):
                    continue
                if not isinstance(mid, (str, int)) or not isinstance(
                        sender, (str, int)):
                    continue
                messages.append({
                    "message_id": str(mid)[:256],
                    "contact_id": str(sender)[:256],
                    "text": body[:10000],
                    "timestamp": ts,
                })
    # Drop anything without an id or sender — dedupe needs both.
    return [m for m in messages if m["message_id"] and m["contact_id"]]


def send_text(to: str, text: str, token: str, phone_number_id: str,
              timeout: int = 30) -> str:
    """Send one text message. Returns Meta's message id."""
    body = (text or "").strip()
    if len(body) > MAX_TEXT_LEN:
        body = body[: MAX_TEXT_LEN - 3].rstrip() + "..."
    phone_number_id = _check_target_id(phone_number_id, "phone number ID")
    url = f"{GRAPH_BASE}/{GRAPH_VERSION}/{phone_number_id}/messages"
    try:
        # trust_env=False: ignore proxy env vars — a malformed NO_PROXY
        # entry (e.g. bracketed IPv6) otherwise crashes Client
        # construction before any request (same reason as brain.py).
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": to,
                    "type": "text",
                    "text": {"preview_url": False, "body": body},
                },
            )
    except httpx.TimeoutException as e:
        raise MessagingError(f"WhatsApp send timeout: {e}") from e
    except httpx.HTTPError as e:
        raise MessagingError(f"WhatsApp send failed (network): {e}") from e
    if resp.status_code >= 400:
        raise MessagingError(
            f"WhatsApp send rejected (HTTP {resp.status_code})"
            f"{_error_detail(resp)}")
    try:
        return resp.json()["messages"][0]["id"]
    except (KeyError, IndexError, TypeError, ValueError):
        logger.warning("WhatsApp send: unparseable success response: %s",
                       resp.text[:300])
        return ""
