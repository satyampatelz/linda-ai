"""SQLite memory for Linda.

Four simple tables, stored in data/satyam.db (git-ignored):
  * memories      — key/value facts the user told the agent ("my GitHub username is ...")
  * tasks         — history of every task the agent ran, with its result and status
  * conversations — separate chats (side chats), each with its own transcript
  * messages      — the chat transcript (user messages + agent replies), so the
    chat survives closing and reopening the app (v0.9). Capped at the
    newest 200 messages per conversation — old ones are pruned automatically.
"""
import re
import sqlite3
import threading
from datetime import datetime, timezone

from .config import settings

DB_PATH = settings.data_dir / "satyam.db"

# The chat transcript never grows past this — the desktop icon reopens
# "the same chat", not a year's worth of it.
MAX_CHAT_MESSAGES = 200
_INIT_LOCK = threading.RLock()
_MAX_SQLITE_INT = 2**63 - 1
_OTP_RE = re.compile(
    r"(?i)(?:otp|code|verification|ओटीपी)[^0-9]{0,20}"
    r"(\d(?:[ -]?\d){3,7})(?![ -]?\d)|^\s*(\d(?:[ -]?\d){3,7})"
    r"(?![ -]?\d)")


def _redact_otp_text(text):
    if not isinstance(text, str) or not text:
        return text
    return _OTP_RE.sub(
        lambda m: m.group(0).replace(m.group(1) or m.group(2), "••••••"),
        text)


def _conn():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db():
    # Every public helper calls this, often from several threads at
    # once (API + agent + messaging). Serialize the schema/migration
    # work so concurrent first calls cannot race an ALTER TABLE, and
    # create the data folder if a fresh install has not made it yet.
    with _INIT_LOCK:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _init_db_locked()


