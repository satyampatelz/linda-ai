"""SQLite memory for Linda.

Four simple tables, stored in data/satyam.db (git-ignored):
  * memories      — key/value facts the user told the agent ("my GitHub username is ...")
  * tasks         — history of every task the agent ran, with its result and status
  * conversations — separate chats (side chats), each with its own transcript
  * messages      — the chat transcript (user messages + agent replies), so the
    chat survives closing and reopening the app (v0.9). Capped at the
    newest 200 messages per conversation — old ones are pruned automatically.
"""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from .config import settings

DB_PATH = settings.data_dir / "satyam.db"

# The chat transcript never grows past this — the desktop icon reopens
# "the same chat", not a year's worth of it.
MAX_CHAT_MESSAGES = 200


def _conn():
    # timeout/busy_timeout: the agent thread, request threads and
    # webhook threads all write here; a writer must wait for a lock
    # instead of failing instantly with "database is locked".
    # The data dir is re-created if it vanished while the server runs
    # (deleted folder, moved home dir) — otherwise every memory call
    # would fail until a restart.
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


# init_db() used to re-run every CREATE/PRAGMA/orphan-check on EVERY
# memory operation. Cache per database path (tests point DB_PATH at
# fresh temp files); the exists() check keeps self-healing if the
# file is deleted while the server runs.
_INITIALISED = set()
# Serialises init: without it, two threads starting on an old-schema DB
# both ran the migrations at once and the second ALTER TABLE died with
# "duplicate column name" — a startup crash that only showed up when
# the agent thread and a request thread raced on first use.
_INIT_LOCK = threading.Lock()


def init_db():
    key = str(DB_PATH)
    if key in _INITIALISED and DB_PATH.exists():
        return
    with _INIT_LOCK:
        if key in _INITIALISED and DB_PATH.exists():
            return
        _init_db_locked(key)


def _init_db_locked(key):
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


        # Indexes for the hot lookups (transcript per chat, task
        # history, memory list) so they stay fast as history grows.
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conv "
            "ON messages(conversation_id, id)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_created "
            "ON tasks(created_at DESC)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_updated "
            "ON memories(updated_at DESC)")
    _INITIALISED.add(key)


def _title_from(text: str) -> str:
    """A short chat title from the first user message (one line)."""
    title = " ".join((text or "").split())[:40].strip()
    return title or "New chat"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _normalise_key(key) -> str:
    """The one key normalisation every memory path shares. remember()
    used to strip+truncate to 64 chars while recall()/delete_memory()
    only stripped, so a fact saved under a >64-char key could never be
    recalled or deleted by that same key (and a backup restore stored
    keys unstripped, so "  city  " and "city" became two facts)."""
    return str(key or "").strip()[:64]


def remember(key: str, value: str):
    """Save a fact. Overwrites the same key. Key/value are capped to
    the same limits Settings enforces, whoever the caller is."""
    key = _normalise_key(key)
    value = str(value or "").strip()[:500]
    if not key or not value:
        raise ValueError("A fact needs both a name and a value.")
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
    key = _normalise_key(key)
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
    key = _normalise_key(key)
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
            (task_id, str(task or "")[:2000], str(result or "")[:10000],
             str(status or "done")[:32], _now()),
        )
        # Keep the newest 5000 tasks — Activity never needs more, and
        # the table (and every backup) stays bounded forever.
        conn.execute(
            """DELETE FROM tasks WHERE id IN (
                   SELECT id FROM tasks ORDER BY created_at DESC, id DESC
                   LIMIT -1 OFFSET 5000)""")


def mark_interrupted_tasks() -> int:
    """Mark tasks that were still "running" when the server last stopped
    as "interrupted". A task is logged as "running" the moment it is
    created (see agent.TaskStore.create), so a server kill/restart
    mid-task used to leave NO trace of it at all — not even in the
    task history. Now the history honestly shows it never finished.
    Runs at startup, when no task of THIS process can be running yet,
    so every "running" row is an orphan from a previous process.
    Returns how many were marked."""
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            """UPDATE tasks SET status = 'interrupted', result = ?
               WHERE status = 'running'""",
            ("The server stopped while this task was running — "
             "it did not finish.",))
        return cur.rowcount


