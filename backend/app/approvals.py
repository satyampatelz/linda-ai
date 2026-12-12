"""Approval gate — a user-controlled switch, nothing hardcoded.

APPROVAL_MODE=auto (default)
    The agent runs every action immediately. No prompts, no pauses.
    This is the default because the user asked for full obedience.

APPROVAL_MODE=ask
    Only the three external actions below pause and wait for a one-click
    Approve / Reject in the UI. Everything else still runs immediately.
    Set this from the Settings screen (⚙️) in the app — no file editing,
    no restart.

No other restrictions exist anywhere in the agent.
"""
import threading
import time
import uuid

from .config import settings

# Actions that leave the machine. Only these ever pause, and only in ask mode.
EXTERNAL_ACTIONS = {"github_push", "github_clone", "kaggle_submit"}

# How long (seconds) an approval waits in ask mode before counting as "no".
APPROVAL_TIMEOUT = 300


class ApprovalManager:
    def __init__(self, mode: str | None = None):
        # mode=None means "follow settings.approval_mode live" — so a change
        # in the Settings screen applies immediately, no restart. Tests may
        # pass an explicit mode to pin it.
        self._mode = (mode or "").strip().lower() or None
        self._pending: dict = {}
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        return self._mode or settings.approval_mode or "auto"

    @mode.setter
    def mode(self, value: str):
        self._mode = (value or "").strip().lower() or None

    @property
    def is_auto(self) -> bool:
        return self.mode != "ask"

    def request(self, task_id: str, action: str, detail: str,
                timeout: int = APPROVAL_TIMEOUT) -> bool:
        """Return True if the action may proceed.

        In auto mode, or for non-external actions, this returns instantly.
        In ask mode it blocks until the user clicks Approve/Reject in the UI
        (or the timeout passes, which counts as Reject).
        """
        if action not in EXTERNAL_ACTIONS or self.is_auto:
            return True

        approval_id = uuid.uuid4().hex[:16]
        event = threading.Event()
        record = {
            "id": approval_id,
            "task_id": task_id,
            "action": action,
            "detail": str(detail)[:2000],
            "decision": None,
            "event": event,
            "created_at": time.time(),
        }
        with self._lock:
            self._pending[approval_id] = record

        # Wait in slices: if the user switches approval mode to
        # "auto" while this waits, the action may proceed at once —
        # it used to sit out the full timeout despite auto mode.
        deadline = time.monotonic() + max(0, timeout)
        decided = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if event.wait(timeout=min(0.5, remaining)):
                decided = True
                break
            if self.is_auto:
                with self._lock:
                    rec = self._pending.get(approval_id)
                    if rec is not None and rec.get("decision") is None:
                        rec["decision"] = True
                decided = True
                break

        with self._lock:
            record = self._pending.pop(approval_id, record)
            # A decision that landed after event.wait timed out but
            # before this pop still counts: the agent has not acted on
            # the timeout yet (it only moves on after request() returns),
            # so the decision is atomic with the return. Without this,
            # decide() could return True ("approved") while request()
            # returned False — a late click approving an action the
            # agent had already skipped.
            decided = decided or record.get("decision") is not None

        if not decided:
            return False
        return bool(record.get("decision"))

    def pending_for_task(self, task_id: str):
        """The pending approval for a task, if any (safe to send to the UI)."""
        with self._lock:
            for rec in self._pending.values():
                if rec["task_id"] == task_id:
                    return {
                        "id": rec["id"],
                        "task_id": task_id,
                        "action": rec["action"],
                        "detail": rec["detail"],
                    }
        return None

    def decide(self, approval_id: str, approve: bool) -> bool:
        """Record the user's decision. Returns True only when this call
        actually recorded a fresh decision. False when there is no such
        approval, or it was already decided (by an earlier click) or
        cancelled (by Stop) — the caller must not report those as a
        successful approval."""
        with self._lock:
            rec = self._pending.get(approval_id)
            if not rec or rec.get("decision") is not None:
                return False
            # Decide under the lock: a Stop-cancel racing an Approve
            # must not flip the decision after the waiter woke.
            rec["decision"] = bool(approve)
            event = rec["event"]
        event.set()
        return True

    def cancel_for_task(self, task_id: str) -> int:
        """Reject every pending approval for a task (used by Stop) so a
        waiting agent loop wakes up immediately instead of waiting out the
        timeout. Returns how many were cancelled."""
        cancelled = 0
        with self._lock:
            recs = [r for r in self._pending.values()
                    if r["task_id"] == task_id]
            for rec in recs:
                if rec["decision"] is None:
                    rec["decision"] = False
                    cancelled += 1
        for rec in recs:
            rec["event"].set()
        return cancelled


# Shared instance used by the agent loop and the API.
approvals = ApprovalManager()