def _init_db_locked():
    with _conn() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS memories (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL,
                   updated_at TEXT NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS tasks (
                   id TEXT PRIMARY KEY,
                   task TEXT NOT NULL,
                   result TEXT,
                   status TEXT NOT NULL,
                   created_at TEXT NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS bookmarks (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT NOT NULL,
                   url TEXT NOT NULL UNIQUE,
                   created_at TEXT NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS conversations (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT NOT NULL DEFAULT 'New chat',
                   created_at TEXT NOT NULL,
                   updated_at TEXT NOT NULL)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS messages (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   role TEXT NOT NULL,
                   text TEXT NOT NULL,
                   created_at TEXT NOT NULL,
                   conversation_id INTEGER)"""
        )
        # Migration for databases created before conversations existed:
        # add the column if missing, then group any orphan messages
        # into a single conversation so no history is lost.
        cols = [r[1] for r in conn.execute("PRAGMA table_info(messages)")]
        if "conversation_id" not in cols:
            conn.execute(
                "ALTER TABLE messages ADD COLUMN conversation_id INTEGER")
        orphans = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id IS NULL"
        ).fetchone()[0]
        if orphans:
            first = conn.execute(
                """SELECT text FROM messages
                   WHERE conversation_id IS NULL AND role = 'user'
                   ORDER BY id ASC LIMIT 1"""
            ).fetchone()
            title = _title_from(first[0]) if first else "Chat"
            cur = conn.execute(
                """INSERT INTO conversations(title, created_at, updated_at)
                   VALUES(?,?,?)""",
                (title, _now(), _now()),
            )
            conn.execute(
                "UPDATE messages SET conversation_id = ? "
                "WHERE conversation_id IS NULL",
                (cur.lastrowid,),
            )
        # Migration for databases created before pinning existed:
        # add the column if missing (0 = unpinned).
        conv_cols = [r[1] for r in conn.execute(
            "PRAGMA table_info(conversations)")]
        if "pinned" not in conv_cols:
            conn.execute(
                "ALTER TABLE conversations "
                "ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")


def _title_from(text: str) -> str:
    """A short chat title from the first user message (one line)."""
    title = " ".join((text or "").split())[:40].strip()
    return title or "New chat"


def _now():
    return datetime.now(timezone.utc).isoformat()


def remember(key: str, value: str):
    """Save a fact. Overwrites the same key."""
    value = _redact_otp_text(value)
    init_db()
    with _conn() as conn:
        conn.execute(
            """INSERT INTO memories(key, value, updated_at) VALUES(?,?,?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value,
               updated_at=excluded.updated_at""",
            (key, value, _now()),
        )


def recall(key: str):
    """Return a saved fact, or None."""
    init_db()
    with _conn() as conn:
        row = conn.execute(
            "SELECT value FROM memories WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None


def list_memories():
    """All saved facts, newest first. Returns a list of (key, value)."""
    init_db()
    with _conn() as conn:
        return [
            (r["key"], r["value"])
            for r in conn.execute(
                "SELECT key, value FROM memories ORDER BY updated_at DESC"
            )
        ]


def list_memories_detailed():
    """All saved facts with their last-updated time, newest first —
    what the Settings "What Linda remembers about you" list shows.
    Returns [{"key", "value", "updated_at"}]."""
    init_db()
    with _conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT key, value, updated_at FROM memories "
                "ORDER BY updated_at DESC"
            )
        ]


def delete_memory(key: str) -> bool:
    """Forget one saved fact. False when the key doesn't exist."""
    init_db()
    with _conn() as conn:
        cur = conn.execute("DELETE FROM memories WHERE key = ?", (key,))
        return cur.rowcount > 0


def log_task(task_id: str, task: str, result: str, status: str):
    """Record a finished task (status: done / error / stopped)."""
    init_db()
    with _conn() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO tasks(id, task, result, status, created_at)
               VALUES(?,?,?,?,?)""",
            (task_id, task, result or "", status, _now()),
        )


def recent_tasks(limit: int = 10):
    """Most recent tasks, newest first."""
    init_db()
    with _conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            )
        ]


# ---------------------------------------------------------------------------
# Browser bookmarks — pages the user saved from the browser panel.
# Stored in the same SQLite file (git-ignored), so they survive
# restarts and are never committed anywhere.
# ---------------------------------------------------------------------------
def list_bookmarks():
    """All bookmarks, newest first."""
    init_db()
    with _conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT id, title, url, created_at FROM bookmarks "
                "ORDER BY created_at DESC, id DESC"
            )
        ]


def add_bookmark(url: str, title: str = ""):
    """Save a bookmark. The URL is unique — saving the same URL again
    just updates its title. Returns the bookmark row."""
    init_db()
    url = (url or "").strip()
    title = (title or "").strip()[:200] or url
    with _conn() as conn:
        conn.execute(
            """INSERT INTO bookmarks(title, url, created_at) VALUES(?,?,?)
               ON CONFLICT(url) DO UPDATE SET title=excluded.title""",
            (title, url, _now()),
        )
        row = conn.execute(
            "SELECT id, title, url, created_at FROM bookmarks WHERE url = ?",
            (url,),
        ).fetchone()
        return dict(row)


def delete_bookmark(bookmark_id: int) -> bool:
    """Delete one bookmark. False when the id doesn't exist."""
    if not isinstance(bookmark_id, int) or isinstance(bookmark_id, bool) \
            or bookmark_id > _MAX_SQLITE_INT:
        return False
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            "DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
        return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Backup / restore — one JSON file with everything Linda remembers:
# every chat + its transcript, saved facts, and the task history.
# No secrets ever: .env, API keys and messaging tokens are NOT in here.
# ---------------------------------------------------------------------------
BACKUP_VERSION = 1


def export_data():
    """The full backup as a plain dict (JSON-safe)."""
    init_db()
    with _conn() as conn:
        conversations = []
        for conv in conn.execute(
            "SELECT id, title, pinned, created_at, updated_at "
            "FROM conversations ORDER BY id ASC"
        ):
            messages = [
                dict(m)
                for m in conn.execute(
                    "SELECT role, text, created_at FROM messages "
                    "WHERE conversation_id = ? ORDER BY id ASC",
                    (conv["id"],),
                )
            ]
            conversations.append({
                "id": conv["id"],
                "title": conv["title"],
                "pinned": bool(conv["pinned"]),
                "created_at": conv["created_at"],
                "updated_at": conv["updated_at"],
                "messages": messages,
            })
        memories = [
            {"key": r["key"], "value": r["value"]}
            for r in conn.execute("SELECT key, value FROM memories")
        ]
        tasks = [
            dict(r)
            for r in conn.execute("SELECT * FROM tasks ORDER BY created_at ASC")
        ]
    return {
        "app": "linda",
        "version": BACKUP_VERSION,
        "exported_at": _now(),
        "conversations": conversations,
        "memories": memories,
        "tasks": tasks,
    }


def _validate_backup(backup):
    """Strict shape check — a bad file is rejected before anything is
    written. Returns (conversations, memories, tasks) or raises
    ValueError with a plain-English reason."""
    if not isinstance(backup, dict):
        raise ValueError("The backup file is not a Linda backup.")
    if backup.get("app") != "linda" or backup.get("version") != BACKUP_VERSION:
        raise ValueError("This file is not a Linda backup (wrong app or version).")
    conversations = backup.get("conversations")
    memories = backup.get("memories", [])
    tasks = backup.get("tasks", [])
    if not isinstance(conversations, list):
        raise ValueError("The backup file is damaged — no chats in it.")
    if not isinstance(memories, list) or not isinstance(tasks, list):
        raise ValueError("The backup file is damaged.")
    if len(conversations) > 10000 or len(memories) > 10000 or len(tasks) > 50000:
        raise ValueError("The backup file is too large to restore safely.")
    def text_ok(value, maximum, required=False):
        if value is None:
            return not required
        return isinstance(value, str) and len(value) <= maximum

    seen_ids = set()
    total_messages = 0
    for conv in conversations:
        if not isinstance(conv, dict) or not isinstance(
                conv.get("messages"), list):
            raise ValueError("The backup file is damaged — a chat is incomplete.")
        conv_id = conv.get("id")
        if conv_id is not None:
            if (not isinstance(conv_id, int) or isinstance(conv_id, bool)
                    or conv_id <= 0 or conv_id > _MAX_SQLITE_INT or conv_id in seen_ids):
                raise ValueError(
                    "The backup file is damaged — a chat id is invalid.")
            seen_ids.add(conv_id)
        if not text_ok(conv.get("title"), 500):
            raise ValueError("The backup file is damaged — a chat title is invalid.")
        if conv.get("pinned") not in (None, True, False, 0, 1):
            raise ValueError("The backup file is damaged — a chat is incomplete.")
        if not (text_ok(conv.get("created_at"), 64)
                and text_ok(conv.get("updated_at"), 64)):
            raise ValueError("The backup file is damaged — a chat date is invalid.")
        total_messages += len(conv["messages"])
        if total_messages > 200000:
            raise ValueError("The backup file is too large to restore safely.")
        for msg in conv["messages"]:
            if (not isinstance(msg, dict)
                    or msg.get("role") not in ("user", "agent")
                    or not text_ok(msg.get("text"), 100000, required=True)
                    or not text_ok(msg.get("created_at"), 64)):
                raise ValueError(
                    "The backup file is damaged — a message is incomplete.")
    seen_memory_keys = set()
    for mem in memories:
        if isinstance(mem, dict) and isinstance(mem.get("key"), str):
            if mem["key"] in seen_memory_keys:
                raise ValueError(
                    "The backup file is damaged — a saved fact is duplicated.")
            seen_memory_keys.add(mem["key"])
        if (not isinstance(mem, dict)
                or not text_ok(mem.get("key"), 64, required=True)
                or not mem["key"].strip()
                or not text_ok(mem.get("value"), 10000, required=True)):
            raise ValueError(
                "The backup file is damaged — a saved fact is incomplete.")
    seen_task_ids = set()
    for task in tasks:
        if isinstance(task, dict) and isinstance(task.get("id"), str):
            if task["id"] in seen_task_ids:
                raise ValueError(
                    "The backup file is damaged — a task record is duplicated.")
            seen_task_ids.add(task["id"])
        if (not isinstance(task, dict)
                or not text_ok(task.get("id"), 128, required=True)
                or not task["id"].strip()
                or not text_ok(task.get("task"), 10000)
                or not text_ok(task.get("result"), 100000)
                or task.get("status") not in (
                    None, "done", "error", "stopped", "running",
                    "waiting_approval")
                or not text_ok(task.get("created_at"), 64)):
            raise ValueError(
                "The backup file is damaged — a task record is incomplete.")
    return conversations, memories, tasks


def restore_data(backup, mode: str):
    """Import a validated backup. mode "merge" (default) adds the
    backup's chats as NEW chats alongside the current ones (a title
    clash gets " (restored)" appended) and upserts facts/tasks — nothing
    current is ever deleted. mode "replace" wipes every chat, task and
    saved fact first, then restores the backup with its original ids;
    the caller must have confirmed this explicitly. Returns counts
    {"conversations": n, "messages": n, "memories": n, "tasks": n}."""
    conversations, memories, tasks = _validate_backup(backup)
    if mode not in ("merge", "replace"):
        raise ValueError("mode must be 'merge' or 'replace'.")
    init_db()
    counts = {"conversations": 0, "messages": 0, "memories": 0, "tasks": 0}
    with _conn() as conn:
        if mode == "replace":
            conn.execute("DELETE FROM messages")
            conn.execute("DELETE FROM conversations")
            conn.execute("DELETE FROM tasks")
            conn.execute("DELETE FROM memories")
            conn.execute("DELETE FROM bookmarks")
        for conv in conversations:
            title = (conv.get("title") or "New chat").strip()[:80] or "New chat"
            if mode == "merge":
                base_title = title
                suffix = ""
                number = 1
                while conn.execute(
                        "SELECT COUNT(*) FROM conversations WHERE title = ?",
                        (title,)).fetchone()[0]:
                    suffix = " (restored)" if number == 1 else \
                        f" (restored {number})"
                    title = base_title[:80 - len(suffix)] + suffix
                    number += 1
                cur = conn.execute(
                    """INSERT INTO conversations(title, pinned, created_at,
                           updated_at) VALUES(?,?,?,?)""",
                    (title, 1 if conv.get("pinned") else 0,
                     conv.get("created_at") or _now(),
                     conv.get("updated_at") or _now()),
                )
                cid = cur.lastrowid
            else:
                cid = conv.get("id")
                conn.execute(
                    """INSERT INTO conversations(id, title, pinned,
                           created_at, updated_at) VALUES(?,?,?,?,?)""",
                    (cid, title, 1 if conv.get("pinned") else 0,
                     conv.get("created_at") or _now(),
                     conv.get("updated_at") or _now()),
                )
            counts["conversations"] += 1
            kept = conv["messages"][-MAX_CHAT_MESSAGES:]
            for msg in kept:
                conn.execute(
                    """INSERT INTO messages(role, text, created_at,
                           conversation_id) VALUES(?,?,?,?)""",
                    (msg["role"], _redact_otp_text(msg.get("text") or ""),
                     msg.get("created_at") or _now(), cid),
                )
                counts["messages"] += 1
        for mem in memories:
            if isinstance(mem, dict) and mem.get("key"):
                conn.execute(
                    """INSERT INTO memories(key, value, updated_at)
                       VALUES(?,?,?)
                       ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                       updated_at=excluded.updated_at""",
                    (mem["key"], _redact_otp_text(mem.get("value") or ""), _now()),
                )
                counts["memories"] += 1
        for task in tasks:
            if isinstance(task, dict) and task.get("id"):
                conn.execute(
                    """INSERT OR REPLACE INTO tasks(id, task, result, status,
                           created_at) VALUES(?,?,?,?,?)""",
                    (task["id"], _redact_otp_text(task.get("task") or ""),
                     _redact_otp_text(task.get("result") or ""),
                     task.get("status") if task.get("status") in
                     ("done", "error", "stopped") else "stopped",
                     task.get("created_at") or _now()),
                )
                counts["tasks"] += 1
    return counts


# ---------------------------------------------------------------------------
# Conversations (side chats) — separate chats, each with its own transcript.
# ---------------------------------------------------------------------------
def create_conversation(title: str = "New chat") -> int:
    """Start a new conversation. Returns its id."""
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            """INSERT INTO conversations(title, created_at, updated_at)
               VALUES(?,?,?)""",
            (title or "New chat", _now(), _now()),
        )
        return cur.lastrowid


def list_conversations():
    """All conversations, pinned first then most recently active,
    with message counts. "pinned" is a real bool per row."""
    init_db()
    with _conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """SELECT c.id, c.title, c.created_at, c.updated_at,
                          c.pinned AS pinned,
                          COUNT(m.id) AS message_count
                   FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id = c.id
                   GROUP BY c.id
                   ORDER BY c.pinned DESC, c.updated_at DESC, c.id DESC"""
            )
        ]
    for row in rows:
        row["pinned"] = bool(row["pinned"])
    return rows


def search_conversations(query: str):
    """Conversations whose title or any message matches the query
    (case-insensitive substring), most recently active first, with
    message counts — same shape as list_conversations. An empty
    query returns every conversation."""
    q = (query or "").strip()
    if not q:
        return list_conversations()
    # Escape LIKE wildcards so % and _ in the query match literally.
    like = ("%" + q.replace("\\", "\\\\")
            .replace("%", "\\%").replace("_", "\\_") + "%")
    init_db()
    with _conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """SELECT c.id, c.title, c.created_at, c.updated_at,
                          c.pinned AS pinned,
                          COUNT(m.id) AS message_count
                   FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id = c.id
                   WHERE c.title LIKE ? ESCAPE '\\'
                      OR EXISTS (SELECT 1 FROM messages mm
                                 WHERE mm.conversation_id = c.id
                                   AND mm.text LIKE ? ESCAPE '\\')
                   GROUP BY c.id
                   ORDER BY c.pinned DESC, c.updated_at DESC, c.id DESC""",
                (like, like),
            )
        ]
    for row in rows:
        row["pinned"] = bool(row["pinned"])
    return rows