def recent_tasks(limit: int = 10):
    """Most recent tasks, newest first."""
    try:
        limit = max(1, min(500, int(limit)))
    except (TypeError, ValueError):
        limit = 10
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


def iter_export_json():
    """Yield the backup JSON document in small chunks, reading from
    SQLite row by row — memory stays flat however large the history
    is. The old export_data() built the whole backup as one dict and
    FastAPI serialised a second full copy, so a long history (hundreds
    of chats x 200 messages, 5000 tasks) could eat hundreds of MB of
    RAM on export. The /backup/export endpoint streams this; the
    chunks concatenate to exactly the document export_data() returns.
    """
    init_db()
    yield '{"app": "linda", "version": %d, "exported_at": %s, "conversations": [' % (
        BACKUP_VERSION, json.dumps(_now()))
    with _conn() as conn:
        # Both cursors iterate lazily — one row in memory at a time.
        # (Two live cursors on one connection are fine here: nothing
        # commits mid-stream, so the outer iteration is never reset by
        # the inner queries.)
        first_conv = True
        for conv in conn.execute(
            "SELECT id, title, pinned, created_at, updated_at "
            "FROM conversations ORDER BY id ASC"
        ):
            yield "," if not first_conv else ""
            first_conv = False
            yield ('{"id": %d, "title": %s, "pinned": %s, '
                   '"created_at": %s, "updated_at": %s, "messages": ['
                   % (conv["id"], json.dumps(conv["title"]),
                      "true" if conv["pinned"] else "false",
                      json.dumps(conv["created_at"]),
                      json.dumps(conv["updated_at"])))
            # The cursor iterates lazily — one message row in memory
            # at a time, never the whole transcript.
            first_msg = True
            for msg in conn.execute(
                "SELECT role, text, created_at FROM messages "
                "WHERE conversation_id = ? ORDER BY id ASC",
                (conv["id"],),
            ):
                yield "," if not first_msg else ""
                first_msg = False
                yield json.dumps(
                    {"role": msg["role"], "text": msg["text"],
                     "created_at": msg["created_at"]},
                    ensure_ascii=False)
            yield "]}"
        yield '], "memories": ['
        first_mem = True
        for row in conn.execute("SELECT key, value FROM memories"):
            yield "," if not first_mem else ""
            first_mem = False
            yield json.dumps({"key": row["key"], "value": row["value"]},
                             ensure_ascii=False)
        yield '], "tasks": ['
        first_task = True
        for row in conn.execute(
                "SELECT * FROM tasks ORDER BY created_at ASC"):
            yield "," if not first_task else ""
            first_task = False
            yield json.dumps(dict(row), ensure_ascii=False)
        yield "]}"


def export_data():
    """The full backup as a plain dict (JSON-safe). Prefer the
    streaming endpoint (iter_export_json) for large histories — this
    joins the whole document into memory, exactly like the old
    implementation did."""
    return json.loads("".join(iter_export_json()))


