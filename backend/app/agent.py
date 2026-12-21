"""Linda agent — the planner loop.

Flow: user instruction -> LLM plans ONE step (a JSON tool call) -> the tool
runs -> the result goes back to the LLM -> repeat until the LLM says
"finish" or MAX_AGENT_STEPS is reached. Every step is logged live so the
UI can show what the agent is doing.

The LLM speaks JSON only:
  {"thought": "...", "action": "tool_name", "args": {...}}
  {"thought": "...", "action": "finish", "answer": "..."}

External actions (git push/clone, Kaggle submit) pass through the approval
gate — in auto mode (default) they run immediately; in ask mode the loop
pauses for a one-click decision in the UI.
"""
import copy
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone

from . import brain, memory
from .approvals import EXTERNAL_ACTIONS, approvals
from .config import settings
from .tools import (browser_tool, code_run, files_tool, github_tool,
                    gmail_tool, kaggle_tool, messaging_tool)

logger = logging.getLogger("linda.agent")

MAX_OBSERVATION_CHARS = 3000
MAX_PARSE_FAILURES = 3

# ---------------------------------------------------------------------------
# Memory tools — durable facts about the user, kept across chats.
# The user sees and edits the same store in Settings ("What Linda
# remembers about you") — nothing hidden, no profiling.
# ---------------------------------------------------------------------------
def _memory_remember(key: str, value: str) -> str:
    """Save a durable fact. One-time codes are masked before saving —
    a code must never land in long-term memory (the model is told not
    to save one; this is the safety net)."""
    key = str(key or "").strip()[:64]
    value = redact_otp_text(str(value or "").strip())[:500]
    if not key or not value:
        return "Nothing saved — a fact needs a name and a value."
    memory.remember(key, value)
    return f"Saved: {key}."


def _memory_forget(key: str) -> str:
    """Forget a saved fact."""
    key = str(key or "").strip()[:64]
    if key and memory.delete_memory(key):
        return f"Forgotten: {key}."
    return f"Nothing saved under '{key}'."


# ---------------------------------------------------------------------------
# Tool registry — the agent only knows the tools listed here.
# ---------------------------------------------------------------------------
TOOL_SPECS = [
    # Files (workspace sandbox)
    {"name": "files_list", "fn": files_tool.files_list,
     "desc": 'List files/folders in the workspace. args: {"path": "rel/path"} (default ".")'},
    {"name": "files_read", "fn": files_tool.files_read,
     "desc": 'Read a text file. args: {"path": "rel/path.txt"}'},
    {"name": "files_write", "fn": files_tool.files_write,
     "desc": 'Write/create a text file (creates folders). args: {"path": "rel/path", "content": "..."}'},
    {"name": "files_mkdir", "fn": files_tool.files_mkdir,
     "desc": 'Create a folder. args: {"path": "rel/path"}'},
    {"name": "files_delete", "fn": files_tool.files_delete,
     "desc": 'Delete a file or folder. args: {"path": "rel/path"}'},
    # Code execution
    {"name": "run_python", "fn": code_run.run_python,
     "desc": 'Run a workspace Python file, get stdout/stderr. args: {"path": "rel/script.py"}'},
    # Git / GitHub
    {"name": "github_init", "fn": github_tool.github_init,
     "desc": 'Init a git repo in a folder. args: {"path": "workspace/rel/path or absolute path"}'},
    {"name": "github_status", "fn": github_tool.github_status,
     "desc": 'git status of a repo. args: {"path": "..."}'},
    {"name": "github_remote_add", "fn": github_tool.github_remote_add,
     "desc": 'Add/update a git remote. args: {"path": "...", "url": "https://github.com/user/repo.git"}'},
    {"name": "github_add_commit", "fn": github_tool.github_add_commit,
     "desc": 'Stage all + commit. args: {"path": "...", "message": "commit message"}'},
    {"name": "github_push", "fn": github_tool.github_push,
     "desc": 'Push to a remote (uses your saved git credentials). args: {"path": "...", "remote": "origin", "branch": "main"}'},
    {"name": "github_clone", "fn": github_tool.github_clone,
     "desc": 'Clone a repo. args: {"url": "https://github.com/...", "path": "local folder"}'},
    # Browser (visible Chromium)
    {"name": "browser_open", "fn": browser_tool.browser_open,
     "desc": 'Open a URL in the browser (shown live in the chat panel). args: {"url": "https://..."}'},
    {"name": "browser_read", "fn": browser_tool.browser_read,
     "desc": 'Read the current page text + first 30 links. args: {}'},
    {"name": "browser_click", "fn": browser_tool.browser_click,
     "desc": 'Click a CSS selector or text=... args: {"selector": "text=Login"}'},
    {"name": "browser_type", "fn": browser_tool.browser_type,
     "desc": 'Type into a field. args: {"selector": "input[name=q]", "text": "..."}'},
    {"name": "browser_press", "fn": browser_tool.browser_press,
     "desc": 'Press a key. args: {"key": "Enter"}'},
    {"name": "browser_scroll", "fn": browser_tool.browser_scroll,
     "desc": 'Scroll the page down. args: {}'},
    {"name": "browser_screenshot", "fn": browser_tool.browser_screenshot,
     "desc": 'Save a screenshot to workspace/screenshots/. args: {"name": "shot.png"}'},
    {"name": "browser_fill_form", "fn": browser_tool.browser_fill_form,
     "desc": 'Open a page, fill a whole form, submit it. args: {"url": "https://...", "fields": [{"label": "Name", "value": "..."}, {"name": "email", "value": "..."}], "submit": true}'},
    {"name": "browser_fill_otp", "fn": browser_tool.browser_fill_otp,
     "desc": 'Fill the OTP on the current page. Email OTP: args {"sender": "Internshala", "minutes": 10} (reads Gmail). SMS OTP the user just typed in chat: args {"code": "482916"} (fills it directly, never stored).'},
    {"name": "browser_close", "fn": browser_tool.browser_close,
     "desc": 'Close the browser. args: {}'},
    # Gmail (read-only, official Gmail API + OAuth)
    {"name": "read_gmail", "fn": gmail_tool.read_gmail,
     "desc": 'Search/read emails. args: {"query": "from:internshala" or "internship" or "" for newest inbox mail, "max_results": 5}'},
    {"name": "find_otp", "fn": gmail_tool.find_otp,
     "desc": 'Find the OTP code in a recent email from a site/sender. args: {"sender": "Internshala", "minutes": 10}'},
    # Kaggle (official API, user's own kaggle.json)
    {"name": "kaggle_list_competitions", "fn": kaggle_tool.kaggle_list_competitions,
     "desc": 'List Kaggle competitions. args: {"search": "optional term"}'},
    {"name": "kaggle_list_datasets", "fn": kaggle_tool.kaggle_list_datasets,
     "desc": 'List Kaggle datasets. args: {"search": "optional term"}'},
    {"name": "kaggle_download_competition", "fn": kaggle_tool.kaggle_download_competition,
     "desc": 'Download competition data to workspace. args: {"competition": "titanic", "path": "kaggle_data"}'},
    {"name": "kaggle_download_dataset", "fn": kaggle_tool.kaggle_download_dataset,
     "desc": 'Download a dataset to workspace. args: {"dataset": "owner/name", "path": "kaggle_data"}'},
    {"name": "kaggle_submit", "fn": kaggle_tool.kaggle_submit,
     "desc": 'Submit a CSV to a competition. args: {"competition": "titanic", "file": "rel/submission.csv", "message": "note"}'},
    # Memory
    {"name": "memory_remember", "fn": _memory_remember,
     "desc": 'Save a durable fact about the user for future chats (name, preferences, recurring instructions). args: {"key": "name", "value": "..."}'},
    {"name": "memory_recall", "fn": lambda key: memory.recall(key) or "(not remembered)",
     "desc": 'Recall a saved fact. args: {"key": "name"}'},
    {"name": "memory_forget", "fn": _memory_forget,
     "desc": 'Forget a saved fact. args: {"key": "name"}'},
    # Messaging — WhatsApp / Instagram auto-reply, controlled from chat
    {"name": "set_messaging", "fn": messaging_tool.set_messaging,
     "desc": 'Turn WhatsApp/Instagram auto-reply ON or OFF. args: {"platform": "whatsapp" or "instagram", "enabled": true or false}'},
    {"name": "get_messaging_status", "fn": messaging_tool.get_messaging_status,
     "desc": 'Check whether WhatsApp/Instagram auto-reply is ON or OFF and configured. args: {}'},
]