def get_conversation(conversation_id: int):
    """One conversation row as a dict, or None."""
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool) or conversation_id > _MAX_SQLITE_INT:
        return None
    init_db()
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, title, created_at, updated_at FROM conversations "
            "WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        return dict(row) if row else None


def rename_conversation(conversation_id: int, title: str) -> bool:
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool) or conversation_id > _MAX_SQLITE_INT:
        return False
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            ((title or "New chat").strip()[:80] or "New chat",
             _now(), conversation_id),
        )
        return cur.rowcount > 0


def set_conversation_pinned(conversation_id: int, pinned: bool) -> bool:
    """Pin or unpin a conversation. False when the id doesn't exist."""
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool) or conversation_id > _MAX_SQLITE_INT:
        return False
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            "UPDATE conversations SET pinned = ?, updated_at = ? "
            "WHERE id = ?",
            (1 if pinned else 0, _now(), conversation_id),
        )
        return cur.rowcount > 0


def truncate_conversation(conversation_id: int, keep: int):
    """Delete all messages after the first `keep` messages of one
    conversation (ordered by message id, oldest first). Returns
    (kept, deleted). A conversation with no messages returns (0, 0)
    — the endpoint checks the conversation exists first, so an
    unknown id never reaches here as a success."""
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool) or conversation_id > _MAX_SQLITE_INT:
        return None
    init_db()
    keep = max(0, int(keep))
    with _conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()[0]
        kept = min(keep, total)
        if kept >= total:
            return (kept, 0)
        cur = conn.execute(
            """DELETE FROM messages WHERE conversation_id = ? AND id NOT IN (
                   SELECT id FROM messages WHERE conversation_id = ?
                   ORDER BY id ASC LIMIT ?)""",
            (conversation_id, conversation_id, kept),
        )
        return (kept, cur.rowcount)