def _validate_backup(backup):
    """Strict shape check — a bad file is rejected before anything is
    written. Returns (conversations, memories, tasks) or raises
    ValueError with a plain-English reason.

    Every field type and size is checked: a hand-edited or corrupted
    backup (numeric title, duplicate chat ids, a megabyte-long fact)
    must be a clean 400, never a 500 halfway through the restore.

    The size caps must accept anything export can produce, or a backup
    Linda itself wrote would fail to restore: export is unbounded in
    chats and saved facts (only messages-per-chat and tasks are
    pruned), so the caps are 10,000 chats / 10,000 facts / 10,000 tasks
    and 500,000 messages in total — the 25 MB request-body cap bounds
    what can actually arrive, so these caps bound the restore work
    without rejecting a real, large history. A file over a cap is a
    clear "too large", never "damaged"."""
    def bad():
        raise ValueError("The backup file is damaged.")

    def too_large(what):
        raise ValueError(
            f"The backup file is too large — it has more than {what}.")

    def opt_str(value, cap):
        return value is None or (isinstance(value, str) and len(value) <= cap)

    if not isinstance(backup, dict):
        raise ValueError("The backup file is not a Linda backup.")
    if backup.get("app") != "linda" or backup.get("version") != BACKUP_VERSION:
        raise ValueError("This file is not a Linda backup (wrong app or version).")
    conversations = backup.get("conversations")
    memories = backup.get("memories", [])
    tasks = backup.get("tasks", [])
    if not isinstance(conversations, list):
        raise ValueError("The backup file is damaged — no chats in it.")
    if len(conversations) > 10000:
        too_large("10,000 chats")
    if not isinstance(memories, list) or len(memories) > 10000:
        if isinstance(memories, list) and len(memories) > 10000:
            too_large("10,000 saved facts")
        bad()
    if not isinstance(tasks, list) or len(tasks) > 10000:
        if isinstance(tasks, list) and len(tasks) > 10000:
            too_large("10,000 tasks")
        bad()
    total_messages = 0
    seen_ids = set()
    for conv in conversations:
        if not isinstance(conv, dict) or not isinstance(
                conv.get("messages"), list):
            raise ValueError("The backup file is damaged — a chat is incomplete.")
        if len(conv["messages"]) > 10000:
            raise ValueError(
                "The backup file is too large — a chat has more than "
                "10,000 messages.")
        total_messages += len(conv["messages"])
        if total_messages > 500000:
            too_large("500,000 messages in total")
        if not opt_str(conv.get("title"), 500):
            bad()
        if conv.get("pinned") not in (None, True, False, 0, 1):
            bad()
        if not opt_str(conv.get("created_at"), 64) or not opt_str(
                conv.get("updated_at"), 64):
            bad()
        cid = conv.get("id")
        if cid is not None:
            if not _id_in_range(cid):
                bad()
            if cid in seen_ids:
                bad()  # duplicate ids would crash a replace restore
            seen_ids.add(cid)
        for msg in conv["messages"]:
            if not isinstance(msg, dict) or msg.get("role") not in (
                    "user", "agent"):
                raise ValueError(
                    "The backup file is damaged — a message is incomplete.")
            if not opt_str(msg.get("text"), 100000) or not opt_str(
                    msg.get("created_at"), 64):
                bad()
    for mem in memories:
        if not isinstance(mem, dict):
            bad()
        if not isinstance(mem.get("key"), str) or not (
                1 <= len(mem["key"].strip()) <= 64):
            bad()
        # remember() never saves an empty fact, so an empty/missing
        # value is a damaged backup — it used to restore as a blank
        # fact in Settings that no save path could have created.
        if not isinstance(mem.get("value"), str) or not (
                1 <= len(mem["value"].strip()) <= 10000):
            bad()
    seen_task_ids = set()
    for task in tasks:
        if not isinstance(task, dict):
            bad()
        tid = task.get("id")
        if not isinstance(tid, str) or not (1 <= len(tid) <= 128):
            bad()
        if tid in seen_task_ids:
            bad()
        seen_task_ids.add(tid)
        if not opt_str(task.get("task"), 100000) or not opt_str(
                task.get("result"), 100000) or not opt_str(
                task.get("status"), 32) or not opt_str(
                task.get("created_at"), 64):
            bad()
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
        for conv in conversations:
            title = (conv.get("title") or "New chat").strip()[:80] or "New chat"
            if mode == "merge":
                clash = conn.execute(
                    "SELECT COUNT(*) FROM conversations WHERE title = ?",
                    (title,),
                ).fetchone()[0]
                if clash:
                    title = (title[:68] + " (restored)") if len(title) > 68 \
                        else title + " (restored)"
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
                cur = conn.execute(
                    """INSERT INTO conversations(id, title, pinned,
                           created_at, updated_at) VALUES(?,?,?,?,?)""",
                    (cid, title, 1 if conv.get("pinned") else 0,
                     conv.get("created_at") or _now(),
                     conv.get("updated_at") or _now()),
                )
                if cid is None:
                    # A backup chat without an id gets a fresh one from
                    # SQLite — but the messages below must use THAT id,
                    # not None, or they land as orphans (conversation_id
                    # NULL) detached from their chat.
                    cid = cur.lastrowid
            counts["conversations"] += 1
            kept = conv["messages"][-MAX_CHAT_MESSAGES:]
            for msg in kept:
                conn.execute(
                    """INSERT INTO messages(role, text, created_at,
                           conversation_id) VALUES(?,?,?,?)""",
                    # Same cap log_message enforces — a hand-edited
                    # backup must not re-bloat the DB past it.
                    (msg["role"],
                     (msg.get("text") or "")[:MAX_SAVED_MESSAGE_CHARS],
                     msg.get("created_at") or _now(), cid),
                )
                counts["messages"] += 1
        seen_fact_keys = set()
        for mem in memories:
            if isinstance(mem, dict) and mem.get("key"):
                # Same normalisation as remember(): an unstripped key
                # ("  city  ") used to land as a second fact next to
                # "city", unreachable by recall("city").
                fact_key = _normalise_key(mem["key"])
                conn.execute(
                    """INSERT INTO memories(key, value, updated_at)
                       VALUES(?,?,?)
                       ON CONFLICT(key) DO UPDATE SET value=excluded.value,
                       updated_at=excluded.updated_at""",
                    # remember() strips and caps values at 500 — restore too.
                    (fact_key,
                     (mem.get("value") or "").strip()[:500], _now()),
                )
                if fact_key not in seen_fact_keys:
                    seen_fact_keys.add(fact_key)
                    counts["memories"] += 1
        for task in tasks:
            if isinstance(task, dict) and task.get("id"):
                # A backup exported while a task was running carries
                # status "running" — restoring it verbatim left a
                # phantom live task in the history until the next
                # restart (mark_interrupted_tasks only runs at
                # startup). No restored task is running in THIS
                # process, so any non-terminal/unknown status is
                # honestly "interrupted", not a rejection: the backup
                # itself is one Linda legitimately wrote.
                status = str(task.get("status") or "done").strip().lower()
                result = (task.get("result") or "")[:10000]
                if status not in ("done", "error", "stopped",
                                  "interrupted"):
                    status = "interrupted"
                    if not result:
                        result = ("This task was still running when "
                                  "the backup was made — it did not "
                                  "finish.")
                conn.execute(
                    """INSERT OR REPLACE INTO tasks(id, task, result, status,
                           created_at) VALUES(?,?,?,?,?)""",
                    # log_task caps task/result at 2000/10000.
                    (task["id"], (task.get("task") or "")[:2000],
                     result, status,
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
            (str(title or "New chat").strip()[:80] or "New chat",
             _now(), _now()),
        )
        return cur.lastrowid


def list_conversations():
    """All conversations, most recently active first, with message
    counts. (The legacy pinned column is kept for old backups; the
    pin feature itself was removed from the UI, so it no longer
    affects ordering.)"""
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
                   ORDER BY c.updated_at DESC, c.id DESC"""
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
    # SQLite LIKE folds case for ASCII only, so "CAFÉ" never matched
    # "café" despite the case-insensitive promise. Compare with
    # Python casefold() (also ß -> ss) via instr(); % and _ in the
    # query then match literally, as they did with escaped LIKE.
    folded = q.casefold()
    init_db()
    with _conn() as conn:
        conn.create_function(
            "py_casefold", 1, lambda s: str(s or "").casefold())
        rows = [
            dict(r)
            for r in conn.execute(
                """SELECT c.id, c.title, c.created_at, c.updated_at,
                          c.pinned AS pinned,
                          COUNT(m.id) AS message_count
                   FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id = c.id
                   WHERE instr(py_casefold(c.title), ?) > 0
                      OR EXISTS (SELECT 1 FROM messages mm
                                 WHERE mm.conversation_id = c.id
                                   AND instr(py_casefold(mm.text), ?) > 0)
                   GROUP BY c.id
                   ORDER BY c.updated_at DESC, c.id DESC""",
                (folded, folded),
            )
        ]
    for row in rows:
        row["pinned"] = bool(row["pinned"])
    return rows


_MAX_SQLITE_ID = 2 ** 63 - 1


def _id_in_range(value) -> bool:
    """SQLite INTEGER is signed 64-bit; a bigger Python int raises
    OverflowError at bind time (a 500 for a merely-invalid id)."""
    return (isinstance(value, int) and not isinstance(value, bool)
            and 1 <= value <= _MAX_SQLITE_ID)


def get_conversation(conversation_id: int):
    """One conversation row as a dict, or None."""
    if not _id_in_range(conversation_id):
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
    if not _id_in_range(conversation_id):
        return False
    init_db()
    with _conn() as conn:
        cur = conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (str(title or "New chat").strip()[:80] or "New chat",
             _now(), conversation_id),
        )
        return cur.rowcount > 0


def set_conversation_pinned(conversation_id: int, pinned: bool) -> bool:
    """Pin or unpin a conversation. False when the id doesn't exist."""
    if not _id_in_range(conversation_id):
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
    if not _id_in_range(conversation_id):
        return (0, 0)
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
    if not _id_in_range(conversation_id):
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

    With NO id (None), the most recently active conversation is
    used, creating one if there are none yet — so older clients
    that don't know about conversations keep working on "the
    current chat". An EXPLICIT id that doesn't exist raises
    LookupError instead of silently falling back: a client holding
    a deleted/stale chat id used to read (and post into) a
    DIFFERENT chat without ever being told. The API layer turns
    this into a 404.
    """
    init_db()
    if conversation_id is not None:
        cid = None
        if not isinstance(conversation_id, bool):
            try:
                cid = int(conversation_id)
            except (TypeError, ValueError, OverflowError):
                cid = None
        if cid is not None and get_conversation(cid):
            return cid
        raise LookupError(f"Chat not found: {conversation_id!r}")
    convs = list_conversations()
    if convs:
        return convs[0]["id"]
    return create_conversation()


# The transcript copy of one message never exceeds this — a runaway
# model reply (or a pasted wall of text) must not bloat the database
# and every backup forever. The live reply the user sees is untouched;
# only what is SAVED is cut, and the cut is marked so a reloaded chat
# doesn't silently lose its ending.
MAX_SAVED_MESSAGE_CHARS = 50000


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
    text = str(text or "")
    if len(text) > MAX_SAVED_MESSAGE_CHARS:
        text = (text[:MAX_SAVED_MESSAGE_CHARS]
                + "\n… (message cut off here — it was too long to save)")
    # An explicit id whose chat was deleted raises LookupError here
    # (callers saving a finished task's reply catch it): the reply
    # is dropped rather than landing in some other chat. None still
    # falls back to the most recent chat, as before.
    cid = resolve_conversation(conversation_id)
    with _conn() as conn:
        # Re-check inside the write transaction: the chat may have
        # been deleted between resolve_conversation() and here (user
        # deletes a chat while its task is finishing), which used to
        # insert an orphan message pointing at a gone conversation —
        # invisible in the UI, missing from backups, never pruned.
        # Fall back like resolve_conversation does: most recent chat,
        # or a fresh one.
        if not conn.execute(
                "SELECT 1 FROM conversations WHERE id = ?",
                (cid,)).fetchone():
            row = conn.execute(
                "SELECT id FROM conversations "
                "ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
            if row:
                cid = row[0]
            else:
                cur = conn.execute(
                    """INSERT INTO conversations(title, created_at,
                           updated_at) VALUES(?,?,?)""",
                    ("New chat", _now(), _now()))
                cid = cur.lastrowid
        # Was there already a real (non-whitespace) user message?
        # "New chat" doubles as the not-yet-titled sentinel below, so
        # without this a first message that literally reads "New
        # chat" left the sentinel in place and the SECOND message
        # wrongly became the title.
        has_prior_user = bool(conn.execute(
            "SELECT 1 FROM messages WHERE conversation_id = ? "
            "AND role = 'user' AND trim(text, ' ' || char(9) || "
            "char(10) || char(13)) <> '' LIMIT 1", (cid,)).fetchone())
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
        if role == "user" and not has_prior_user and text.strip():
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
    try:
        limit = max(1, min(MAX_CHAT_MESSAGES, int(limit)))
    except (TypeError, ValueError):
        limit = MAX_CHAT_MESSAGES
    init_db()
    cid = resolve_conversation(conversation_id)
    with _conn() as conn:
        rows = conn.execute(
            """SELECT role, text, created_at FROM messages
               WHERE conversation_id = ?
               ORDER BY id DESC LIMIT ?""",
            (cid, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