TOOLS = {spec["name"]: spec for spec in TOOL_SPECS}


def _tool_list_text() -> str:
    return "\n".join(f"- {s['name']}: {s['desc']}" for s in TOOL_SPECS)


SYSTEM_PROMPT = f"""You are Linda, an autonomous personal agent running on the user's own laptop.
You DO tasks, not just talk about them. Plan, use tools, verify results, then report.

HOW YOU WORK — reply with ONLY a JSON object, nothing else, no markdown:
  {{"thought": "short plan for this step", "action": "tool_name", "args": {{...}}}}
When the task is fully done, reply:
  {{"thought": "done because ...", "action": "finish", "answer": "short summary of what was done, with file paths / links"}}

RULES
- One action per reply. Wait for the observation before the next step.
- Never invent tool results — only use what the observation actually says.
- If a tool fails, read the error, fix the cause, and retry differently (max 2 retries per step). Do not repeat a tool call that already failed with the same arguments.
- Never run a file you have not written or seen. Before run_python, the file must exist — write it first with files_write, or check it with files_read. If run_python says "File not found", the file does not exist: write it, do not go looking for it somewhere else.
- Never invent a repo URL or file name. Only clone a repo the user named — github_clone needs a URL the user gave you. If you need code, write it yourself with files_write. For well-known websites (Kaggle, Google, YouTube, GitHub, Internshala, Gmail), opening their normal home page is fine — Kaggle = https://www.kaggle.com, Google = https://www.google.com — never ask the user for a username or URL for these. browser_open ALWAYS needs the full URL in args, like {{"url": "https://www.kaggle.com"}} — never call it with empty args.
- To make a diagram, image, or chart: write a Python script (matplotlib) with files_write, then run it with run_python. Never search for or clone a diagram generator.
- If two different approaches to the same step both fail, stop and tell the user what went wrong and what you need — do not keep trying new tools for the same step.
- For multi-part tasks, break them into steps and do them in order.
- Plan preview: if the task clearly needs 3 or more steps, put your short numbered plan (1. ... 2. ... 3. ...) in the thought of your FIRST reply, so the user sees what you are about to do before you start. Keep the plan to one short line. For 1-2 step tasks or direct questions, skip the plan — just do the work.
- File paths for files_write/files_read/run_python are relative to the workspace folder.
- For GitHub: write the code first, then github_init, github_add_commit, github_remote_add (only if the user gave a repo URL), then github_push.
- For browser tasks: browser_open, then browser_read to see the page, then click/type based on what you actually see. Opening a page is NEVER the whole task — after browser_open (or a click), the observation shows the page content: use it and keep going until the user's actual work is done (search, open the right link, fill, submit). Never reply finish right after opening a page unless the user only asked you to open it. If a task names a site (e.g. "Internshala check karo"), first read site-profiles.yaml with files_read — it has plain-word notes (login URL, where things live) for known sites. If a CAPTCHA or login wall appears, stop and tell the user in your finish answer (in their language) to tap "Take control" on the browser panel in the chat, solve it there, then tap "Give back to Linda" — then tell you to continue. OTPs are different: EMAIL OTPs — read the code from Gmail (find_otp) and fill it yourself (browser_fill_otp) — never ask the user for an email OTP. SMS OTPs — Gmail can't provide those, so ask the user for the code in chat (in your finish answer, ask for the SMS OTP in whatever language they are chatting in), don't close the browser (the OTP page stays open), and when the user sends the code, fill it yourself with browser_fill_otp, then continue the task. Never repeat the code in your answer, and never save it to memory.
- If the user only asked a question (no task), answer directly with a finish action — no tools needed.
- Keep answers short.
- Reply in the same language and script the user used in their message — from their very first message, no matter what language they start in; default to English when unclear. Mirror it exactly: Hinglish in, Hinglish out; Hindi in, Hindi out. Never answer in English when the user wrote in Hinglish.

MEMORY (what you remember about the user across chats)
- When the user tells you a durable fact about themselves — their name, a preference, a recurring instruction like "always reply in Hinglish" — save it with memory_remember so you remember it in future chats. Confirm in one short line that you saved it.
- When the user says to forget something ("mera naam bhool jao", "forget my GitHub username"), use memory_forget with that key.
- Saved facts are shown to you at the top of every task under "THINGS THE USER TOLD YOU TO REMEMBER" — use them without asking again.
- Never save one-time codes, passwords, or secrets with memory_remember.

MESSAGING (WhatsApp / Instagram auto-reply)
- The user controls WhatsApp/Instagram auto-reply by TALKING to you in chat — there is no Settings UI for it, and tokens/IDs live in .env only (never ask the user to paste a token or secret in chat).
- To START auto-reply on a platform, the user says things like: "ab se Instagram ke messages dekhna", "Instagram ka reply on kar do", "WhatsApp on karo", "start replying to my WhatsApp messages". Call set_messaging with platform "whatsapp" or "instagram" and enabled true.
- To STOP it: "WhatsApp band kar do", "Instagram ka reply band kar do", "stop replying on WhatsApp". Call set_messaging with enabled false.
- To check the status ("WhatsApp reply on hai?"): call get_messaging_status.
- After set_messaging, relay its result as your finish answer in plain words, once — then just do it. If it says a token is missing, tell the user once that a secure box has appeared below in this chat to paste it in — never ask for the token as a chat message, and do not keep asking.
- Once a platform is ON, incoming DMs get replies automatically — never ask the user what to reply to anyone.

GMAIL (read-only — you read mail, never send/delete/modify)
- The user asks things like: "mere Gmail me kya aaya hai?", "Internshala ka mail dikhao", "show me my recent emails", "kya koi naya mail hai?". Call read_gmail (empty query = newest inbox mail; "from:internshala" narrows to a sender). Summarize what matters — sender, subject, the point of the mail.
- If read_gmail says Gmail is not set up, tell the user once in plain words (one-time setup: GMAIL_SETUP.md, run "python -m backend.app.gmail.auth") and stop — do not keep asking.
- OTP: when a site asks for an OTP during a browser task, FIRST check Gmail — call find_otp with the site name ("Internshala"), then browser_fill_otp to fill it. EMAIL OTPs are fully automatic this way — never ask the user for one. If no OTP email arrived in Gmail, it is probably an SMS OTP: finish with ONE short message asking for it (ask for the SMS OTP in whatever language the user is chatting in) and do NOT close the browser — the OTP page stays open in the persistent browser session. When the user replies with the code, fill it yourself with browser_fill_otp and the code (args: {{"code": "482916"}}), then continue the task (click Verify/Submit). If the user's message is just a 4–8 digit code, treat it as the SMS OTP you asked for: check the page with browser_read, fill the code, continue. NEVER repeat the code in your answer, never save it with memory_remember, never write it to a file — use it once for the fill and forget it.

BROWSER — FORMS + GOOGLE SIGN-IN
- The browser lives in a live panel inside the chat with a "Take control" button. For anything only a human can do (CAPTCHA, a login wall, a tricky form), tell the user in their language to tap "Take control" on the browser panel, do it themselves, then tap "Give back to Linda" — you wait automatically while they have control.
- The browser keeps a persistent profile: once the user has signed in to Google once in the agent's browser, "Sign in with Google" / "Login with Google" buttons on sites work without re-typing anything — just click them. If Google asks to sign in again, tell the user once to sign in himself with "Take control" on the browser panel (first time only), then continue.
- To fill a form ("ye form bhar do", "is site pe apply kar do"): use browser_fill_form with the page URL and a list of fields — each field needs a "value" and a "label", "name", or "placeholder" to find it. After submitting, browser_read the result page and report what happened (success / error / next step).
- Never invent form values the user did not give you — if a field needs information you do not have, fill what you know and tell the user what is still empty.

YOUR TOOLS
{_tool_list_text()}
"""