def delete_conversation(conversation_id: int) -> bool:
    """Delete a conversation and all its messages."""
    if not isinstance(conversation_id, int) or isinstance(conversation_id, bool) or conversation_id > _MAX_SQLITE_INT:
        return False
    init_db()
    with _conn() as conn:
        conn.execute(
            "DELETE FROM messages WHERE conversation_id = ?",
            (conversation_id,),
        )
        cur = conn.execute(
            "DELETE FROM conversations WHERE id = ?", (conversation_id,)
        )
        return cur.rowcount > 0


def resolve_conversation(conversation_id=None) -> int:
    """Return a valid conversation id to use.

    A given id is used as-is if it exists. Otherwise the most recently
    active conversation is used, creating one if there are none yet —
    so older clients that don't know about conversations keep working
    on "the current chat".
    """
    init_db()
    if conversation_id is not None:
        try:
            cid = int(conversation_id)
        except (TypeError, ValueError):
            cid = None
        if cid is not None and get_conversation(cid):
            return cid
    # list_conversations() is pinned-first for display; the fallback
    # current chat must be the most recently active one, pinned or not.
    with _conn() as conn:
        row = conn.execute(
            "SELECT id FROM conversations "
            "ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
    if row:
        return row["id"]
    return create_conversation()


def log_message(role: str, text: str, conversation_id=None):
    """Save one chat message (role: "user" or "agent") to the transcript.

    Callers MUST redact one-time codes before calling (agent.redact_otp_text)
    — an SMS OTP the user typed in chat is never persisted. Only the
    messages the user actually sees are saved: user messages + the agent's
    final reply. Tool internals and step logs are never chat messages.
    Oldest messages past MAX_CHAT_MESSAGES are pruned on every insert
    (per conversation), so the table stays small forever. The first user
    message in a chat also becomes its title (unless renamed already)."""
    init_db()
    if conversation_id is not None and not get_conversation(conversation_id):
        return None
    cid = resolve_conversation(conversation_id)
    text = _redact_otp_text(text or "")
    with _conn() as conn:
        conn.execute(
            "INSERT INTO messages(role, text, created_at, conversation_id) "
            "VALUES(?,?,?,?)",
            (role, text or "", _now(), cid),
        )
        conn.execute(
            """DELETE FROM messages WHERE conversation_id = ? AND id NOT IN (
                   SELECT id FROM messages WHERE conversation_id = ?
                   ORDER BY id DESC LIMIT ?)""",
            (cid, cid, MAX_CHAT_MESSAGES),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (_now(), cid),
        )
        if role == "user":
            row = conn.execute(
                "SELECT title FROM conversations WHERE id = ?", (cid,)
            ).fetchone()
            if row and row["title"] == "New chat":
                conn.execute(
                    "UPDATE conversations SET title = ? WHERE id = ?",
                    (_title_from(text), cid),
                )
    return cid


def recent_messages(conversation_id=None, limit: int = MAX_CHAT_MESSAGES):
    """One conversation's transcript, OLDEST first (chat order), newest
    `limit` messages. With no conversation_id, the most recently active
    conversation is used. Returns {"role", "text", "created_at"} dicts."""
    init_db()
    if conversation_id is not None and not get_conversation(conversation_id):
        return None
    cid = resolve_conversation(conversation_id)
    text = _redact_otp_text(text or "")
    with _conn() as conn:
        rows = conn.execute(
            """SELECT role, text, created_at FROM messages
               WHERE conversation_id = ?
               ORDER BY id DESC LIMIT ?""",
            (cid, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