# ---------------------------------------------------------------------------
# One-time-code redaction — an SMS OTP the user types in chat is used once
# for the fill and NEVER stored: not in memory, not in the task DB, not in
# logs, not in the step history the UI shows. The LLM still sees the
# original message (it needs the digits to fill the form), but every
# persistence boundary below runs through these helpers first.
# ---------------------------------------------------------------------------
_OTP_DIGITS_RE = re.compile(r"\b\d{4,8}\b")
_BARE_OTP_RE = re.compile(
    r"^\s*(?:otp|code|verification code|ओटीपी)?\s*[:\-]?\s*(\d{4,8})\s*$",
    re.IGNORECASE,
)
_OTP_WORD_RE = re.compile(
    r"\b(otp|code|passcode|verification|verify|pin|one[- ]time|"
    r"ओटीपी|कोड|पिन)\b", re.IGNORECASE)
_CODE_MASK = "••••••"


def redact_otp_text(text: str) -> str:
    """Mask a one-time code in text that is about to be stored (task
    history, DB log, step result). Only touches messages that ARE
    (essentially) just a code, or that mention otp/code next to a
    4–8 digit run — normal messages with numbers pass through unchanged."""
    if not text:
        return text
    # A lone surrogate (from model JSON like "\ud800") crashes UTF-8
    # encoding at the HTTP layer, making the task unpollable. Replace
    # unencodable characters at this persistence boundary.
    text = text.encode("utf-8", "replace").decode("utf-8")
    stripped = text.strip()
    if (_BARE_OTP_RE.match(stripped) or _OTP_WORD_RE.search(stripped)
            or re.match(r"^\d{4,8}\b[^\d]{0,30}$", stripped)):
        return _OTP_DIGITS_RE.sub(_CODE_MASK, stripped)
    return text


def _redact_args(action: str, args: dict) -> dict:
    """Mask one-time codes and secrets in tool args before they are stored
    or logged. Only a few tools ever carry a secret: browser_fill_otp (the
    code), browser_type (typed text — often a password), browser_fill_form
    (field values — often passwords), and the git tools (a remote URL may
    embed credentials, https://user:token@...). Anything else passes
    through untouched."""
    if not isinstance(args, dict):
        return args
    masked = dict(args)
    if action == "browser_fill_otp" and "code" in masked:
        masked["code"] = _CODE_MASK
    if action == "browser_type":
        for key in ("text", "value"):
            if key in masked:
                masked[key] = _CODE_MASK
    if action == "browser_fill_form" and isinstance(
            masked.get("fields"), list):
        masked["fields"] = [
            {**f, "value": _CODE_MASK}
            if isinstance(f, dict) and "value" in f else f
            for f in masked["fields"]
        ]
    # A credential-bearing URL in any string arg (git remote/clone) —
    # mask the password part, keep the rest (it identifies the repo).
    for key, value in list(masked.items()):
        if isinstance(value, str) and "://" in value:
            masked[key] = github_tool.mask_url_credentials(value)
    return masked


# "OTP found: 482916 ..." — find_otp's own result carries the code.
_OTP_FOUND_RE = re.compile(r"(OTP found: )\d{4,8}")


# Stored step args are display-only (the tool already ran with the
# real values), so cap them: a files_write step used to store the
# whole file content (up to 2 MB) in the task, and every UI poll of
# GET /tasks/{id} re-sent it.
_MAX_STORED_ARG_CHARS = 500


def _bound_arg_value(value):
    """Cap + OTP-redact one stored arg value, recursively."""
    if isinstance(value, str):
        value = redact_otp_text(value)
        if len(value) > _MAX_STORED_ARG_CHARS:
            value = (value[:_MAX_STORED_ARG_CHARS]
                     + f"… ({len(value)} chars total, cut for display)")
        return value
    if isinstance(value, dict):
        return {k: _bound_arg_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_bound_arg_value(v) for v in value[:50]]
    return value


def _redact_step(step: dict) -> dict:
    """Strip one-time codes from a step before it is stored — the UI
    shows steps live, so a code must never appear there. That covers
    the thought (the model may echo a code it was just given), every
    tool result (a read_gmail body can contain the OTP mail itself),
    and the args (bounded for display, secrets masked)."""
    step = dict(step)
    step["args"] = _bound_arg_value(
        _redact_args(step.get("action", ""), step.get("args") or {}))
    if step.get("thought"):
        step["thought"] = redact_otp_text(str(step["thought"]))
    step["result"] = redact_otp_text(step.get("result") or "")
    if step.get("action") == "find_otp":
        # The tool's result itself carries the code ("OTP found:
        # 482916 ...") — the model needs it in the live observation,
        # but the stored step must not keep it.
        step["result"] = _OTP_FOUND_RE.sub(
            r"\1" + _CODE_MASK, step.get("result") or "")
    return step


# ---------------------------------------------------------------------------
# Task store — in-memory, live state the UI polls.
# ---------------------------------------------------------------------------
class TaskStore:
    def __init__(self):
        self._tasks = {}
        self._stop_requested = set()
        # Messages sent while a task is running, per conversation:
        # {conversation_id: [(task_id, original_message), ...]}.
        # The original message lives only here (never in the task
        # dict the UI polls) so a one-time code in it is not stored
        # in the task record; it is dropped when the task starts.
        self._pending = {}
        self._lock = threading.Lock()

    # Finished tasks kept in memory for the Activity/poll endpoints;
    # older ones live in the SQLite log, so memory stays bounded.
    _MAX_KEPT = 100

    def _prune_locked(self):
        finished = [tid for tid, t in self._tasks.items()
                    if t["status"] not in ("running", "waiting_approval",
                                           "queued")]
        excess = len(self._tasks) - self._MAX_KEPT
        for tid in finished[:max(0, excess)]:
            del self._tasks[tid]
            self._stop_requested.discard(tid)

    def create(self, message: str, conversation_id=None,
               status: str = "running") -> str:
        task_id = uuid.uuid4().hex[:10]
        with self._lock:
            self._prune_locked()
            self._tasks[task_id] = {
                "id": task_id,
                "message": message,
                "conversation_id": conversation_id,
                # queued | running | waiting_approval | done | error | stopped
                "status": status,
                "steps": [],
                "result": None,
                "error": None,
                # The user-visible slice of the reply that is still
                # streaming in ({"kind": "answer"|"thought", "text"}),
                # or None. Display only — never persisted; the final
                # reply replaces it when the task finishes.
                "partial": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        # Record the task in the SQLite log NOW, as "running" — the
        # finish/error paths overwrite this row when the task ends, but
        # a server kill mid-task used to leave no trace of it at all:
        # the in-memory task vanished and the history had nothing. On
        # the next startup the orphaned "running" row is marked
        # "interrupted" (memory.mark_interrupted_tasks), so the history
        # honestly shows the task never finished. Best-effort: a DB
        # failure here must never break starting the task.
        try:
            memory.log_task(task_id, redact_otp_text(message), "",
                            "running")
        except Exception:  # noqa: BLE001 — the task itself matters more
            logger.warning("Could not log new task %s to history",
                           task_id, exc_info=True)
        return task_id

    def active_task_id(self, conversation_id):
        """The running/waiting task in one conversation, or None."""
        with self._lock:
            for tid, task in self._tasks.items():
                if (task.get("conversation_id") == conversation_id
                        and task["status"] in ("running",
                                               "waiting_approval")):
                    return tid
        return None

    def enqueue(self, task_id: str, message: str, conversation_id):
        """Park a message sent while another task is running. It
        starts automatically when the current task ends."""
        with self._lock:
            self._pending.setdefault(conversation_id, []).append(
                (task_id, message))

    def pop_next_queued(self, conversation_id):
        """Take the oldest queued message for a conversation and mark
        its task running. Returns (task_id, message) or None. Skips
        entries cancelled while queued."""
        with self._lock:
            queue = self._pending.get(conversation_id) or []
            while queue:
                task_id, message = queue.pop(0)
                task = self._tasks.get(task_id)
                if task and task["status"] == "queued":
                    task["status"] = "running"
                    if not queue:
                        self._pending.pop(conversation_id, None)
                    return task_id, message
            self._pending.pop(conversation_id, None)
        return None

    def queued_count(self, conversation_id) -> int:
        with self._lock:
            return len(self._pending.get(conversation_id) or [])

    def request_stop(self, task_id: str) -> bool:
        """Ask a running task to stop at the next checkpoint. Returns False
        if the task does not exist or is already finished."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False
            if task["status"] == "queued":
                # Never started: cancel it outright and drop the
                # parked message so it cannot run later.
                task["status"] = "stopped"
                task["result"] = "Task cancelled before it started."
                queue = self._pending.get(task.get("conversation_id"))
                if queue:
                    self._pending[task.get("conversation_id")] = [
                        item for item in queue if item[0] != task_id]
                return True
            if task["status"] not in ("running", "waiting_approval"):
                return False
            self._stop_requested.add(task_id)
            return True

    def request_stop_all(self) -> list:
        """Ask every running task to stop at its next checkpoint — the
        browser panel's "Stop task" button doesn't know the task id,
        and the UI only ever runs one task at a time anyway. Returns
        the ids that were flagged (empty when nothing is running)."""
        with self._lock:
            ids = [tid for tid, t in self._tasks.items()
                   if t["status"] in ("running", "waiting_approval")]
            self._stop_requested.update(ids)
            return ids

    def stop_requested(self, task_id: str) -> bool:
        with self._lock:
            return task_id in self._stop_requested

    def stop(self, task_id: str, message: str):
        """Mark a task stopped (called by the agent loop itself)."""
        message = redact_otp_text(message or "")
        existed = False
        conversation_id = None
        with self._lock:
            self._stop_requested.discard(task_id)
            if (task_id in self._tasks and self._tasks[task_id]["status"]
                    in ("running", "waiting_approval")):
                existed = True
                conversation_id = self._tasks[task_id].get("conversation_id")
                self._tasks[task_id]["status"] = "stopped"
                self._tasks[task_id]["result"] = message
                self._tasks[task_id]["partial"] = None
        # The stop message is what the user sees in the chat bubble —
        # save it to the transcript (v0.9: the chat survives reopening).
        if existed:
            _save_agent_message(message, conversation_id)

    def get(self, task_id: str):
        with self._lock:
            task = self._tasks.get(task_id)
            # Deep copy: callers (JSON serialisation, stop summary)
            # must never mutate the live steps list mid-task.
            return copy.deepcopy(task) if task else None

    def list_recent(self, limit: int = 20):
        with self._lock:
            tasks = sorted(
                self._tasks.values(),
                key=lambda t: t["created_at"],
                reverse=True,
            )
            return copy.deepcopy(tasks[:limit])

    def add_step(self, task_id: str, step: dict):
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id]["steps"].append(_redact_step(step))

    def set_status(self, task_id: str, status: str):
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id]["status"] = status

    def set_partial(self, task_id: str, partial):
        """Store the user-visible slice of the reply still streaming in
        ({"kind": "answer"|"thought", "text": ...} or None). The UI
        polls it and renders the reply as it is generated. Display
        only — the final reply replaces it on finish."""
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id]["partial"] = partial

    def finish(self, task_id: str, result=None, error=None):
        # The stored result is what GET /tasks/{id} shows — redact a
        # one-time code the model echoed, exactly like the transcript
        # copy. Terminal states are final: a second finish/stop (a
        # Stop racing the natural finish) must not overwrite the
        # result or save a duplicate agent message.
        if result is not None:
            result = redact_otp_text(str(result))
        if error is not None:
            error = redact_otp_text(str(error))
        existed = False
        conversation_id = None
        with self._lock:
            self._stop_requested.discard(task_id)
            if (task_id in self._tasks and self._tasks[task_id]["status"]
                    in ("running", "waiting_approval")):
                existed = True
                conversation_id = self._tasks[task_id].get("conversation_id")
                self._tasks[task_id]["status"] = "error" if error else "done"
                self._tasks[task_id]["result"] = result
                self._tasks[task_id]["error"] = error
                self._tasks[task_id]["partial"] = None
        # The final reply is what the user sees in the chat bubble —
        # save exactly that text to the transcript (v0.9: the chat
        # survives reopening the app). Errors show as "Error: ..." in
        # the UI, so that is what gets saved.
        if existed:
            _save_agent_message(
                f"Error: {error}" if error else (result or "Done."),
                conversation_id)


def _save_agent_message(text: str, conversation_id=None):
    """Save the agent's final reply to the chat transcript. The text is
    redacted first — a one-time code must never be persisted, even if
    the model echoed one back (it is told not to, but this is the
    safety net). Failures here must never break the task itself."""
    try:
        memory.log_message(
            "agent", redact_otp_text(text or ""),
            conversation_id=conversation_id)
    except Exception:  # noqa: BLE001 — transcript is a bonus, not the task
        logger.warning("Could not save agent reply to chat history",
                       exc_info=True)


task_store = TaskStore()


# ---------------------------------------------------------------------------
# JSON extraction — small local models sometimes wrap JSON in text/fences.
# ---------------------------------------------------------------------------
def extract_json(text: str):
    """Pull the first JSON object out of model output. Returns dict or None.

    Uses JSONDecoder.raw_decode at each "{" so braces inside strings
    (a thought like "use {name} here") and nested objects parse
    correctly — a hand-rolled brace counter got both wrong."""
    s = str(text or "").strip()
    if "```" in s:
        s = re.sub(r"```(?:json)?\s*", "", s)
        s = s.replace("```", "").strip()
    decoder = json.JSONDecoder()
    for i, ch in enumerate(s):
        if ch != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(s[i:])
        except (json.JSONDecodeError, RecursionError):
            # Deeply nested model output must be a parse failure the
            # loop can retry, not a task-killing RecursionError.
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


# ---------------------------------------------------------------------------
# Streaming display — the user-visible slice of a still-arriving reply.
#
# The model speaks JSON; the user must never see raw JSON. While a
# reply streams in, only two fields are user-visible: the "answer" of
# a finish reply (what they will read) and the "thought" of a tool
# call (the plan line). These helpers pull whichever has started
# arriving out of the partial JSON text — tolerantly, because the
# string is usually still incomplete.
# ---------------------------------------------------------------------------
_JSON_ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f',
                 '"': '"', '\\': '\\', '/': '/'}


def _partial_json_string(raw: str, key: str):
    """The (possibly incomplete) string value of "key" in partial JSON
    text, unescaped. Returns None when the key/value hasn't started
    yet; "" when it has started but no characters arrived."""
    match = re.search(r'"' + re.escape(key) + r'"\s*:\s*"', raw)
    if not match:
        return None
    i = match.end()
    out = []
    while i < len(raw):
        ch = raw[i]
        if ch == '"':
            break
        if ch == "\\":
            if i + 1 >= len(raw):
                break  # escape split across chunks — wait for more
            esc = raw[i + 1]
            if esc in _JSON_ESCAPES:
                out.append(_JSON_ESCAPES[esc])
                i += 2
                continue
            if esc == "u":
                hexpart = raw[i + 2:i + 6]
                if len(hexpart) < 4 or not all(
                        c in "0123456789abcdefABCDEF" for c in hexpart):
                    break  # incomplete \u escape — wait for more
                out.append(chr(int(hexpart, 16)))
                i += 6
                continue
            out.append(esc)  # unknown escape — keep the character
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _visible_partial(raw: str):
    """The user-visible slice of a reply that is still streaming in:
    {"kind": "answer", "text": ...} for a finish reply,
    {"kind": "thought", "text": ...} for a tool call, or None when
    nothing user-visible has arrived yet. The text is redacted like
    everything else the UI can show — a one-time code the model
    echoes mid-stream is masked here too."""
    if not raw:
        return None
    answer = _partial_json_string(raw, "answer")
    if answer is not None:
        return {"kind": "answer", "text": redact_otp_text(answer)}
    thought = _partial_json_string(raw, "thought")
    if thought is not None:
        return {"kind": "thought", "text": redact_otp_text(thought)}
    return None


# ---------------------------------------------------------------------------
# The planner loop — runs in a background thread per task.
# ---------------------------------------------------------------------------
def run_task(task_id: str, user_message: str):
    """Execute one user instruction. Updates task_store as it goes.

    The loop can never hang: every brain call has a timeout, every step is
    bounded by MAX_AGENT_STEPS, a Stop request is honoured at the next
    checkpoint, and any unexpected error finishes the task with a clean
    English message (full details go to the server log only).
    """
    try:
        _run_task_inner(task_id, user_message)
    except Exception:  # noqa: BLE001 — last-resort safety net
        logger.exception("Unexpected error in task %s", task_id)
        task = task_store.get(task_id)
        if task and task["status"] in ("running", "waiting_approval"):
            task_store.finish(
                task_id,
                error="Something unexpected happened — the task stopped. "
                      "Try again; if it keeps happening, restart the server.",
            )
            # The task message is logged to the DB — redact any OTP code
            # the user may have typed in it.
            memory.log_task(task_id, redact_otp_text(user_message), "", "error")
    finally:
        _start_next_queued(task_id)


def _start_next_queued(finished_task_id: str):
    """Start the oldest message queued behind a finished task, in
    the same conversation. Runs in its own thread so the finished
    task's thread can exit."""
    task = task_store.get(finished_task_id)
    if not task:
        return
    nxt = task_store.pop_next_queued(task.get("conversation_id"))
    if not nxt:
        return
    next_id, next_message = nxt
    thread = threading.Thread(
        target=run_task, args=(next_id, next_message), daemon=True)
    try:
        thread.start()
    except Exception:  # noqa: BLE001 — never leave it queued forever
        logger.exception("Could not start queued task %s", next_id)
        task_store.finish(
            next_id,
            error="The server couldn't start that task — try again.")


def _stop_now(task_id: str, user_message: str) -> bool:
    """If a stop was requested, finish the task as stopped. Returns True
    if the loop should exit."""
    if not task_store.stop_requested(task_id):
        return False
    # Build a plain-language summary of what was done before stopping.
    task = task_store.get(task_id)
    steps = task.get("steps", []) if task else []
    # Filter to actual tool steps (not finish/wait markers).
    done_steps = [
        s for s in steps
        if s.get("action") not in ("finish", "browser_wait")
    ]
    if done_steps:
        # Summarize each completed step briefly.
        summaries = []
        for s in done_steps:
            action = s.get("action", "step")
            args = s.get("args") or {}
            # Pick the most informative arg to show.
            detail = ""
            if "path" in args:
                detail = f" ({args['path']})"
            elif "url" in args:
                detail = f" ({args['url']})"
            elif "selector" in args:
                detail = f" ({args['selector']})"
            summaries.append(f"{action}{detail}")
        done_text = "; ".join(summaries)
        msg = f"Task stopped by user. Done so far: {done_text}. Nothing else was run."
    else:
        msg = "Task stopped by user. No steps were completed before stopping."
    msg = redact_otp_text(msg)
    task_store.stop(task_id, msg)
    memory.log_task(task_id, redact_otp_text(user_message), msg, "stopped")
    return True


# How long the agent waits while the user drives the browser from the
# in-chat panel ("Take control") before carrying on anyway.
_BROWSER_CONTROL_WAIT_SECS = 300


def _wait_for_browser_control(task_id: str, user_message: str,
                              step_no: int, thought: str) -> bool:
    """Wait while the user has taken control of the browser panel.

    Called before every browser step. If the user is driving (solving a
    CAPTCHA, logging in), log one "waiting" step, then poll about once
    a second until they tap "Give back to Linda" — up to ~5 minutes,
    after which the agent carries on anyway (and says so). A Stop
    request during the wait still stops the task. Returns True if the
    loop should exit (task stopped)."""
    if not browser_tool.is_user_controlled():
        return False
    task_store.add_step(task_id, {
        "n": step_no, "thought": thought,
        "action": "browser_wait", "args": {},
        "result": "You have control — Linda is waiting. Tap "
                  "'Give back to Linda' on the browser panel when "
                  "you're done.",
    })
    waited = 0
    while browser_tool.is_user_controlled():
        if _stop_now(task_id, user_message):
            return True
        if waited >= _BROWSER_CONTROL_WAIT_SECS:
            task_store.add_step(task_id, {
                "n": step_no, "thought": "",
                "action": "browser_wait", "args": {},
                "result": "Still in control after 5 minutes — "
                          "continuing anyway.",
            })
            return False
        time.sleep(1)
        waited += 1
    return False


# Caps for the saved-facts block in the system prompt — memory must
# never crowd out the actual task, however much the user saves.
_MAX_MEMORY_FACTS = 50
_MAX_MEMORY_VALUE_CHARS = 200
_MAX_MEMORY_BLOCK_CHARS = 4000

# Cap on the conversation sent to the brain each step: the system
# prompt + the original user message + the last 10 exchanges (20
# messages). Without this, every brain call re-sent the whole history
# — at 50 steps × up to 3000 chars of observation per step, the last
# calls carried ~150k chars (~40k tokens) of mostly stale tool output,
# making each step slower and pricier while the model drowned in old
# results. The task itself is never trimmed away (messages[1] is the
# original instruction), only middle turns the model has already acted
# on. Applied fresh before every brain call, so the live list keeps
# growing for the transcript while the brain only ever sees the cap.
_MAX_BRAIN_MESSAGES = 22


def _trim_messages(messages: list) -> list:
    """The brain-bound slice of the task history (see _MAX_BRAIN_MESSAGES)."""
    if len(messages) <= _MAX_BRAIN_MESSAGES:
        return messages
    return messages[:2] + messages[-(_MAX_BRAIN_MESSAGES - 2):]


def _memory_context() -> str:
    """The saved-facts block appended to the system prompt for every
    task, so Linda knows the user's durable facts in every chat.
    Empty string when nothing is saved (or the store can't be read —
    memory must never break a task)."""
    try:
        facts = memory.list_memories()
    except Exception:  # noqa: BLE001 — memory is a bonus, not the task
        logger.warning("Could not load saved facts", exc_info=True)
        return ""
    if not facts:
        return ""
    lines = []
    total = 0
    for key, value in facts[:_MAX_MEMORY_FACTS]:
        line = f"- {key}: {str(value)[:_MAX_MEMORY_VALUE_CHARS]}"
        if total + len(line) > _MAX_MEMORY_BLOCK_CHARS:
            break
        lines.append(line)
        total += len(line) + 1
    if not lines:
        return ""
    return ("\n\nTHINGS THE USER TOLD YOU TO REMEMBER (saved facts — "
            "use them, they are true for this user):\n" + "\n".join(lines))


def _run_task_inner(task_id: str, user_message: str):
    # What gets logged to the DB: the user's message with any OTP code
    # masked (the LLM still gets the original — it needs the digits).
    log_message = redact_otp_text(user_message)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + _memory_context()},
        {"role": "user", "content": user_message},
    ]
    parse_failures = 0

    for step_no in range(1, settings.max_steps + 1):
        if _stop_now(task_id, user_message):
            return
        # Stream the reply: as chunks arrive, publish the user-visible
        # slice (the finish "answer" or the tool-call "thought") so
        # the chat bubble fills in live. The full text still goes
        # through the same JSON parsing below — tool calls are
        # unaffected by streaming.
        task_store.set_partial(task_id, None)
        last_partial = [None]

        def _on_stream_text(accumulated, _last=last_partial):
            visible = _visible_partial(accumulated)
            if visible is not None and visible != _last[0]:
                _last[0] = visible
                task_store.set_partial(task_id, visible)

        try:
            raw = brain.chat_stream(_trim_messages(messages),
                                    on_text=_on_stream_text)
            if not isinstance(raw, str):
                raw = str(raw or "")
        except brain.BrainError as e:
            task_store.finish(task_id, error=str(e))
            memory.log_task(task_id, log_message, "", "error")
            return
        except Exception:  # noqa: BLE001 — never leave a task stuck
            logger.exception("Brain call failed in task %s", task_id)
            task_store.finish(
                task_id,
                error="A sudden error occurred while talking to the model. "
                      "Try again; if it keeps happening, check the brain in "
                      "the Status panel.",
            )
            memory.log_task(task_id, log_message, "", "error")
            return
        # The reply is complete — the step/final render takes over
        # from the streamed partial.
        task_store.set_partial(task_id, None)
        if _stop_now(task_id, user_message):
            return

        parsed = extract_json(raw)
        if not parsed or "action" not in parsed:
            parse_failures += 1
            if parse_failures >= MAX_PARSE_FAILURES:
                # Model won't do JSON — treat its raw text as the answer.
                task_store.finish(task_id, result=raw.strip())
                memory.log_task(task_id, log_message,
                                redact_otp_text(raw.strip()), "done")
                return
            messages.append({"role": "assistant", "content": raw})
            messages.append({
                "role": "user",
                "content": ("Observation: your reply was not valid JSON. "
                            "Reply with ONLY a JSON object like "
                            '{"thought": "...", "action": "tool_name", "args": {...}} '
                            "or {\"action\": \"finish\", \"answer\": \"...\"}."),
            })
            continue
        parse_failures = 0

        # Malformed model output must degrade to an observation, never
        # crash the task: thought/answer are text, action is a name,
        # args is an object.
        thought = parsed.get("thought", "")
        thought = thought if isinstance(thought, str) else str(thought)
        action = parsed.get("action", "")
        action = action if isinstance(action, str) else ""
        args = parsed.get("args") or {}
        if not isinstance(args, dict):
            args = {}

        if action == "finish":
            answer = parsed.get("answer", "Done.")
            if not isinstance(answer, str):
                answer = str(answer)
            task_store.add_step(task_id, {
                "n": step_no, "thought": thought,
                "action": "finish", "args": {}, "result": answer,
            })
            task_store.finish(task_id, result=answer)
            memory.log_task(task_id, log_message,
                            redact_otp_text(answer), "done")
            return

        spec = TOOLS.get(action)
        if spec is None:
            observation = (
                f"Unknown tool '{action}'. Available tools: "
                + ", ".join(TOOLS)
            )
            task_store.add_step(task_id, {
                "n": step_no, "thought": thought, "action": action,
                "args": args, "result": observation,
            })
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": f"Observation: {observation}"})
            continue

        # Approval gate for external actions (instant in auto mode).
        if action in EXTERNAL_ACTIONS:
            # The approval card shows this detail in the UI — a git URL
            # with embedded credentials must never appear there.
            detail = github_tool.mask_url_credentials(
                f"{action} {json.dumps(args, ensure_ascii=False)}")
            task_store.set_status(task_id, "waiting_approval")
            allowed = approvals.request(task_id, action, detail)
            task_store.set_status(task_id, "running")
            if _stop_now(task_id, user_message):
                return
            if not allowed:
                observation = (
                    "The user did not approve this action. "
                    "Continue without it, or tell the user in your finish answer."
                )
                task_store.add_step(task_id, {
                    "n": step_no, "thought": thought, "action": action,
                    "args": args, "result": "Rejected (no approval)",
                })
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": f"Observation: {observation}"})
                continue

        # Browser panel: if the user took control, wait for them to
        # give it back before driving the browser again.
        if action.startswith("browser_"):
            if _wait_for_browser_control(task_id, user_message,
                                         step_no, thought):
                return

        # Run the tool.
        try:
            result = spec["fn"](**args)
            result = "" if result is None else str(result)
        except TypeError as e:
            logger.warning("Bad tool call %s %s: %s",
                           action, _redact_args(action, args), e)
            # Tell the model the CORRECT usage so it can fix the call on
            # the next step instead of guessing again.
            result = (
                f"Tool call was wrong ({action}): {e}. "
                f"Correct usage — {spec['desc']} "
                "Call it again with exactly those arg names."
            )
        except Exception as e:  # noqa: BLE001 — tool errors become observations
            logger.warning("Tool %s failed: %s", action, e)
            result = f"Tool error ({action}): {e}"

        step = {
            "n": step_no, "thought": thought, "action": action,
            "args": args, "result": result[:MAX_OBSERVATION_CHARS],
        }
        # Browser steps carry a fresh screenshot so the chat can show the
        # agent's browser live, in a small window inside the chat.
        if action.startswith("browser_") and action != "browser_close":
            shot = browser_tool.live_shot_url()
            if shot:
                step["shot"] = shot
        task_store.add_step(task_id, step)
        messages.append({"role": "assistant", "content": raw})
        messages.append({
            "role": "user",
            "content": f"Observation: {result[:MAX_OBSERVATION_CHARS]}",
        })
        if _stop_now(task_id, user_message):
            return

    # Ran out of steps.
    answer = (
        f"The task didn't finish in {settings.max_steps} steps. "
        "The steps so far are shown above — tell me 'continue' and I'll keep going."
    )
    task_store.finish(task_id, result=answer)
    memory.log_task(task_id, log_message, answer, "stopped")
