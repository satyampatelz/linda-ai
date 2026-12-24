"""Smoke tests for Linda v0.11.0.

Run (venv active, from the project root):
    python tests/smoke_test.py

Covers, without touching any real service:
  * memory (write/read/list/task log)
  * approvals in auto mode AND ask mode (approve + reject)
  * files tool, including sandbox-escape rejection
  * github tool against a LOCAL temp repo (init/commit, no remote push)
  * the agent planner loop with a stubbed brain (no LLM needed)
  * task stop (running task stops cleanly at the next checkpoint)
  * brain error handling when the Gemini API is unreachable
  * brain retry: one retry on a transient 500, none on a permanent 400
  * multi-provider brain (BYOK): Gemini (default) + Groq / OpenRouter /
    Anthropic Claude / OpenAI ChatGPT — each adapter hits the right
    endpoint with the right payload and parses a tool-call JSON reply
    back into the agent flow (local stubs, no live API calls); provider
    switching persists via Settings + .env; wrong keys fail cleanly
    with a useful message; provider detection hints only pre-fill the
    dropdown (ambiguous "sk-..." never auto-picks); Gemini fallback +
    empty-reply retry still work; no Ollama references remain in brain.py
  * kaggle tool's no-credentials error (no real API call)
  * browser tool headless launch (skipped if Chromium is not installed)
  * settings endpoints: read, write + live apply, key masking, validation
  * health endpoint: check structure + Hinglish hints on failures
  * API token auth: protected endpoints need Bearer when set, open when
    unset, /health always public
  * PWA voice wiring (v0.4): mic button + auto-speak toggle in the UI,
    Web Speech APIs in app.js, service-worker cache bumped, /health
    reports the new version
  * v0.5 interface redesign: demo chips removed, all icons are custom
    hand-drawn SVG paths (no Material Icons, no icon fonts, no emoji),
    in the PWA and the Flutter app
  * v0.6 messaging (official Meta APIs, mock payloads only — no live
    Meta calls): webhook verification handshake, HMAC-SHA256 signature
    check, webhook parsers (text kept, statuses/echoes/images ignored),
    auto-reply engine with a stub brain + stub sender (reply, dedupe,
    24h window, rate limit, platform off, unconfigured), end-to-end
    webhook POST incl. double-delivery dedupe
  * v0.7 chat-controlled messaging + in-chat secure box: set_messaging
    enables/disables + persists (SQLite), missing-token blocker with a
    pending secure-box request, Settings UI has no messaging fields
    anywhere, POST /messaging/credentials saves to .env (masked only,
    auto-enables when complete, 400 on bad values), GET
    /messaging/pending lists outstanding requests, secure-box UI wired
    in the PWA + Flutter chat
  * v0.8 Gmail + browser upgrades (stubbed Gmail service — no live
    Google calls): message search/parsing (plain + multipart + HTML
    fallback), OTP extraction (several formats, no-match, year
    rejection), OTP time-window (fresh found, stale ignored),
    not-configured behaviour (clear setup message, no crash), Gmail
    tools + system prompt + Internshala site profile, browser
    persistent profile (cookie survives close/relaunch), form filling
    against a local test page, OTP auto-fill against a local test page
    (single field + multi-box, code never echoed back)
  * v0.8.1 SMS OTP ask-and-fill: a user-provided code fills the OTP
    field on a local test page (single field + multi-box, Gmail never
    consulted, page still open across the ask gap), the code is never
    stored anywhere (redaction helper, step args, task store, DB log),
    and the system prompt asks the user for the SMS code instead of
    telling him to fill it himself
  * v0.8.2 welcome + composer: the welcome message is English in both
    the PWA and the Flutter app (no fixed Hinglish greeting — the
    brain auto-adapts to the user's language from their first
    message), and the PWA composer snaps back to a single line
    immediately after sending (Playwright, against a live server)
  * v0.8.3 clean chat screen: the welcome bubble is the greeting ONLY
    (no capabilities paragraph, no first-time hints), the composer
    placeholder and all chat-visible toasts/hints are short clean
    English, and the model subtitle is gone from the header (brain
    info lives in the Status panel) — in both the PWA and Flutter
  * v0.9 desktop icon + chat history: the chat transcript is saved
    in SQLite (user messages + agent replies, oldest first, capped
    at 200 with pruning), GET /chat/history serves it (API-token
    protected like the other /chat routes), one-time codes are never
    persisted in it (checked through the real POST /chat + task
    finish paths), both apps load it on start and render it below
    the welcome bubble (Playwright check against a live server),
    and the Windows desktop launcher is shipped and well-formed
    (Linda.bat reads server.txt, starts the local server only for
    local URLs, waits on /health, opens an app-mode window with a
    Chrome/Edge fallback; create-shortcut.ps1 builds the Desktop
    shortcut with the multi-size S-logo .ico + -AutoStart flag)

  * v0.11 in-chat browser panel with Take control: control state
    transitions, live_state shape, panel input forwarding (click/type/
    key/scroll into a stub page), /browser/state + /browser/control +
    /browser/input endpoints (input rejected with 409 while the agent
    has control), and the panel wiring in the PWA + Flutter app
  * full-screen browser redesign (Dec 2026): state carries tabs[] +
    active_tab, address-bar navigation + tab switch/close/new via
    /browser/input (fake page/context), bookmarks / Save screenshot /
    export-chat / in-chat find bar removed everywhere, chat search
    lives inside the chats modal/history sheet only, inline chat
    rename, Settings View/Hide saved key (POST /settings/view-key,
    GET /settings stays masked) + expandable Connections list->detail,
    service-worker cache v34
  * browser panel buttons (Open browser / Stop task / Take control):
    the agent loop honours a stop requested mid-task (stub brain that
    would keep calling tools), POST /browser/stop stops the running
    task without knowing its id (clean no-op when idle), and the
    three buttons are wired in the served PWA + Flutter panel

  * first-run + robustness audit (Dec 2026): /health reports key_set
    and the header pill shows "No key" (not "Ready") with no brain
    key; the Status Model row fails without a key; a dead site is a
    400 saying the site didn't load (panel reports no page open, and
    browser_read says so too); the service-worker shell actually
    refreshes after a server update (no-cache fetch + header, live
    Playwright check with a marker); a long first reply shows a
    "Still working…" line after 20s of silence (live, stub brain)

  * deep quality round 1 (Dec 2026): reliability/speed/error-handling —
    unknown provider is a clean BrainError (not a KeyError); the
    ~271.9s stream-timeout stall chain is cut to ~2 timeouts (the plain
    call IS the retry) while non-timeout transients still retry and
    recover; the agent trims brain history to 22 messages; concurrent
    init_db on an old-schema DB can't die on duplicate-column
    migrations; a vanished data dir self-heals; Kaggle calls are
    timeout-bounded; Meta error bodies that aren't dicts don't raise
    AttributeError and the URL id is validated; webhook reply threads
    are semaphore-bounded; Gmail builds with a 30s HTTP timeout;
    token/file writes are atomic and a corrupt token.json is a clean
    "not configured"; a failed link-list read can't fail a browser
    snapshot; an unreadable .env can't kill startup
  * deep quality round 2 (Dec 2026): PWA + Flutter — a slow
    /chat/history response for a chat the user already left no longer
    renders into the new chat (generation guard, both apps); a hidden
    tab pauses the 1/s browser-state and 30s health polls (live
    Playwright checks); the browser frame fetch, the Flutter task
    poll and the Flutter browser-state poll never overlap in flight;
    pasting a provider key in Flutter Settings no longer wipes it
    when the provider auto-switches (widget test); the Flutter mic
    retries init after a denied permission instead of blocking until
    restart, and tapping another message while one is reading no
    longer interleaves the two spoken replies
  * deep quality round 2 (Dec 2026): backend reliability — backup
    export streams (flat memory on a large synthetic history) and a
    backup with >1000 chats round-trips (restore caps raised to match
    what export can produce, with clear "too large" errors); a replace
    restore of a chat without an id keeps its messages attached; a
    webhook burst dispatches every message (no silent [:20] loss) and
    the semaphore slot is claimed before spawning the worker thread
    (saturated drops are never marked seen, so Meta redelivers);
    decide() is False for an already-cancelled/timed-out approval and
    the approve endpoint answers 409 instead of a false "approved";
    tasks are logged as "running" at creation and orphaned ones are
    marked "interrupted" at startup; health fails on a corrupt Gmail
    token and accepts repo-local git identity; saved chat messages are
    capped at 50k chars; the msg_seen prune has an index
  * deep quality round 3 (Dec 2026): security audit — a chunked
    (no Content-Length) body still hits the middleware body caps
    (413) and a small chunked body still reaches the endpoint intact;
    /tasks/* joins the capped routes; a find_otp step no longer stores
    the code, browser_type no longer echoes typed text, and git URLs
    with embedded credentials are masked in returns, errors, stored
    args and approval details; file:// can no longer open system
    files, hidden files/dirs or the token DB (plain local test pages
    still load); webhook POSTs have a global per-platform rate limit
    (120/min, 429 past it) so a forged-sender flood can't burn brain
    quota when no app secret is configured. Audited and deliberately
    NOT changed: localhost/private-IP browser opens (SSRF — local
    demos and dev servers live there), unsigned webhooks when no app
    secret is set (by design, with a warning), cross-origin simple
    POSTs (FastAPI rejects non-JSON bodies; JSON ones need a preflight
    that fails with no CORS headers), absolute paths in the git tools
    (the user's repos live outside the workspace; option injection is
    blocked), and run_python reading any local file (the agent runs
    code as the user, by design — the workspace sandbox is for the
    files_* tools, not executed code). All SQL stays parameterised;
    LIKE wildcards are escaped in conversation search.
  * deep quality round 3 (Dec 2026): test flakiness + PWA/Flutter
    edge cases — the conversations_migration flake (a stray /chat
    agent thread logging its error reply into the temp DB while
    DB_PATH was swapped) is fixed by running every DB_PATH-swapping
    check in a fresh subprocess (--only + check_isolated); a Settings
    save response no longer wipes edits typed while it was in flight,
    and a late key-test result no longer shows under a switched
    provider (both apps — live Playwright checks for the PWA, widget
    tests for Flutter, including the post-save reload race); a /chat
    HTTP error (e.g. 401) no longer shows the Offline banner; a
    backup whose conversations is not an array is refused before the
    confirm (no more "4 chat(s)"/"undefined chat(s)"); a 200-message
    chat and a 20,000-character message render without horizontal
    overflow (live Playwright checks).
Exit code 0 = all passed (skips are fine, they print SKIP).
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Point all runtime state at temp dirs BEFORE importing the app.
TMP = Path(tempfile.mkdtemp(prefix="linda-test-"))
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["WORKSPACE_DIR"] = str(TMP / "workspace")
os.environ["APPROVAL_MODE"] = "auto"
os.environ["BROWSER_HEADLESS"] = "true"
# Settings writes go to a temp .env, never the project's real one.
os.environ["LINDA_ENV_FILE"] = str(TMP / ".env")
# Fake key (test placeholder, not a real credential) for the masking test.
os.environ["GEMINI_API_KEY"] = "AIzaFakeTestKey1234567890abcdef"

from backend.app import agent, brain, memory  # noqa: E402
from backend.app.approvals import ApprovalManager  # noqa: E402
from backend.app.tools import files_tool, github_tool  # noqa: E402

PASSED, FAILED, SKIPPED = [], [], []


class _Skipped(Exception):
    pass


def check(name, fn):
    try:
        fn()
    except _Skipped as e:
        SKIPPED.append(name)
        print(f"SKIP  {name}: {e}")
    except Exception as e:  # noqa: BLE001
        FAILED.append(name)
        print(f"FAIL  {name}: {e}")
    else:
        PASSED.append(name)
        print(f"PASS  {name}")


def check_isolated(name, fn):
    """Run one check in a fresh subprocess (see --only below).

    Why: some checks point the shared memory.DB_PATH global at a temp
    file. POST /chat spawns a daemon agent thread, and when that thread
    finishes it logs its reply through the CURRENT global DB_PATH —
    TaskStore.finish() -> _save_agent_message() -> memory.log_message().
    A thread from an earlier /chat test (e.g. test_chat_history_redaction)
    can still be running when a DB_PATH-swapping check starts, and its
    "Error: ..." reply then lands in the temp DB instead of the test
    DB: conversations_migration failed exactly this way (an extra agent
    message in legacy.db). Waiting for tasks to drain does not close
    it — finish() marks the task done BEFORE saving the reply, so a
    drain sees "done" while the log is still about to happen. A fresh
    process has no agent threads at all, so the swap is truly isolated.
    The check itself is unchanged — same function, same assertions —
    it just runs where no stray thread can reach it."""
    cmd = [sys.executable, str(Path(__file__).resolve()),
           "--only", fn.__name__]
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True,
                              text=True, timeout=300)
    except subprocess.TimeoutExpired:
        FAILED.append(name)
        print(f"FAIL  {name}: isolated run timed out after 300s")
        return
    if proc.returncode == 0:
        PASSED.append(name)
        print(f"PASS  {name} (isolated subprocess)")
    elif proc.returncode == 2:
        SKIPPED.append(name)
        print(f"SKIP  {name} (isolated subprocess)")
    else:
        FAILED.append(name)
        print(f"FAIL  {name}: isolated run exited {proc.returncode}")
        tail = "\n".join(
            (proc.stdout + proc.stderr).splitlines()[-25:])
        if tail:
            print(tail)


def skip(name, reason):
    raise _Skipped(reason)


def _as_stream(stub_chat):
    """Adapt a plain stub_chat(messages, ...) to the brain.chat_stream
    signature the agent loop calls: emit the reply via on_text (in two
    chunks, like a real stream), then return it."""
    def stub_stream(messages, on_text=None, temperature=0.2, timeout=180,
                    should_cancel=None):
        text = stub_chat(messages, temperature=temperature, timeout=timeout)
        if on_text:
            half = max(1, len(text) // 2)
            on_text(text[:half])
            on_text(text)
        return text
    return stub_stream


# ---------------------------------------------------------------------------
def test_memory():
    memory.remember("github_username", "satyampatelz")
    assert memory.recall("github_username") == "satyampatelz"
    assert memory.recall("no_such_key") is None
    assert ("github_username", "satyampatelz") in memory.list_memories()
    memory.log_task("t1", "test task", "ok", "done")
    assert any(t["id"] == "t1" for t in memory.recent_tasks())


def test_memory_endpoints():
    """Settings memory CRUD: POST saves, GET lists (with updated_at),
    DELETE forgets; bad input is a clean 400, unknown key a 404."""
    client = _client()
    resp = client.post("/memory", json={
        "key": "endpoint-fact", "value": "endpoint-value"})
    assert resp.status_code == 200, resp.text
    facts = {f["key"]: f for f in resp.json()["memories"]}
    assert facts["endpoint-fact"]["value"] == "endpoint-value"
    assert facts["endpoint-fact"]["updated_at"]

    resp = client.get("/memory")
    assert resp.status_code == 200, resp.text
    assert any(f["key"] == "endpoint-fact" for f in resp.json()["memories"])

    # Validation: empty key / empty value / over-long value -> 400.
    assert client.post("/memory", json={
        "key": "  ", "value": "x"}).status_code == 400
    assert client.post("/memory", json={
        "key": "k", "value": "  "}).status_code == 400
    assert client.post("/memory", json={
        "key": "k", "value": "x" * 501}).status_code == 400
    assert client.post("/memory", json={
        "key": "k" * 65, "value": "x"}).status_code == 400

    resp = client.delete("/memory/endpoint-fact")
    assert resp.status_code == 200, resp.text
    assert not any(f["key"] == "endpoint-fact"
                   for f in resp.json()["memories"])
    assert memory.recall("endpoint-fact") is None
    assert client.delete("/memory/endpoint-fact").status_code == 404


def test_agent_memory_context():
    """Saved facts reach the agent: the system prompt carries the
    "THINGS THE USER TOLD YOU TO REMEMBER" block; after forgetting,
    the fact is gone. memory_remember masks one-time codes."""
    captured = {}

    def stub_chat(messages, temperature=0.2, timeout=180):
        captured["system"] = messages[0]["content"]
        return ('{"thought": "done", "action": "finish", '
                '"answer": "ok"}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        memory.remember("context-probe", "context-probe-value-123")
        task_id = agent.task_store.create("memory context probe")
        agent.run_task(task_id, "memory context probe")
        assert "THINGS THE USER TOLD YOU TO REMEMBER" in captured["system"]
        assert "context-probe: context-probe-value-123" in captured["system"]

        # Forget via the tool, then the fact must leave the prompt.
        assert agent._memory_forget("context-probe") == \
            "Forgotten: context-probe."
        assert agent._memory_forget("context-probe") == \
            "Nothing saved under 'context-probe'."
        task_id = agent.task_store.create("memory context probe 2")
        agent.run_task(task_id, "memory context probe 2")
        assert "context-probe-value-123" not in captured["system"]

        # A one-time code can never land in long-term memory.
        agent._memory_remember("otp-probe", "my OTP is 482916")
        saved = memory.recall("otp-probe") or ""
        assert "482916" not in saved, saved
        memory.delete_memory("otp-probe")
    finally:
        brain.chat_stream = original
        memory.delete_memory("context-probe")


def test_pwa_memory_wiring():
    """The PWA Settings has the "What Linda remembers about you"
    section wired to /memory (list, add, delete)."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert "What Linda remembers about you" in html
    assert 'id="memoryList"' in html and 'id="memoryAddBtn"' in html
    js = (static / "app.js").read_text()
    assert "loadMemories" in js and "renderMemories" in js
    assert 'apiFetch("/memory"' in js
    assert '"/memory/" + encodeURIComponent(key)' in js
    css = (static / "style.css").read_text()
    assert ".memory-row" in css and ".memory-add" in css


def test_flutter_memory_wiring():
    """The Flutter Settings has the memory section wired to /memory."""
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "class MemoryFact" in api
    assert "getMemories" in api and "addMemory" in api
    assert "deleteMemory" in api
    settings = (ROOT / "mobile_app" / "lib" / "screens"
                / "settings_screen.dart").read_text()
    assert "What Linda remembers about you" in settings
    assert "_loadMemories" in settings and "_addMemory" in settings
    assert "_deleteMemory" in settings


def test_approvals_auto():
    mgr = ApprovalManager(mode="auto")
    assert mgr.request("task1", "github_push", "push to origin") is True


def test_approvals_ask_approve():
    mgr = ApprovalManager(mode="ask")

    def decide_later():
        time.sleep(0.3)
        pending = mgr.pending_for_task("task1")
        assert pending is not None
        assert mgr.decide(pending["id"], True) is True

    threading.Thread(target=decide_later, daemon=True).start()
    assert mgr.request("task1", "github_push", "push to origin", timeout=5) is True


def test_approvals_ask_reject():
    mgr = ApprovalManager(mode="ask")

    def decide_later():
        time.sleep(0.3)
        pending = mgr.pending_for_task("task1")
        assert mgr.decide(pending["id"], False) is True

    threading.Thread(target=decide_later, daemon=True).start()
    assert mgr.request("task1", "kaggle_submit", "submit csv", timeout=5) is False


def test_files():
    result = files_tool.files_write("a/b.txt", "hello world")
    assert "Wrote" in result and "b.txt" in result, result
    assert files_tool.files_read("a/b.txt") == "hello world"
    assert "b.txt" in files_tool.files_list("a")
    files_tool.files_mkdir("a/sub")
    assert "sub" in files_tool.files_list("a")
    assert "delete" in files_tool.files_delete("a/b.txt")
    try:
        files_tool.files_write("../escape.txt", "x")
    except ValueError:
        pass  # expected: sandbox escape refused
    else:
        raise AssertionError("sandbox escape was NOT refused")
    assert not (TMP / "escape.txt").exists()


def test_github_local():
    repo = TMP / "repo"
    github_tool.github_init(str(repo))
    subprocess.run(["git", "config", "user.email", "test@test.local"],
                   cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"],
                   cwd=repo, check=True)
    (repo / "hello.py").write_text("print('hi')\n")
    out = github_tool.github_add_commit(str(repo), "first commit")
    assert "first commit" in out or "1 file changed" in out
    log = subprocess.run(["git", "log", "--oneline"], cwd=repo,
                         capture_output=True, text=True, check=True).stdout
    assert "first commit" in log
    status = github_tool.github_status(str(repo))
    assert "hello.py" not in status  # working tree clean after commit


def test_agent_loop_with_stub_brain():
    script = [
        '{"thought": "test file likhta hoon", "action": "files_write",'
        ' "args": {"path": "stub/hello.txt", "content": "hello from stub"}}',
        '{"thought": "ho gaya", "action": "finish",'
        ' "answer": "Stub task complete."}',
    ]
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        return script[min(calls["n"] - 1, len(script) - 1)]

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = agent.task_store.create("stub task")
        agent.run_task(task_id, "stub task: ek file likho")
        task = agent.task_store.get(task_id)
        assert task["status"] == "done", task
        assert task["result"] == "Stub task complete."
        assert (TMP / "workspace" / "stub" / "hello.txt").read_text() == "hello from stub"
        assert len(task["steps"]) == 2
    finally:
        brain.chat_stream = original


def test_brain_gemini_unreachable():
    from backend.app.config import settings
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key)
    brain.GEMINI_API_URL = "http://127.0.0.1:9"  # closed port
    settings.gemini_api_key = "test-key"
    try:
        brain.chat([{"role": "user", "content": "hi"}], timeout=10)
    except brain.BrainError as e:
        assert "Gemini" in str(e), str(e)
        assert e.transient, "connect error should be transient"
    else:
        raise AssertionError("BrainError was NOT raised for unreachable Gemini API")
    finally:
        brain.GEMINI_API_URL, settings.gemini_api_key = orig


def test_kaggle_no_creds():
    kaggle_dir = Path.home() / ".kaggle"
    if ((kaggle_dir / "kaggle.json").exists()
            or (kaggle_dir / "access_token").exists()
            or os.getenv("KAGGLE_API_TOKEN")):
        skip("kaggle_no_creds", "real Kaggle credentials exist on this machine")
        return
    from backend.app.tools import kaggle_tool
    try:
        kaggle_tool.kaggle_list_competitions()
    except RuntimeError as e:
        assert "Kaggle" in str(e), str(e)
    else:
        raise AssertionError("kaggle tool did not raise without credentials")


def test_browser_headless():
    from backend.app.tools import browser_tool
    try:
        opened = browser_tool.browser_open(
            "data:text/html,<h1>Hi Linda</h1><p>test page</p>"
        )
        # The open observation must carry the page snapshot — with only
        # "Opened: <title>" the model has nothing to act on and finishes
        # right after opening (the "bass kaggle khol deta hai" bug).
        assert "test page" in opened, opened[:300]
        text = browser_tool.browser_read()
        assert "Hi Linda" in text, text[:200]
        browser_tool.browser_close()
    except Exception as e:  # noqa: BLE001
        if "Executable doesn't exist" in str(e) or "launch" in str(e).lower():
            skip("browser_headless", f"Chromium not installed/launchable here: {e}")
            return
        raise


# --- v0.3: API token auth (cloud servers only) ---
def test_system_prompt_auto_language():
    """The agent auto-adapts its reply language: same language/script as
    the user's message, English default. No language setting exists."""
    from backend.app.agent import SYSTEM_PROMPT
    assert "same language and script the user used" in SYSTEM_PROMPT
    assert "from their very first message" in SYSTEM_PROMPT
    assert "default to English when unclear" in SYSTEM_PROMPT
    # And there is genuinely no language option in Settings.
    from backend.app.config import SETTABLE_KEYS, settings
    assert "language" not in SETTABLE_KEYS
    assert "language" not in settings.public_dict()


def test_agent_tool_discipline():
    """v0.10.3: the agent must not invent files or repos — the prompt
    forces write-before-run, bans invented repo URLs, tells it to stop
    after two failed approaches, and mirrors the user's language;
    run_python's missing-file error tells it to write the file first;
    git never prompts for credentials."""
    from backend.app.agent import SYSTEM_PROMPT
    for want in ("Never run a file you have not written or seen",
                 "Never invent a repo URL",
                 "If two different approaches to the same step both fail",
                 "Opening a page is NEVER the whole task",
                 "Hinglish in, Hinglish out"):
        assert want in SYSTEM_PROMPT, f"prompt missing: {want}"
    from backend.app.tools import code_run
    try:
        code_run.run_python("definitely_not_a_real_file_xyz.py")
    except FileNotFoundError as e:
        assert "Write it first with files_write" in str(e), str(e)
    else:
        raise AssertionError("run_python did not raise on a missing file")
    src = (ROOT / "backend" / "app" / "tools"
           / "github_tool.py").read_text()
    assert "GIT_TERMINAL_PROMPT" in src, "git calls must be non-interactive"


def test_agent_plan_preview():
    """Plan preview: for a task needing 3+ steps the prompt makes the
    agent put a short numbered plan in the thought of its FIRST reply
    (the UI shows steps live, so the user sees the plan before work
    starts); 1-2 step tasks and direct questions skip it."""
    from backend.app.agent import SYSTEM_PROMPT
    for want in ("Plan preview:",
                 "needs 3 or more steps",
                 "thought of your FIRST reply",
                 "For 1-2 step tasks or direct questions, skip the plan"):
        assert want in SYSTEM_PROMPT, f"prompt missing: {want}"


def test_api_token_auth():
    """Token set -> protected endpoints need Bearer, /health stays open.
    Token unset -> everything open, exactly like before."""
    from backend.app.config import settings
    client = _client()
    original = settings.api_token
    try:
        # Baseline: no token configured — everything open.
        settings.api_token = ""
        assert client.get("/health").status_code == 200
        assert client.get("/settings").status_code == 200
        assert client.get("/memory").status_code == 200
        assert client.get("/tasks").status_code == 200

        # Token set: /health still public, the rest need the token.
        settings.api_token = "test-token-abc123"
        assert client.get("/health").status_code == 200
        for path in ("/settings", "/memory", "/tasks", "/config",
                     "/health/detailed"):
            resp = client.get(path)
            assert resp.status_code == 401, f"{path} -> {resp.status_code}"
            assert "token" in resp.json()["detail"].lower(), resp.text
        resp = client.post("/chat", json={"message": "hi"})
        assert resp.status_code == 401, resp.text
        # Wrong token is still rejected.
        resp = client.get("/settings",
                          headers={"Authorization": "Bearer nope-wrong"})
        assert resp.status_code == 401, resp.text
        # Right token: everything works.
        headers = {"Authorization": "Bearer test-token-abc123"}
        assert client.get("/settings", headers=headers).status_code == 200
        assert client.get("/memory", headers=headers).status_code == 200
        assert client.get("/tasks", headers=headers).status_code == 200
        assert client.get("/health/detailed", headers=headers).status_code == 200
        # Static UI files stay public (the UI is useless without the token).
        assert client.get("/").status_code == 200
        assert client.get("/style.css").status_code == 200
    finally:
        settings.api_token = original


# --- v0.4: PWA voice wiring (static checks — no mic needed here) ---
# --- v0.5: interface redesign guards (chips gone, custom icons only) ---
def test_pwa_voice_wiring():
    """The v0.4 voice UI is wired into the shipped PWA: mic button +
    listening hint + auto-speak toggle in index.html, Web Speech APIs
    in app.js, service-worker cache bumped so installed PWAs pick it
    up, and /health reports 0.8.3. Plus the v0.5 redesign guards: the
    demo chips are gone, and every icon is a custom hand-drawn SVG
    path — no Material Icons, no icon fonts, no emoji anywhere."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="micBtn"', 'id="listenHint"', 'id="setAutoSpeak"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("SpeechRecognition", "speechSynthesis",
                 "Listening…", "autoSpeakEnabled"):
        assert want in js, f"app.js missing {want}"
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"
    # The Flutter app declares the voice packages.
    pubspec = (ROOT / "mobile_app" / "pubspec.yaml").read_text()
    assert "speech_to_text:" in pubspec, "pubspec missing speech_to_text"
    assert "flutter_tts:" in pubspec, "pubspec missing flutter_tts"
    manifest = (ROOT / "mobile_app" / "android" / "app" / "src" / "main"
                / "AndroidManifest.xml").read_text()
    assert "RECORD_AUDIO" in manifest, "AndroidManifest missing RECORD_AUDIO"
    # /health reports the new version.
    client = _client()
    resp = client.get("/health")
    assert resp.status_code == 200, resp.text
    assert resp.json()["version"] == "0.11.0", resp.text

    # --- v0.5: demo chips removed (PWA + Flutter) ---
    for gone in ("demoChips", 'class="chip"', "DemoChips", "_DemoChips"):
        assert gone not in html, f"index.html still has {gone}"
        assert gone not in js, f"app.js still has {gone}"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    assert "_DemoChips" not in dart, "Flutter still has _DemoChips"

    # --- v0.5: no emoji / old glyph icons in the UI ---
    css = (static / "style.css").read_text()
    for ch in ("👋", "🐙", "🌐", "🔊", "⚙️", "👇", "➤", "■", "✕", "⚠"):
        assert ch not in html, f"index.html still has {ch!r}"
        assert ch not in js, f"app.js still has {ch!r}"
        assert ch not in css, f"style.css still has {ch!r}"
        assert ch not in dart, f"Flutter lib still has {ch!r}"

    # --- v0.5: no Material icon paths / Material Icons anywhere ---
    for gone in ("M12 14c1.66", "M3 9v6h4l5 5V4"):  # old Material mic/speaker
        assert gone not in html, f"index.html still has Material path {gone}"
        assert gone not in js, f"app.js still has Material path {gone}"
    assert "Icons." not in dart, "Flutter lib still uses Material Icons.*"
    assert "LindaGradientIcon" not in dart, "old gradient-icon widget left"

    # --- v0.5: the custom icon set is present in both apps ---
    # PWA inlines the orbit-mic ring + the speaker EQ bars.
    assert "A8.6 7 -18" in html, "index.html missing the custom orbit-mic"
    assert 'x="17.9" y="7.6"' in js, "app.js missing the custom speaker bars"
    # Flutter ships the same paths as SVG assets + renders them.
    icons_dir = ROOT / "mobile_app" / "assets" / "icons"
    for name in ("mic", "speaker", "send", "stop", "gear", "close", "pulse",
                 "chat", "tasks", "list", "refresh", "check", "error", "skip",
                 "lock"):  # lock added in v0.7 for the secure-box card
        f = icons_dir / f"{name}.svg"
        assert f.is_file(), f"missing Flutter icon asset {f}"
        assert "<svg" in f.read_text(), f"{f} is not an SVG"
    assert "flutter_svg:" in pubspec, "pubspec missing flutter_svg"
    assert "LindaIcon" in dart, "Flutter LindaIcon widget missing"
    assert "assets/icons/" in pubspec, "pubspec missing icons asset dir"


# --- v0.2: settings + health endpoints (FastAPI TestClient, in-process) ---
def _client():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    return TestClient(app)


def test_health_endpoint():
    client = _client()
    resp = client.get("/health/detailed")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "checks" in data and "all_ok" in data
    by_id = {c["id"]: c for c in data["checks"]}
    for want in ("gemini_key", "git", "chromium", "workspace"):
        assert want in by_id, f"missing check {want}: {list(by_id)}"
    # The Ollama brain is gone — its checks must not come back.
    assert "ollama_reachable" not in by_id and "ollama_model" not in by_id
    assert data["provider"] == "gemini" and data["model"], data
    assert data["provider_label"] == "Gemini", data
    assert "provider_key_set" in data, data
    for c in data["checks"]:
        assert c["status"] in ("ok", "fail", "skip"), c
        assert c["label"] and isinstance(c["label"], str)
        if c["status"] == "fail":
            assert c["hint"], f"failed check {c['id']} has no fix hint"
    # Known ground truths in this VM: the fake Gemini key can't
    # validate, workspace is writable.
    assert by_id["gemini_key"]["status"] == "fail", by_id["gemini_key"]
    assert by_id["workspace"]["status"] == "ok", by_id["workspace"]
    assert data["all_ok"] is False  # fake key, so not everything is ok


def test_settings_masking():
    from backend.app.config import settings
    client = _client()
    resp = client.get("/settings")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    # The full key must never appear anywhere in the response.
    assert settings.gemini_api_key, "test setup: fake key missing"
    assert settings.gemini_api_key not in resp.text, "FULL KEY LEAKED in /settings"
    assert "gemini_api_key" not in data, "raw key field present in /settings"
    masked = data["gemini_api_key_masked"]
    assert masked.startswith("AIza") and masked.endswith("cdef"), masked
    assert "•" in masked, masked
    assert data["gemini_key_set"] is True, data
    # Provider fields: Gemini is the default, other keys unset.
    assert data["provider"] == "gemini", data
    assert data["provider_label"] == "Gemini", data
    assert data["model"] == "gemini-2.5-flash", data
    assert data["groq_key_set"] is False, data
    assert data["groq_model"] == "llama-3.3-70b-versatile", data



def test_settings_view_key():
    """POST /settings/view-key (Settings "View" tap): an invalid
    provider is a 400, a provider with no saved key is a 404 with a
    plain message, and with a (fake) saved key it returns that key
    in full with Cache-Control: no-store — while GET /settings
    stays masked and never contains the full key. Settings are
    restored afterwards; the fake key is never printed."""
    from backend.app.config import settings

    client = _client()
    resp = client.post("/settings/view-key", json={"provider": "bogus"})
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"], resp.text

    orig_anthropic = settings.anthropic_api_key
    orig_groq = settings.groq_api_key
    fake_key = "gsk-fake-view-key-0123456789abcdef"
    try:
        # No key saved for the provider -> 404, nothing revealed.
        settings.anthropic_api_key = ""
        resp = client.post("/settings/view-key",
                           json={"provider": "anthropic"})
        assert resp.status_code == 404, resp.text
        assert "No key saved" in resp.json()["detail"], resp.text

        # Saved (fake) key -> revealed only on this explicit POST.
        settings.groq_api_key = fake_key
        resp = client.post("/settings/view-key", json={"provider": "groq"})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"provider": "groq", "key": fake_key}
        assert resp.headers.get("cache-control") == "no-store", resp.headers

        # GET /settings never carries the full key — masked only.
        resp = client.get("/settings")
        assert resp.status_code == 200, resp.text
        assert fake_key not in resp.text, "FULL KEY LEAKED in /settings"
        data = resp.json()
        assert data["groq_key_set"] is True, data
        assert "•" in data["groq_key_masked"], data
        assert "groq_api_key" not in data, "raw key field in /settings"
    finally:
        settings.anthropic_api_key = orig_anthropic
        settings.groq_api_key = orig_groq


def test_settings_write_and_validate():
    from backend.app.config import settings
    client = _client()
    env_file = Path(os.environ["LINDA_ENV_FILE"])

    # Valid write: model + approval + steps, applied live, persisted.
    resp = client.post("/settings", json={
        "gemini_model": "gemini-test-model",
        "approval_mode": "ask",
        "max_agent_steps": 7,
        "browser_headless": False,
    })
    assert resp.status_code == 200, resp.text
    assert settings.gemini_model == "gemini-test-model"
    assert settings.approval_mode == "ask"
    assert settings.max_steps == 7
    assert settings.browser_headless is False
    assert env_file.exists()
    from dotenv import dotenv_values
    saved = dotenv_values(str(env_file))
    assert saved.get("GEMINI_MODEL") == "gemini-test-model", saved
    assert saved.get("APPROVAL_MODE") == "ask", saved
    assert saved.get("MAX_AGENT_STEPS") == "7", saved

    # Key update via API is stored (masked on read, never echoed).
    resp = client.post("/settings", json={
        "gemini_api_key": "AIzaAnotherFakeKey999988887777",
    })
    assert resp.status_code == 200, resp.text
    assert settings.gemini_api_key == "AIzaAnotherFakeKey999988887777"
    assert "AIzaAnotherFakeKey999988887777" not in client.get("/settings").text

    # Restore the test baseline (auto/15/headless) for later tests.
    resp = client.post("/settings", json={
        "gemini_model": "gemini-2.5-flash",
        "approval_mode": "auto",
        "max_agent_steps": 15,
        "browser_headless": True,
        "gemini_api_key": "AIzaFakeTestKey1234567890abcdef",
    })
    assert resp.status_code == 200, resp.text
    assert settings.approval_mode == "auto"

    # Validation: each bad value is a 400 with an English message.
    for bad in ({"approval_mode": "maybe"},
                {"max_agent_steps": 99},
                {"max_agent_steps": 0},
                {"gemini_api_key": "short"},
                {"gemini_model": "has space"}):
        resp = client.post("/settings", json=bad)
        assert resp.status_code == 400, f"{bad} -> {resp.status_code} {resp.text}"
        assert resp.json()["detail"], resp.text


def test_settings_test_gemini():
    """Settings "Test key" button: POST /settings/test-gemini makes one
    tiny Gemini call with the SAVED key and reports ok/error in plain
    English. Stubbed Google endpoint — 200 for the good key, 403 for
    any other; no key means no HTTP call at all. PWA wiring checked."""
    import json as _json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    from backend.app.config import settings

    calls = {"n": 0}

    class ModelsHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls["n"] += 1
            key = self.headers.get("x-goog-api-key", "")
            if key == "good-test-key-123":
                body = _json.dumps({"models": []}).encode()
                self.send_response(200)
            else:
                body = b'{"error": "bad key"}'
                self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelsHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = _client()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key)
    try:
        brain.GEMINI_API_URL = f"http://127.0.0.1:{server.server_address[1]}"

        # 1. Good saved key: ok + plain-English success.
        settings.gemini_api_key = "good-test-key-123"
        resp = client.post("/settings/test-gemini")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is True, data
        assert "Key works" in data["message"], data
        assert "good-test-key-123" not in resp.text, "key echoed back!"

        # 2. Bad saved key: ok False + rejection message (still 200 —
        #    a rejected key is a test result, not a server error).
        settings.gemini_api_key = "bad-test-key-456"
        resp = client.post("/settings/test-gemini")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is False, data
        assert "rejected" in data["message"].lower(), data
        assert "bad-test-key-456" not in resp.text, "key echoed back!"

        # 3. No key: clean "not set" result, zero HTTP calls.
        before = calls["n"]
        settings.gemini_api_key = ""
        resp = client.post("/settings/test-gemini")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is False, data
        assert "not set" in data["message"], data
        assert calls["n"] == before, "HTTP call made without a key"
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key) = orig
        server.shutdown()
    # The old endpoint stays working for older clients (the new one is
    # POST /settings/test-provider — wired in the PWA, tested in
    # test_settings_test_provider below).


def test_task_stop():
    client = _client()
    step1_done = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        if calls["n"] == 1:
            step1_done.set()
            return ('{"thought": "t", "action": "files_write", '
                    '"args": {"path": "stop/x.txt", "content": "x"}}')
        release.wait(timeout=15)
        return '{"thought": "t", "action": "finish", "answer": "done"}'

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        resp = client.post("/chat", json={"message": "stop test task"})
        assert resp.status_code == 200, resp.text
        task_id = resp.json()["task_id"]
        assert step1_done.wait(timeout=10), "agent never started step 1"
        time.sleep(0.5)  # let the loop reach step 2 (blocked in the brain call)
        resp = client.post(f"/tasks/{task_id}/stop")
        assert resp.status_code == 200, resp.text
        release.set()
        task = None
        for _ in range(50):
            task = client.get(f"/tasks/{task_id}").json()
            if task["status"] in ("stopped", "done", "error"):
                break
            time.sleep(0.2)
        assert task is not None and task["status"] == "stopped", task
        assert "Task stopped" in (task["result"] or ""), task
        # Stopping an already-finished task is a clean 400, not a crash.
        resp = client.post(f"/tasks/{task_id}/stop")
        assert resp.status_code == 400, resp.text
        # Unknown task id is a clean 404.
        assert client.post("/tasks/nope123/stop").status_code == 404
    finally:
        brain.chat_stream = original
        release.set()


def test_brain_retry():
    import json as _json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from backend.app.config import settings

    state = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            if state["n"] == 1:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"boom")
                return
            body = _json.dumps({"candidates": [
                {"content": {"parts": [{"text": "retry-ok"}]}}
            ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key,
            settings.gemini_model)
    brain.GEMINI_API_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.gemini_api_key = "test-key"
    settings.gemini_model = "gemini-test-model"
    try:
        # Transient 500: retried once, then succeeds.
        out = brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        assert out == "retry-ok", out
        assert state["n"] == 2, state
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key,
         settings.gemini_model) = orig
        server.shutdown()


def test_brain_no_retry_on_permanent_error():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from backend.app.config import settings

    state = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"bad request")

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key,
            settings.gemini_model)
    brain.GEMINI_API_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.gemini_api_key = "test-key"
    settings.gemini_model = "gemini-test-model"
    try:
        try:
            brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        except brain.BrainError as e:
            assert "rejected" in str(e), str(e)
            assert not e.transient, "400 must not be transient"
        else:
            raise AssertionError("BrainError was NOT raised for 400")
        # Permanent error: exactly one call, no retry.
        assert state["n"] == 1, state
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key,
         settings.gemini_model) = orig
        server.shutdown()


# --- Gemini empty replies + browser live view (27 Nov fixes) ---
def test_gemini_reply_extraction():
    """Gemini 200-responses come in shapes the old code crashed on:
    thought parts first (Gemini 3 thinking models), no candidates,
    safety blocks. _gemini_reply_text must handle all of them — an
    unparseable reply used to kill the whole task mid-way."""
    f = brain._gemini_reply_text
    text, problem = f({"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})
    assert (text, problem) == ("hello", None), (text, problem)
    # Thought part first: reply text is in the later part, thought excluded.
    text, problem = f({"candidates": [{"content": {"parts": [
        {"thought": True, "text": "thinking out loud"},
        {"text": "the answer"},
    ]}}]})
    assert (text, problem) == ("the answer", None), (text, problem)
    # Multi-part text joins.
    text, _ = f({"candidates": [{"content": {"parts": [{"text": "a"}, {"text": "b"}]}}]})
    assert text == "ab", text
    # No candidates at all -> empty (retryable).
    text, problem = f({})
    assert text is None and problem == "empty", (text, problem)
    # Prompt blocked by the safety filter -> blocked (not retryable).
    text, problem = f({"promptFeedback": {"blockReason": "SAFETY"}})
    assert text is None and problem.startswith("blocked"), (text, problem)
    # Candidate stopped for SAFETY with no parts -> blocked.
    text, problem = f({"candidates": [{"finishReason": "SAFETY"}]})
    assert text is None and problem.startswith("blocked"), (text, problem)
    # Thinking model spent its budget on thought parts -> empty, with the
    # finish reason named so the cause is visible in the error/log.
    text, problem = f({"candidates": [{
        "finishReason": "MAX_TOKENS",
        "content": {"parts": [{"thought": True, "text": "long thinking..."}]},
    }]})
    assert text is None, (text, problem)
    assert problem == "empty (finishReason: MAX_TOKENS)", problem


def test_gemini_empty_reply_retried():
    """A 200 with an empty body (free-tier glitch) is retried once inside
    _chat_gemini instead of killing the task — the bug that stopped the
    IITM-login task right after the browser opened the page."""
    import json as _json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from backend.app.config import settings

    state = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            if state["n"] == 1:
                body = b"{}"  # 200 but no candidates — the empty reply
            else:
                body = _json.dumps({"candidates": [
                    {"content": {"parts": [{"text": "gemini-ok"}]}}
                ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key,
            settings.gemini_model)
    brain.GEMINI_API_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.gemini_api_key = "test-key"
    settings.gemini_model = "gemini-test-model"
    try:
        out = brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        assert out == "gemini-ok", out
        assert state["n"] == 2, state  # empty once, retried, then answered
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key,
         settings.gemini_model) = orig
        server.shutdown()


def test_gemini_empty_reply_gives_up_cleanly():
    """If Gemini keeps returning empty replies, the task fails with a
    clear transient BrainError (after retries) — never a crash."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from backend.app.config import settings

    state = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key,
            settings.gemini_model)
    brain.GEMINI_API_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.gemini_api_key = "test-key"
    settings.gemini_model = "gemini-test-model"
    try:
        try:
            brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        except brain.BrainError as e:
            assert "empty" in str(e), str(e)
            assert "every model" in str(e), str(e)
            assert e.transient, "empty-reply error should be transient"
        else:
            raise AssertionError("BrainError was NOT raised for empty replies")
        # Per _chat_gemini call: 3 candidate models x 2 tries each (plain
        # prompt, then nudged prompt) = 6; brain.chat retries the whole
        # call once for transient errors -> 12 POSTs before giving up.
        assert state["n"] == 12, state
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key,
         settings.gemini_model) = orig
        server.shutdown()


def test_brain_gemini_default():
    """Gemini is the DEFAULT brain: with a key set, chat() goes to
    Gemini; with no key it fails cleanly without any HTTP call. And no
    Ollama code is left in brain.py. All endpoints are local stubs —
    no live API calls."""
    import json as _json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from backend.app.config import settings

    # The Ollama brain was removed (user's call) — it must not creep back.
    brain_src = Path(brain.__file__).read_text(encoding="utf-8").lower()
    assert "ollama" not in brain_src, "brain.py still references Ollama"

    calls = {"gemini": 0}

    class GeminiHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls["gemini"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            body = _json.dumps({"candidates": [
                {"content": {"parts": [{"text": "router-gemini-ok"}]}}
            ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    gemini_server = ThreadingHTTPServer(("127.0.0.1", 0), GeminiHandler)
    threading.Thread(target=gemini_server.serve_forever, daemon=True).start()
    orig = (brain.GEMINI_API_URL, settings.gemini_api_key,
            settings.gemini_model)
    try:
        # 1. Key set: chat() goes to Gemini and succeeds.
        brain.GEMINI_API_URL = (
            f"http://127.0.0.1:{gemini_server.server_address[1]}")
        settings.gemini_api_key = "test-key"
        settings.gemini_model = "gemini-test-model"
        assert brain.describe().startswith("Gemini"), brain.describe()
        out = brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        assert out == "router-gemini-ok", out
        assert calls["gemini"] == 1, calls

        # 2. No key: clean BrainError, no HTTP call.
        settings.gemini_api_key = ""
        try:
            brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        except brain.BrainError as e:
            assert "key not set" in str(e), str(e)
            assert not e.transient, "missing-key error must not be transient"
        else:
            raise AssertionError(
                "BrainError was NOT raised without a Gemini key")
        assert calls["gemini"] == 1, calls  # unchanged: no request sent
    finally:
        (brain.GEMINI_API_URL, settings.gemini_api_key,
         settings.gemini_model) = orig
        gemini_server.shutdown()


# --- v0.12: multi-provider brain (BYOK) ------------------------------------
def _start_stub(handler_cls):
    """One local stub HTTP server on a free port (daemon thread)."""
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_provider_key_hint():
    """detect_provider_hint only pre-fills the dropdown from a
    RELIABLE key prefix. A bare "sk-..." key is ambiguous (OpenAI and
    Groq both use it) and must never auto-pick a provider."""
    from backend.app.config import detect_provider_hint

    assert detect_provider_hint("AIzaSyAbc123") == "gemini"
    assert detect_provider_hint("gsk_abc123") == "groq"
    assert detect_provider_hint("sk-or-v1-abc123") == "openrouter"
    assert detect_provider_hint("sk-ant-api03-abc") == "anthropic"
    assert detect_provider_hint("sk-proj-abc123") == "openai"
    # Ambiguous / unknown: never auto-pick.
    assert detect_provider_hint("sk-abc123") is None
    assert detect_provider_hint("whatever") is None
    assert detect_provider_hint("") is None
    assert detect_provider_hint("  gsk_abc123  ") == "groq"  # trimmed


def test_brain_openai_compatible_providers():
    """Groq / OpenRouter / OpenAI all speak OpenAI chat completions:
    POST {base}/chat/completions with a Bearer key, the same system
    prompt + messages Gemini gets, and choices[0].message.content
    parsed back. The reply is a JSON tool call, exactly what the agent
    loop consumes. Local stub servers — no live API calls."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            seen["path"] = self.path
            seen["auth"] = self.headers.get("Authorization")
            seen["referer"] = self.headers.get("HTTP-Referer")
            seen["title"] = self.headers.get("X-Title")
            seen["body"] = _json.loads(raw.decode())
            tool_call = ('{"thought": "t", "action": "finish", '
                         '"answer": "stub provider ok"}')
            body = _json.dumps({"choices": [
                {"message": {"role": "assistant", "content": tool_call}}
            ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    messages = [
        {"role": "system", "content": "You are Linda. Reply with JSON only."},
        {"role": "user", "content": "hi"},
    ]
    cases = (
        ("groq", "GROQ_API_BASE_URL", "groq_api_key",
         "gsk-test-key-1234567890", "llama-3.3-70b-versatile"),
        ("openrouter", "OPENROUTER_API_BASE_URL", "openrouter_api_key",
         "sk-or-v1-test-key-1234567890",
         "meta-llama/llama-3.3-70b-instruct:free"),
        ("openai", "OPENAI_API_BASE_URL", "openai_api_key",
         "sk-test-key-1234567890", "gpt-4o-mini"),
    )
    orig_provider = settings.provider
    orig_bases = {attr: getattr(brain, attr) for _, attr, _, _, _ in cases}
    orig_keys = {}
    try:
        for provider, base_attr, key_attr, key, model in cases:
            orig_keys[key_attr] = getattr(settings, key_attr)
            setattr(brain, base_attr, base)
            setattr(settings, key_attr, key)
            settings.provider = provider
            seen.clear()
            out = brain.chat(messages, timeout=10)
            assert out == ('{"thought": "t", "action": "finish", '
                           '"answer": "stub provider ok"}'), out
            assert seen["path"] == "/chat/completions", seen
            assert seen["auth"] == f"Bearer {key}", seen
            assert key not in str(seen["body"]), "key leaked into payload"
            assert seen["body"]["model"] == model, seen["body"]
            assert seen["body"]["messages"] == messages, seen["body"]
            assert seen["body"]["temperature"] == 0.2, seen["body"]
            if provider == "openrouter":
                assert seen["referer"], "OpenRouter needs HTTP-Referer"
                assert seen["title"] == "Linda", seen
            assert brain.describe().startswith(
                settings.provider_label()), brain.describe()
    finally:
        settings.provider = orig_provider
        for attr, value in orig_bases.items():
            setattr(brain, attr, value)
        for key_attr, value in orig_keys.items():
            setattr(settings, key_attr, value)
        server.shutdown()


def test_brain_anthropic():
    """Claude uses the native Messages API: x-api-key + anthropic-version
    headers, the system prompt as a top-level field, alternating roles
    (consecutive same-role turns merged), max_tokens required. Text
    blocks join into the reply; non-text blocks are ignored. The reply
    is a JSON tool call for the agent loop. Local stub — no live calls."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            seen["path"] = self.path
            seen["x-api-key"] = self.headers.get("x-api-key")
            seen["anthropic-version"] = self.headers.get("anthropic-version")
            seen["body"] = _json.loads(raw.decode())
            body = _json.dumps({"content": [
                {"type": "text", "text":
                 '{"thought": "t", "action": "finish", '
                 '"answer": "claude ok"}'},
                {"type": "tool_use", "id": "x", "name": "f", "input": {}},
            ], "stop_reason": "end_turn"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.ANTHROPIC_API_URL, settings.provider,
            settings.anthropic_api_key)
    try:
        brain.ANTHROPIC_API_URL = (
            f"http://127.0.0.1:{server.server_address[1]}/v1/messages")
        settings.provider = "anthropic"
        settings.anthropic_api_key = "sk-ant-test-key-1234567890"
        messages = [
            {"role": "system",
             "content": "You are Linda. Reply with JSON only."},
            {"role": "user", "content": "first"},
            {"role": "user", "content": "second"},
            {"role": "assistant", "content": "ack"},
            {"role": "user", "content": "go"},
        ]
        out = brain.chat(messages, timeout=10)
        assert out == ('{"thought": "t", "action": "finish", '
                       '"answer": "claude ok"}'), out
        assert seen["path"] == "/v1/messages", seen
        assert seen["x-api-key"] == "sk-ant-test-key-1234567890", seen
        assert seen["anthropic-version"] == "2023-06-01", seen
        body = seen["body"]
        assert body["system"] == "You are Linda. Reply with JSON only.", body
        # Consecutive user turns merged; roles alternate.
        assert body["messages"] == [
            {"role": "user", "content": "first\n\nsecond"},
            {"role": "assistant", "content": "ack"},
            {"role": "user", "content": "go"},
        ], body
        assert body["model"] == "claude-sonnet-4-5", body
        assert body["max_tokens"] == 4096, body
        assert brain.describe().startswith("Anthropic Claude"), brain.describe()
    finally:
        (brain.ANTHROPIC_API_URL, settings.provider,
         settings.anthropic_api_key) = orig
        server.shutdown()


def test_brain_provider_agent_loop():
    """The full agent loop runs on a non-Gemini provider: a Groq stub
    returns a files_write tool call, then finish — the file is written
    and the task completes, exactly like the Gemini stub loop."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    script = [
        '{"thought": "groq file likhta hoon", "action": "files_write",'
        ' "args": {"path": "groqstub/hello.txt", "content": "hello from groq"}}',
        '{"thought": "ho gaya", "action": "finish",'
        ' "answer": "Groq stub task complete."}',
    ]
    calls = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            request = _json.loads(self.rfile.read(length) or b"{}")
            text = script[min(calls["n"] - 1, len(script) - 1)]
            if request.get("stream"):
                # SSE chunks, like the real provider's streaming API.
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                third = max(1, len(text) // 3)
                for piece in (text[:third], text[third:2 * third],
                              text[2 * third:]):
                    chunk = {"choices": [{"delta": {"content": piece}}]}
                    self.wfile.write(
                        f"data: {_json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                return
            body = _json.dumps({"choices": [{"message": {
                "role": "assistant",
                "content": text,
            }}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.GROQ_API_BASE_URL, settings.provider, settings.groq_api_key)
    try:
        brain.GROQ_API_BASE_URL = (
            f"http://127.0.0.1:{server.server_address[1]}")
        settings.provider = "groq"
        settings.groq_api_key = "gsk-test-key-1234567890"
        task_id = agent.task_store.create("groq stub task")
        agent.run_task(task_id, "groq stub task: ek file likho")
        task = agent.task_store.get(task_id)
        assert task["status"] == "done", task
        assert task["result"] == "Groq stub task complete."
        assert (TMP / "workspace" / "groqstub" / "hello.txt").read_text() == \
            "hello from groq"
        assert len(task["steps"]) == 2
    finally:
        (brain.GROQ_API_BASE_URL, settings.provider,
         settings.groq_api_key) = orig
        server.shutdown()


def test_brain_stream_openai_compatible():
    """Streaming (Groq shape): SSE chunks accumulate into the full
    reply, on_text fires per chunk with growing text, and the request
    asks for stream:true."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    reply = ('{"thought": "stream test", "action": "finish", '
             '"answer": "streamed hello"}')
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            seen["request"] = _json.loads(self.rfile.read(length) or b"{}")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            quarter = max(1, len(reply) // 4)
            for i in range(0, len(reply), quarter):
                chunk = {"choices": [{"delta": {
                    "content": reply[i:i + quarter]}}]}
                self.wfile.write(f"data: {_json.dumps(chunk)}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.02)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.GROQ_API_BASE_URL, settings.provider, settings.groq_api_key)
    try:
        brain.GROQ_API_BASE_URL = (
            f"http://127.0.0.1:{server.server_address[1]}")
        settings.provider = "groq"
        settings.groq_api_key = "gsk-stream-test-key"
        chunks = []
        out = brain.chat_stream(
            [{"role": "user", "content": "hi"}],
            on_text=chunks.append, timeout=15)
        assert out == reply, out
        assert seen["request"].get("stream") is True, seen["request"]
        assert len(chunks) >= 3, chunks
        assert chunks[-1] == reply
        assert all(reply.startswith(c) for c in chunks), chunks
        assert len(chunks[0]) < len(chunks[-1])
    finally:
        (brain.GROQ_API_BASE_URL, settings.provider,
         settings.groq_api_key) = orig
        server.shutdown()


def test_brain_stream_gemini():
    """Streaming (Gemini shape): :streamGenerateContent?alt=sse chunks
    accumulate; thought parts are skipped like the plain path."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    reply = ('{"thought": "gemini stream", "action": "finish", '
             '"answer": "gemini streamed"}')
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            half = max(1, len(reply) // 2)
            for piece in (reply[:half], reply[half:]):
                chunk = {"candidates": [{"content": {"parts": [
                    {"text": "thinking...", "thought": True},
                    {"text": piece},
                ]}}]}
                self.wfile.write(f"data: {_json.dumps(chunk)}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.02)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.GEMINI_API_URL, settings.provider, settings.gemini_api_key,
            settings.gemini_model)
    try:
        brain.GEMINI_API_URL = (
            f"http://127.0.0.1:{server.server_address[1]}/v1beta/models")
        settings.provider = "gemini"
        settings.gemini_api_key = "AIzaStreamTestKey1234567890"
        settings.gemini_model = "gemini-stream-test"
        chunks = []
        out = brain.chat_stream(
            [{"role": "user", "content": "hi"}],
            on_text=chunks.append, timeout=15)
        assert out == reply, out
        assert ":streamGenerateContent" in seen["path"], seen["path"]
        assert "alt=sse" in seen["path"], seen["path"]
        assert len(chunks) == 2 and chunks[-1] == reply, chunks
    finally:
        (brain.GEMINI_API_URL, settings.provider, settings.gemini_api_key,
         settings.gemini_model) = orig
        server.shutdown()


def test_brain_stream_anthropic():
    """Streaming (Claude shape): content_block_delta text_delta events
    accumulate; other event types are ignored."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    reply = ('{"thought": "claude stream", "action": "finish", '
             '"answer": "claude streamed"}')
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            seen["request"] = _json.loads(self.rfile.read(length) or b"{}")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            events = [
                {"type": "message_start", "message": {}},
                {"type": "content_block_start", "index": 0},
                {"type": "content_block_delta", "index": 0,
                 "delta": {"type": "text_delta", "text": reply[:20]}},
                {"type": "content_block_delta", "index": 0,
                 "delta": {"type": "text_delta", "text": reply[20:]}},
                {"type": "message_stop"},
            ]
            for event in events:
                self.wfile.write(
                    f"event: {event['type']}\n"
                    f"data: {_json.dumps(event)}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.02)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.ANTHROPIC_API_URL, settings.provider,
            settings.anthropic_api_key)
    try:
        brain.ANTHROPIC_API_URL = (
            f"http://127.0.0.1:{server.server_address[1]}/v1/messages")
        settings.provider = "anthropic"
        settings.anthropic_api_key = "sk-ant-stream-test-key"
        chunks = []
        out = brain.chat_stream(
            [{"role": "user", "content": "hi"}],
            on_text=chunks.append, timeout=15)
        assert out == reply, out
        assert seen["request"].get("stream") is True, seen["request"]
        assert len(chunks) == 2 and chunks[-1] == reply, chunks
    finally:
        (brain.ANTHROPIC_API_URL, settings.provider,
         settings.anthropic_api_key) = orig
        server.shutdown()


def test_brain_stream_fallback():
    """Streaming unavailable (500 before any text) -> chat_stream
    falls back to the plain chat() call and still returns the reply."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    reply = ('{"thought": "fallback", "action": "finish", '
             '"answer": "plain call worked"}')

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            request = _json.loads(self.rfile.read(length) or b"{}")
            if request.get("stream"):
                body = b"streaming is down"
                self.send_response(500)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = _json.dumps({"choices": [{"message": {
                "role": "assistant", "content": reply}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    orig = (brain.GROQ_API_BASE_URL, settings.provider, settings.groq_api_key)
    try:
        brain.GROQ_API_BASE_URL = (
            f"http://127.0.0.1:{server.server_address[1]}")
        settings.provider = "groq"
        settings.groq_api_key = "gsk-fallback-test-key"
        out = brain.chat_stream(
            [{"role": "user", "content": "hi"}],
            on_text=lambda _t: None, timeout=15)
        assert out == reply, out
    finally:
        (brain.GROQ_API_BASE_URL, settings.provider,
         settings.groq_api_key) = orig
        server.shutdown()


def test_agent_partial_extraction():
    """_visible_partial pulls the user-visible slice out of partial
    JSON: answer for finish replies, thought for tool calls, escapes
    decoded, incomplete escapes held back, nothing before the key."""
    vp = agent._visible_partial
    assert vp("") is None
    assert vp('{"thou') is None
    # Tool call: the thought streams in.
    out = vp('{"thought": "file likh raha hoon')
    assert out == {"kind": "thought", "text": "file likh raha hoon"}, out
    # Finish: the answer wins once it starts.
    out = vp('{"thought": "done", "action": "finish", "answer": "Ho gaya')
    assert out == {"kind": "answer", "text": "Ho gaya"}, out
    # Escapes are decoded; a split escape at the end is held back.
    out = vp('{"action": "finish", "answer": "line1\\nline2 \\"q\\" \\')
    assert out["text"] == 'line1\nline2 "q" ', out
    out = vp('{"action": "finish", "answer": "A\\u0042C')
    assert out["text"] == "ABC", out
    out = vp('{"action": "finish", "answer": "A\\u00')
    assert out["text"] == "A", out
    # Fenced JSON still works (the key search is tolerant).
    out = vp('```json\n{"thought": "plan banaya')
    assert out == {"kind": "thought", "text": "plan banaya"}, out
    # An OTP the model echoes mid-stream is masked, like everywhere.
    out = vp('{"action": "finish", "answer": "Your OTP is 482916')
    assert "482916" not in out["text"], out


def test_agent_streaming_task():
    """The agent loop streams: partials are published to the task
    store while the reply arrives (thought for the tool call, answer
    for finish), the tool still runs, and partial clears on finish."""
    script = [
        '{"thought": "file likhta hoon", "action": "files_write", '
        '"args": {"path": "stream/hello.txt", "content": "streamed"}}',
        '{"thought": "ho gaya", "action": "finish", '
        '"answer": "Streaming task complete."}',
    ]
    calls = {"n": 0}
    published = []

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        return script[min(calls["n"] - 1, len(script) - 1)]

    original_stream = brain.chat_stream
    original_set = agent.task_store.set_partial

    def recording_set(task_id, partial):
        if partial is not None:
            published.append(partial)
        return original_set(task_id, partial)

    brain.chat_stream = _as_stream(stub_chat)
    agent.task_store.set_partial = recording_set
    try:
        task_id = agent.task_store.create("streaming task")
        agent.run_task(task_id, "streaming task: ek file likho")
        task = agent.task_store.get(task_id)
        assert task["status"] == "done", task
        assert task["result"] == "Streaming task complete."
        assert (TMP / "workspace" / "stream" / "hello.txt").read_text() \
            == "streamed"
        assert task["partial"] is None, task
        kinds = [p["kind"] for p in published]
        assert "thought" in kinds, published
        assert "answer" in kinds, published
        assert any("file likhta" in p["text"] for p in published), published
        assert any("Streaming task complete." in p["text"]
                   for p in published), published
    finally:
        brain.chat_stream = original_stream
        agent.task_store.set_partial = original_set


def test_pwa_streaming_wiring():
    """The PWA renders streamed partials: app.js reads task.partial,
    renders the answer with a cursor, polls faster while streaming,
    and the service worker cache is bumped."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    assert "task.partial" in js
    assert "renderPartial" in js
    assert "stream-cursor" in js
    assert "schedulePoll(task.partial ? 350 : 900)" in js
    css = (static / "style.css").read_text()
    assert ".stream-cursor" in css
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"


def test_flutter_streaming_wiring():
    """The Flutter app parses task.partial and shows the streaming
    answer in the working bubble."""
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "partialKind" in api and "partialText" in api
    assert "j['partial']" in api
    chat = (ROOT / "mobile_app" / "lib" / "screens"
            / "chat_screen.dart").read_text()
    assert "msg.partialText" in chat
    assert "task.partialKind == 'answer'" in chat


def test_brain_provider_switch_persists():
    """POST /settings switches the provider + saves its key to .env
    (MODEL_PROVIDER + GROQ_API_KEY), GET /settings reports it masked,
    and switching back to Gemini restores the baseline. A bad provider
    id is a 400."""
    from backend.app.config import settings
    from dotenv import dotenv_values

    client = _client()
    env_file = Path(os.environ["LINDA_ENV_FILE"])
    resp = client.post("/settings", json={
        "provider": "groq",
        "groq_api_key": "gsk-test-key-1234567890",
        "groq_model": "llama-test-model",
    })
    assert resp.status_code == 200, resp.text
    assert settings.provider == "groq"
    assert settings.groq_api_key == "gsk-test-key-1234567890"
    assert settings.groq_model == "llama-test-model"
    data = client.get("/settings").json()
    assert data["provider"] == "groq"
    assert data["provider_label"] == "Groq"
    assert data["model"] == "llama-test-model"
    assert data["groq_key_set"] is True
    assert data["groq_key_masked"].startswith("gsk-")
    assert "gsk-test-key-1234567890" not in client.get("/settings").text
    saved = dotenv_values(str(env_file))
    assert saved.get("MODEL_PROVIDER") == "groq", saved
    assert saved.get("GROQ_API_KEY") == "gsk-test-key-1234567890", saved
    # /health follows the switch.
    assert client.get("/health").json()["provider"] == "groq"
    assert client.get("/health/detailed").json()["provider"] == "groq"
    # Bad provider id is rejected, provider unchanged.
    resp = client.post("/settings", json={"provider": "not-a-provider"})
    assert resp.status_code == 400, resp.text
    assert settings.provider == "groq"
    # Switch back to the test baseline (Gemini + fake key), clearing the
    # Groq key/model again so later tests see a clean slate.
    resp = client.post("/settings", json={
        "provider": "gemini",
        "gemini_api_key": "AIzaSyFakeTestKey1234cdef",
        "groq_api_key": "",
        "groq_model": "llama-3.3-70b-versatile",
    })
    assert resp.status_code == 200, resp.text
    assert settings.provider == "gemini"
    assert settings.gemini_api_key == "AIzaSyFakeTestKey1234cdef"
    assert settings.groq_api_key == ""
    assert settings.groq_model == "llama-3.3-70b-versatile"


def test_brain_wrong_key_fails_cleanly():
    """A wrong key fails cleanly, never retries, and the Settings test
    endpoint reports it as a result (200, ok False) with a useful
    message. No key at all means no HTTP call."""
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    calls = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def _deny(self):
            calls["n"] += 1
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "invalid key"}')

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            self._deny()

        def do_GET(self):
            self._deny()

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    orig = (settings.provider, brain.GROQ_API_BASE_URL, settings.groq_api_key)
    client = _client()
    try:
        brain.GROQ_API_BASE_URL = base
        settings.provider = "groq"
        settings.groq_api_key = "gsk-wrong-key-1234567890"
        # 1. chat(): BrainError, not transient, names the key problem.
        try:
            brain.chat([{"role": "user", "content": "hi"}], timeout=10)
        except brain.BrainError as e:
            assert "key" in str(e).lower(), str(e)
            assert "Groq" in str(e), str(e)
            assert not e.transient, "wrong key must not be transient"
        else:
            raise AssertionError("BrainError was NOT raised for a wrong Groq key")
        assert calls["n"] == 1, calls  # no retry on auth failure
        # 2. Settings test endpoint: same failure as a clean result.
        resp = client.post("/settings/test-provider", json={"provider": "groq"})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is False, data
        assert "rejected" in data["message"].lower(), data
        assert "gsk-wrong-key-1234567890" not in resp.text
        # 3. No key: clean "not set" result, zero HTTP calls.
        before = calls["n"]
        settings.groq_api_key = ""
        resp = client.post("/settings/test-provider", json={"provider": "groq"})
        data = resp.json()
        assert data["ok"] is False and "not set" in data["message"], data
        assert calls["n"] == before, "HTTP call made without a key"
        # 4. Unknown provider: 400, not a crash.
        resp = client.post("/settings/test-provider",
                           json={"provider": "nope"})
        assert resp.status_code == 400, resp.text
    finally:
        (settings.provider, brain.GROQ_API_BASE_URL,
         settings.groq_api_key) = orig
        server.shutdown()


def test_settings_test_provider():
    """POST /settings/test-provider checks the SAVED key of any
    provider: 200 for a good key, a clean rejection for a bad one.
    Groq / OpenRouter / OpenAI / Gemini use the models-list call;
    Claude gets one tiny real call. PWA wiring checked (provider
    dropdown + key field + Test button)."""
    import json as _json
    from http.server import BaseHTTPRequestHandler
    from urllib.parse import parse_qs, urlparse

    from backend.app.config import settings

    calls = {"models": 0, "messages": 0}

    class Handler(BaseHTTPRequestHandler):
        def _ok(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _deny(self):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "bad key"}')

        def do_GET(self):  # /models (Gemini query key / Bearer key)
            calls["models"] += 1
            query = parse_qs(urlparse(self.path).query)
            auth = self.headers.get("Authorization", "")
            key = self.headers.get("x-goog-api-key", "")
            if auth.startswith("Bearer "):
                key = auth[len("Bearer "):]
            if key == "good-test-key-123":
                self._ok(b'{"data": []}')
            else:
                self._deny()

        def do_POST(self):  # /v1/messages (Claude test)
            calls["messages"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            if self.headers.get("x-api-key") == "good-test-key-123":
                body = _json.dumps({"content": [
                    {"type": "text", "text": "OK"}]}).encode()
                self._ok(body)
            else:
                self._deny()

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    client = _client()
    orig = (brain.GEMINI_API_URL, brain.GROQ_API_BASE_URL,
            brain.OPENROUTER_API_BASE_URL, brain.OPENAI_API_BASE_URL,
            brain.ANTHROPIC_API_URL, settings.provider)
    keys_orig = {attr: getattr(settings, attr) for attr in (
        "gemini_api_key", "groq_api_key", "openrouter_api_key",
        "anthropic_api_key", "openai_api_key")}
    try:
        brain.GEMINI_API_URL = base
        brain.GROQ_API_BASE_URL = base
        brain.OPENROUTER_API_BASE_URL = base
        brain.OPENAI_API_BASE_URL = base
        brain.ANTHROPIC_API_URL = base + "/v1/messages"
        for provider, key_attr in (
                ("gemini", "gemini_api_key"),
                ("groq", "groq_api_key"),
                ("openrouter", "openrouter_api_key"),
                ("anthropic", "anthropic_api_key"),
                ("openai", "openai_api_key")):
            setattr(settings, key_attr, "good-test-key-123")
            resp = client.post("/settings/test-provider",
                               json={"provider": provider})
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["ok"] is True, data
            assert data["provider"] == provider, data
            assert "Key works" in data["message"], data
            assert "good-test-key-123" not in resp.text, "key echoed back!"
        # Bad key: rejected, still 200.
        settings.groq_api_key = "bad-test-key-456"
        resp = client.post("/settings/test-provider", json={"provider": "groq"})
        assert resp.json()["ok"] is False, resp.text
        assert "rejected" in resp.json()["message"].lower(), resp.text
        # No provider in the body: tests the ACTIVE provider.
        settings.provider = "openai"
        settings.openai_api_key = "good-test-key-123"
        resp = client.post("/settings/test-provider", json={})
        assert resp.json()["ok"] is True, resp.text
        assert resp.json()["provider"] == "openai", resp.text
    finally:
        (brain.GEMINI_API_URL, brain.GROQ_API_BASE_URL,
         brain.OPENROUTER_API_BASE_URL, brain.OPENAI_API_BASE_URL,
         brain.ANTHROPIC_API_URL, settings.provider) = orig
        for attr, value in keys_orig.items():
            setattr(settings, attr, value)
        server.shutdown()

    # PWA wiring: provider dropdown + key field + Test button + model.
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="setProvider"', 'id="setProviderKey"',
                 'id="testProviderBtn"', 'id="testProviderMsg"',
                 'id="setProviderModel"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("testProviderKey", "/settings/test-provider",
                 "testProviderBtn", "PROVIDER_META", "setProvider",
                 "detectProviderHint"):
        assert want in js, f"app.js missing {want}"


def test_browser_live_view():
    """The in-chat browser live view: live_shot_url() is silent when no
    browser is open, and /browser/shot serves the latest screenshot
    (404 until the first browser step captures one)."""
    from backend.app.config import settings
    from backend.app.tools import browser_tool

    browser_tool.browser_close()
    assert browser_tool.live_shot_url() == ""

    client = _client()
    shots = settings.workspace_dir / "screenshots"
    live = shots / "live.png"
    shots.mkdir(parents=True, exist_ok=True)
    backup = live.read_bytes() if live.exists() else None
    try:
        if live.exists():
            live.unlink()
        resp = client.get("/browser/shot")
        assert resp.status_code == 404, resp.text
        live.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        resp = client.get("/browser/shot")
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("image/png")
        assert resp.content.startswith(b"\x89PNG")
    finally:
        if backup is None:
            live.unlink(missing_ok=True)
        else:
            live.write_bytes(backup)


def test_browser_tool_arg_aliases():
    """Small models guess arg names ("link" for "url"). The browser tool
    wrappers accept the common aliases and, when a required arg is truly
    missing, raise a ValueError that tells the model the correct usage —
    instead of a bare TypeError that wastes the step."""
    from backend.app.tools import browser_tool

    for fn, want in ((browser_tool.browser_open, "url"),
                     (browser_tool.browser_click, "selector"),
                     (browser_tool.browser_type, "selector"),
                     (browser_tool.browser_press, "key")):
        try:
            fn()
        except ValueError as e:
            assert want in str(e), (fn.__name__, str(e))
        else:
            raise AssertionError(f"{fn.__name__}() should need args")


def test_pwa_browser_live_wiring():
    """The browser live view is wired into the shipped PWA + Flutter app:
    mini live card + full-screen overlay in index.html (the old
    screenshot lightbox is gone), updateBrowserLive in app.js, styles
    in style.css, and the Flutter step card shows the shot."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="browserLive"', 'id="browserLiveImg"',
                 'id="browserOverlay"', 'id="browserOverlayImg"',
                 'id="browserPill"'):
        assert want in html, f"index.html missing {want}"
    assert "shotLightbox" not in html, "index.html still has the lightbox"
    js = (static / "app.js").read_text()
    assert "updateBrowserLive" in js, "app.js missing updateBrowserLive"
    assert "steps[j].shot" in js, "app.js does not read step shots"
    css = (static / "style.css").read_text()
    assert ".browser-live" in css, "style.css missing .browser-live"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    assert "fetchShot" in dart, "Flutter missing fetchShot"
    assert "step.shot" in dart, "Flutter step card does not show the shot"


# --- v0.11: in-chat browser panel with Take control ---
class _FakeMouse:
    def __init__(self, calls):
        self.calls = calls

    def click(self, x, y):
        self.calls.append(("click", x, y))

    def wheel(self, dx, dy):
        self.calls.append(("wheel", dx, dy))


class _FakeKeyboard:
    def __init__(self, calls):
        self.calls = calls

    def type(self, text):
        self.calls.append(("type", text))

    def press(self, key):
        self.calls.append(("press", key))


class _FakePage:
    """Minimal stand-in for a Playwright page (panel input tests) —
    records mouse/keyboard/navigation calls, no real browser needed."""

    def __init__(self, url="https://example.com/login",
                 title="Example Login", context=None):
        self.calls = []
        self.mouse = _FakeMouse(self.calls)
        self.keyboard = _FakeKeyboard(self.calls)
        self.url = url
        self._title = title
        self._context = context
        self._closed = False

    def title(self):
        return self._title

    def is_closed(self):
        return self._closed

    def goto(self, url, timeout=None):
        self.calls.append(("goto", url))
        self.url = url
        self._title = ""

    def go_back(self, timeout=None):
        self.calls.append(("go_back",))

    def go_forward(self, timeout=None):
        self.calls.append(("go_forward",))

    def reload(self, timeout=None):
        self.calls.append(("reload",))

    def bring_to_front(self):
        self.calls.append(("bring_to_front",))

    def close(self):
        self.calls.append(("close",))
        self._closed = True
        if self._context is not None and self in self._context.pages:
            self._context.pages.remove(self)

    def wait_for_timeout(self, ms):
        pass

    def screenshot(self, path=None):
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\nfake")


class _FakeContext:
    """Minimal stand-in for a Playwright browser context: an ordered
    page list (the tabs) plus new_page()/close()."""

    def __init__(self, pages=()):
        self.pages = list(pages)
        for page in self.pages:
            page._context = self
        self.closed = False

    def new_page(self):
        page = _FakePage(url="about:blank", title="", context=self)
        self.pages.append(page)
        return page

    def close(self):
        self.closed = True
        for page in self.pages:
            page._closed = True
        self.pages = []


def test_browser_control_state():
    """Take control / give back flips the flag, and live_state() has the
    full-screen panel's shape (open/url/title/user_controlled/tabs/
    active_tab) with no browser open."""
    from backend.app.tools import browser_tool

    session = browser_tool.BrowserSession()
    assert session.is_user_controlled() is False
    state = session.live_state()
    assert set(state) == {"open", "url", "title", "user_controlled",
                          "tabs", "active_tab"}, state
    assert state["open"] is False and state["url"] == "" and state["title"] == ""
    assert state["user_controlled"] is False
    assert state["tabs"] == [] and state["active_tab"] is None

    state = session.take_control()
    assert session.is_user_controlled() is True
    assert state["user_controlled"] is True

    state = session.release_control()
    assert session.is_user_controlled() is False
    assert state["user_controlled"] is False


def test_browser_user_input_forwarding():
    """Panel input (click/type/key/scroll) reaches the page in the
    1280x800 viewport space, and live_state reports the open page."""
    from backend.app.config import settings
    from backend.app.tools import browser_tool

    shots = settings.workspace_dir / "screenshots"
    live = shots / "live.png"
    shots.mkdir(parents=True, exist_ok=True)
    backup = live.read_bytes() if live.exists() else None
    try:
        session = browser_tool.BrowserSession()
        fake = _FakePage()
        session._page = fake

        session.user_click(100, 200)
        session.user_type("hello")
        session.user_key("Enter")
        session.user_scroll(300)
        assert ("click", 100.0, 200.0) in fake.calls, fake.calls
        assert ("type", "hello") in fake.calls, fake.calls
        assert ("press", "Enter") in fake.calls, fake.calls
        assert ("wheel", 0, 300.0) in fake.calls, fake.calls

        state = session.live_state()
        assert state["open"] is True
        assert state["url"] == "https://example.com/login"
        assert state["title"] == "Example Login"
        assert len(state["tabs"]) == 1, state
        tab = state["tabs"][0]
        assert set(tab) == {"id", "url", "title", "active"}, tab
        assert tab["url"] == "https://example.com/login"
        assert tab["title"] == "Example Login" and tab["active"] is True
        assert state["active_tab"] == tab["id"]

        # The module-level dispatcher routes by type and rejects junk.
        browser_tool.browser._page = fake
        try:
            browser_tool.user_input("click", x=5, y=6)
            assert ("click", 5.0, 6.0) in fake.calls, fake.calls
            try:
                browser_tool.user_input("teleport")
            except ValueError:
                pass
            else:
                raise AssertionError("user_input should reject unknown types")
        finally:
            browser_tool.browser._page = None
    finally:
        if backup is None:
            live.unlink(missing_ok=True)
        else:
            live.write_bytes(backup)


def test_browser_panel_endpoints():
    """/browser/state shape, /browser/control take+release, and
    /browser/input rejected (409) while the agent has control."""
    from backend.app.tools import browser_tool

    browser_tool.browser_close()
    client = _client()
    fake = _FakePage()
    try:
        resp = client.get("/browser/state")
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert set(state) == {"open", "url", "title", "user_controlled",
                              "tabs", "active_tab"}, state
        assert state["user_controlled"] is False
        assert state["tabs"] == [] and state["active_tab"] is None

        # Input without control -> 409, and nothing reaches the page.
        browser_tool.browser._page = fake
        resp = client.post("/browser/input",
                           json={"type": "click", "x": 10, "y": 20})
        assert resp.status_code == 409, resp.text
        assert fake.calls == [], fake.calls

        # Take control -> input is forwarded.
        resp = client.post("/browser/control", json={"action": "take"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["user_controlled"] is True
        # The fake page shows up as the one active tab.
        tabs = resp.json()["tabs"]
        assert len(tabs) == 1 and tabs[0]["active"] is True, tabs
        assert resp.json()["active_tab"] == tabs[0]["id"]
        resp = client.post("/browser/input",
                           json={"type": "click", "x": 10, "y": 20})
        assert resp.status_code == 200, resp.text
        assert ("click", 10.0, 20.0) in fake.calls, fake.calls
        resp = client.post("/browser/input",
                           json={"type": "type", "text": "hi"})
        assert resp.status_code == 200, resp.text
        assert ("type", "hi") in fake.calls, fake.calls

        # Give back -> input rejected again.
        resp = client.post("/browser/control", json={"action": "release"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["user_controlled"] is False
        resp = client.post("/browser/input", json={"type": "key", "key": "Enter"})
        assert resp.status_code == 409, resp.text

        # Bad action -> 400 with a plain message.
        resp = client.post("/browser/control", json={"action": "steal"})
        assert resp.status_code == 400, resp.text
    finally:
        browser_tool.browser_close()



def test_browser_tabs_navigation():
    """Full-screen browser tabs + navigation over HTTP with a fake
    page/context (no real Chromium): address-bar resolver rules,
    navigate/back/forward/reload reaching the active tab, new_tab /
    switch_tab / close_tab keeping tabs[] + active_tab honest
    (closing the active tab activates its neighbour, closing the
    last tab opens a fresh blank one), and bad input refused with
    400 (empty address, javascript: scheme, bogus/missing tab id)
    without moving the page."""
    from backend.app.config import settings
    from backend.app.tools import browser_tool

    # Address-bar resolver unit checks.
    resolve = browser_tool._resolve_address_bar
    assert resolve("example.com") == "https://example.com"
    assert resolve("example.com/docs?page=2") == \
        "https://example.com/docs?page=2"
    assert resolve("https://example.com/x") == "https://example.com/x"
    assert resolve("localhost:8000") == "http://localhost:8000"
    assert resolve("127.0.0.1:5173/app") == "http://127.0.0.1:5173/app"
    assert resolve("kaggle") == "https://www.kaggle.com"
    assert resolve("how to cook rice") == \
        "https://duckduckgo.com/?q=how+to+cook+rice"
    assert resolve("about:blank") == "about:blank"
    for bad in ("", "   ", "javascript:alert(1)", "chrome://settings",
                "https://user:pass@example.com/"):
        try:
            resolve(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"address bar accepted {bad!r}")

    browser_tool.browser_close()
    client = _client()
    shots = settings.workspace_dir / "screenshots"
    live = shots / "live.png"
    shots.mkdir(parents=True, exist_ok=True)
    backup = live.read_bytes() if live.exists() else None
    first = _FakePage(url="https://example.com/start", title="Start")
    context = _FakeContext([first])
    try:
        browser_tool.browser._context = context
        browser_tool.browser._page = first

        # Navigation is control-gated like click/type.
        resp = client.post("/browser/input", json={
            "type": "navigate", "text": "example.org"})
        assert resp.status_code == 409, resp.text
        assert first.calls == [], first.calls

        resp = client.post("/browser/control", json={"action": "take"})
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert set(state) == {"open", "url", "title", "user_controlled",
                              "tabs", "active_tab"}, state
        assert len(state["tabs"]) == 1, state
        first_id = state["tabs"][0]["id"]
        assert state["active_tab"] == first_id
        assert state["url"] == "https://example.com/start"

        # Address bar: a bare domain navigates the active tab.
        resp = client.post("/browser/input", json={
            "type": "navigate", "text": "example.org/docs"})
        assert resp.status_code == 200, resp.text
        assert ("goto", "https://example.org/docs") in first.calls
        assert resp.json()["url"] == "https://example.org/docs"
        assert resp.json()["tabs"][0]["url"] == "https://example.org/docs"

        # Back / forward / reload reach the active page.
        for kind, call in (("back", "go_back"), ("forward", "go_forward"),
                           ("reload", "reload")):
            resp = client.post("/browser/input", json={"type": kind})
            assert resp.status_code == 200, resp.text
            assert (call,) in first.calls, first.calls

        # New blank tab becomes active; typing a known site name in
        # its address bar goes to that site's home page.
        resp = client.post("/browser/input", json={"type": "new_tab"})
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert len(state["tabs"]) == 2, state
        second_id = state["active_tab"]
        assert second_id != first_id
        assert [t["active"] for t in state["tabs"]] == [False, True]
        assert state["url"] == "about:blank"
        resp = client.post("/browser/input", json={
            "type": "navigate", "text": "kaggle"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["url"] == "https://www.kaggle.com"
        second = context.pages[-1]
        assert ("goto", "https://www.kaggle.com") in second.calls

        # Switch back to the first tab; url/title follow it.
        resp = client.post("/browser/input", json={
            "type": "switch_tab", "tab_id": first_id})
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert state["active_tab"] == first_id
        assert state["url"] == "https://example.org/docs"
        assert [t["active"] for t in state["tabs"]] == [True, False]

        # Closing the ACTIVE tab activates its neighbour.
        resp = client.post("/browser/input", json={
            "type": "close_tab", "tab_id": first_id})
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert [t["id"] for t in state["tabs"]] == [second_id], state
        assert state["active_tab"] == second_id
        assert state["url"] == "https://www.kaggle.com"
        assert first.is_closed()

        # Bad input: 400 with a plain message, page unmoved.
        for payload in ({"type": "navigate", "text": ""},
                        {"type": "navigate", "text": "   "},
                        {"type": "navigate",
                         "text": "javascript:alert(1)"},
                        {"type": "switch_tab", "tab_id": 999999},
                        {"type": "close_tab", "tab_id": 999999},
                        {"type": "switch_tab"},
                        {"type": "close_tab"}):
            resp = client.post("/browser/input", json=payload)
            assert resp.status_code == 400, (payload, resp.text)
            assert resp.json()["detail"], resp.text
            # (Validation-level 400s carry only the detail; the state
            # check below is the unmoved-page proof either way.)
            state = client.get("/browser/state").json()
            assert state["url"] == "https://www.kaggle.com", state
            assert [t["id"] for t in state["tabs"]] == [second_id], state

        # Closing the LAST tab opens a fresh blank tab — the browser
        # stays usable instead of vanishing.
        resp = client.post("/browser/input", json={
            "type": "close_tab", "tab_id": second_id})
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert len(state["tabs"]) == 1, state
        assert state["tabs"][0]["id"] not in (first_id, second_id)
        assert state["active_tab"] == state["tabs"][0]["id"]
        assert state["url"] == "about:blank"
        assert second.is_closed()

        # Give back: navigation is refused again.
        resp = client.post("/browser/control", json={"action": "release"})
        assert resp.status_code == 200, resp.text
        resp = client.post("/browser/input", json={"type": "back"})
        assert resp.status_code == 409, resp.text
    finally:
        browser_tool.browser_close()
        if backup is None:
            live.unlink(missing_ok=True)
        else:
            live.write_bytes(backup)


def test_pwa_browser_panel_wiring():
    """The interactive browser is wired into the shipped PWA + Flutter
    app: full-screen overlay (tab bar, address bar, minimize/close,
    Take control) in index.html — the old typing row is gone —
    state/control/input calls in app.js, control glow in style.css,
    and the Flutter panel + full-screen view on the same endpoints."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="browserLiveUrl"', 'id="browserLiveStatus"',
                 'id="browserOverlay"', 'id="browserTabs"',
                 'id="browserNewTab"', 'id="browserAddr"',
                 'id="browserBackBtn"', 'id="browserFwdBtn"',
                 'id="browserReloadBtn"', 'id="browserMinBtn"',
                 'id="browserCloseBtn"', 'id="browserControlBtn"',
                 "Take control"):
        assert want in html, f"index.html missing {want}"
    assert "browserTypeRow" not in html, "index.html still has the type row"
    js = (static / "app.js").read_text()
    for want in ("/browser/state", "/browser/control", "/browser/input",
                 "Give back to Linda", "You have control"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".browser-live.controlled" in css, "style.css missing control glow"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    for want in ("BrowserState", "BrowserTab", "_BrowserFullScreen",
                 "browserControl", "browserInput",
                 "Take control", "Give back to Linda"):
        assert want in dart, f"Flutter missing {want}"
    assert "Type into the browser" not in dart, \
        "Flutter still has the old type-into-browser row"


def test_agent_loop_stop_flag():
    """The panel's "Stop task" path at the agent level: a stub brain
    that would keep calling tools forever is stopped mid-loop via
    request_stop_all(); the task ends cleanly as "stopped" with the
    stop message, and a fresh task is never pre-stopped."""
    step1_done = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        if calls["n"] == 1:
            step1_done.set()
            return ('{"thought": "t", "action": "files_write", '
                    '"args": {"path": "panel-stop/x.txt", "content": "x"}}')
        release.wait(timeout=15)
        # Would keep working forever if the loop didn't honour stop.
        return ('{"thought": "t", "action": "files_write", '
                '"args": {"path": "panel-stop/y.txt", "content": "y"}}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = agent.task_store.create("panel stop loop test")
        # A fresh task carries no stop flag.
        assert not agent.task_store.stop_requested(task_id)
        thread = threading.Thread(
            target=agent.run_task, args=(task_id, "panel stop loop test"),
            daemon=True)
        thread.start()
        assert step1_done.wait(timeout=10), "agent never started step 1"
        time.sleep(0.5)  # let the loop reach step 2 (blocked in brain)
        flagged = agent.task_store.request_stop_all()
        assert flagged == [task_id], flagged
        release.set()
        thread.join(timeout=15)
        assert not thread.is_alive(), "agent loop did not exit after stop"
        task = agent.task_store.get(task_id)
        assert task["status"] == "stopped", task
        assert "Task stopped" in (task["result"] or ""), task
        # The flag is consumed — it can't leak into the next task.
        assert not agent.task_store.stop_requested(task_id)
    finally:
        brain.chat_stream = original
        release.set()


def test_stop_feedback_message():
    """Stop button feedback (backlog #14): when a task is stopped after
    completing one tool step, the final message must plainly say it was
    stopped AND name the completed step. When stopped before any step,
    it must say no steps were completed."""
    step1_done = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        if calls["n"] == 1:
            step1_done.set()
            return ('{"thought": "t", "action": "files_write", '
                    '"args": {"path": "stop-feedback/hello.txt", '
                    '"content": "hello"}}')
        release.wait(timeout=15)
        return ('{"thought": "t", "action": "files_write", '
                '"args": {"path": "stop-feedback/second.txt", '
                '"content": "second"}}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = agent.task_store.create("stop feedback test")
        thread = threading.Thread(
            target=agent.run_task, args=(task_id, "stop feedback test"),
            daemon=True)
        thread.start()
        assert step1_done.wait(timeout=10), "agent never started step 1"
        time.sleep(0.5)  # let step 1 tool run + loop reach step 2
        agent.task_store.request_stop(task_id)
        release.set()
        thread.join(timeout=15)
        assert not thread.is_alive(), "agent loop did not exit after stop"
        task = agent.task_store.get(task_id)
        assert task["status"] == "stopped", task
        result = task["result"] or ""
        # Must say it was stopped by user.
        assert "stopped by user" in result.lower(), result
        # Must mention the completed step (files_write + path).
        assert "files_write" in result, result
        assert "hello.txt" in result, result
        # Must say nothing else was run.
        assert "Nothing else was run" in result, result
    finally:
        brain.chat_stream = original
        release.set()


def test_browser_stop_endpoint():
    """POST /browser/stop: clean no-op when nothing runs, and it stops
    a running task (the panel doesn't know the task id)."""
    client = _client()
    resp = client.post("/browser/stop")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is False and data["stopped"] == 0, data
    assert data["message"], data

    step1_done = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        if calls["n"] == 1:
            step1_done.set()
            return ('{"thought": "t", "action": "files_write", '
                    '"args": {"path": "panel-stop2/x.txt", "content": "x"}}')
        release.wait(timeout=15)
        return '{"thought": "t", "action": "finish", "answer": "done"}'

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        resp = client.post("/chat", json={"message": "browser stop test"})
        assert resp.status_code == 200, resp.text
        task_id = resp.json()["task_id"]
        assert step1_done.wait(timeout=10), "agent never started step 1"
        time.sleep(0.5)  # let the loop reach step 2 (blocked in brain)
        resp = client.post("/browser/stop")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is True and data["stopped"] == 1, data
        release.set()
        task = None
        for _ in range(50):
            task = client.get(f"/tasks/{task_id}").json()
            if task["status"] in ("stopped", "done", "error"):
                break
            time.sleep(0.2)
        assert task is not None and task["status"] == "stopped", task
        assert "Task stopped" in (task["result"] or ""), task
    finally:
        brain.chat_stream = original
        release.set()


def test_browser_panel_buttons_wiring():
    """The panel's three buttons are wired everywhere: "Open browser"
    + "Stop task" next to "Take control" in the served HTML, the
    /browser/stop call + overlay open in app.js, the service-worker
    cache bumped to v34, and the same three buttons + browserStop()
    in the Flutter app."""
    client = _client()
    resp = client.get("/")
    assert resp.status_code == 200, resp.text
    for want in ('id="browserOpenBtn"', 'id="browserStopBtn"',
                 'id="browserControlBtn"',
                 "Open browser", "Stop task", "Take control"):
        assert want in resp.text, f"served index.html missing {want}"
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("/browser/stop", "browserOpenBtn", "browserStopBtn",
                 "syncBrowserStopBtn"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".btn-open", ".browser-stop-btn",
                 ".browser-control-btn"):
        assert want in css, f"style.css missing {want}"
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    for want in ("Open browser", "Stop task", "browserStop",
                 "/browser/stop"):
        assert want in dart, f"Flutter missing {want}"


def test_pwa_copy_button():
    """Every chat bubble carries a copy button (PWA): addBubble attaches
    it for both roles, the click copies via the Clipboard API with a
    textarea fallback for plain-http LAN access, the icon flips to a
    check as feedback, and the final text is stashed on the bubble
    (copyText) at send/finish/history time."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("attachCopyButton", "copyBubbleText", "copyTextFallback",
                 "navigator.clipboard", "dataset.copyText",
                 'attachCopyButton(msg, bubble'):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".copy-btn" in css, "style.css missing .copy-btn"


def test_pwa_message_timestamps():
    """Every bubble shows an HH:MM time under it (PWA): addBubble
    appends a .msg-time element, history messages pass their stored
    created_at (UTC ISO from SQLite), fresh ones use render time, and
    the CSS wraps the time onto its own subtle line under the bubble."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("formatMsgTime", "msg-time", "m.created_at"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".msg-time" in css, "style.css missing .msg-time"
    assert "flex-wrap: wrap" in css, "style.css .msg does not wrap the time under the bubble"


def test_pwa_new_chat_shortcut():
    """Ctrl+K (Cmd+K on Mac) starts a new chat from anywhere (PWA):
    the keydown handler checks ctrlKey/metaKey + "k" and calls the
    same newConversation() as the buttons, and the shortcut is hinted
    in the header button's title + next to the Chats modal button."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("e.ctrlKey || e.metaKey", 'e.key === "k"', "newConversation()"):
        assert want in js, f"app.js missing {want}"
    html = (static / "index.html").read_text()
    assert "New chat (Ctrl+K)" in html, "index.html missing shortcut hint"
    assert "kbd-hint" in html, "index.html missing kbd hint chip"
    css = (static / "style.css").read_text()
    assert ".kbd-hint" in css, "style.css missing .kbd-hint"


def test_pwa_retry_button():
    """A failed/error agent reply carries a retry button (PWA) that
    re-sends the last user message: addBubble attaches it (hidden) on
    agent messages; finishTaskUI, the send-failure path and history
    rendering unhide it only for error replies; the click re-sends that bubble's own
    user message (dataset.retryText, not the newest one) and is
    blocked while a task runs.
    History restore also seeds lastUserText so retry works after a
    reload."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("attachRetryButton", "lastUserText",
                 "sendMessage(retryText)", "dataset.retryText", ".retry-btn",
                 'task.status === "error"'):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".retry-btn" in css, "style.css missing .retry-btn"


# --- v0.6: messaging (official Meta APIs, mock payloads only) ---
def test_messaging_webhook_verification():
    """Meta's GET handshake: correct verify token -> challenge echoed
    as plain text; wrong token / wrong mode / no token configured
    -> 403."""
    from backend.app.config import settings
    client = _client()
    orig_wa = settings.whatsapp_verify_token
    orig_ig = settings.instagram_verify_token
    try:
        settings.whatsapp_verify_token = "test-verify-token-wa"
        settings.instagram_verify_token = "test-verify-token-ig"
        resp = client.get("/webhook/whatsapp", params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token-wa",
            "hub.challenge": "CHALLENGE123",
        })
        assert resp.status_code == 200 and resp.text == "CHALLENGE123", resp.text
        resp = client.get("/webhook/instagram", params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token-ig",
            "hub.challenge": "IGCHALLENGE9",
        })
        assert resp.status_code == 200 and resp.text == "IGCHALLENGE9", resp.text
        # Wrong token -> 403.
        resp = client.get("/webhook/whatsapp", params={
            "hub.mode": "subscribe",
            "hub.verify_token": "nope-wrong",
            "hub.challenge": "CHALLENGE123",
        })
        assert resp.status_code == 403, resp.text
        # Wrong mode -> 403.
        resp = client.get("/webhook/whatsapp", params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": "test-verify-token-wa",
            "hub.challenge": "CHALLENGE123",
        })
        assert resp.status_code == 403, resp.text
        # No verify token configured -> 403 (can't verify without one).
        settings.whatsapp_verify_token = ""
        resp = client.get("/webhook/whatsapp", params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token-wa",
            "hub.challenge": "CHALLENGE123",
        })
        assert resp.status_code == 403, resp.text
    finally:
        settings.whatsapp_verify_token = orig_wa
        settings.instagram_verify_token = orig_ig


def test_messaging_signature_and_parse():
    """HMAC-SHA256 signature: valid passes, bad/missing fails, empty
    secret fails. Parsers keep text messages and ignore statuses,
    echoes, images and malformed input."""
    import hashlib
    import hmac

    from backend.app.messaging import instagram, signature, whatsapp
    body = b'{"object":"whatsapp_business_account","entry":[]}'
    secret = "test-app-secret-123"
    good = "sha256=" + hmac.new(
        secret.encode(), body, hashlib.sha256).hexdigest()
    assert signature.verify_signature(body, good, secret) is True
    assert signature.verify_signature(body, "sha256=" + "0" * 64,
                                      secret) is False
    assert signature.verify_signature(body, None, secret) is False
    assert signature.verify_signature(body, "not-a-signature",
                                      secret) is False
    assert signature.verify_signature(body, good, "") is False

    # WhatsApp: text kept, image + statuses ignored.
    payload = {"object": "whatsapp_business_account", "entry": [
        {"id": "123", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"phone_number_id": "999"},
            "messages": [
                {"from": "919999999999", "id": "wamid.text1",
                 "timestamp": "1700000000", "type": "text",
                 "text": {"body": "hello bhai"}},
                {"from": "919999999999", "id": "wamid.img1",
                 "timestamp": "1700000001", "type": "image",
                 "image": {"id": "x"}},
            ],
            "statuses": [{"id": "wamid.text1", "status": "delivered"}],
        }}]}]}
    parsed = whatsapp.parse_webhook(payload)
    assert len(parsed) == 1, parsed
    assert parsed[0]["message_id"] == "wamid.text1"
    assert parsed[0]["contact_id"] == "919999999999"
    assert parsed[0]["text"] == "hello bhai"
    assert parsed[0]["timestamp"] == 1700000000.0
    assert whatsapp.parse_webhook({}) == []
    # A message without an id is dropped (dedupe needs the id).
    no_id = {
        "entry": [{
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "messages": [{
                        "from": "91", "id": "", "timestamp": "1",
                        "type": "text", "text": {"body": "no id"},
                    }],
                },
            }],
        }],
    }
    assert whatsapp.parse_webhook(no_id) == []

    # Instagram: text kept, echo + delivery ignored, ms -> seconds.
    ig = {"object": "instagram", "entry": [{"id": "ig1", "messaging": [
        {"sender": {"id": "USER1"}, "recipient": {"id": "PAGE1"},
         "timestamp": 1700000000000,
         "message": {"mid": "m.text1", "text": "namaste"}},
        {"sender": {"id": "PAGE1"}, "recipient": {"id": "USER1"},
         "timestamp": 1700000001000,
         "message": {"mid": "m.echo1", "text": "echo", "is_echo": True}},
        {"sender": {"id": "USER1"}, "recipient": {"id": "PAGE1"},
         "timestamp": 1700000002000,
         "delivery": {"mids": ["m.text1"]}},
    ]}]}
    parsed = instagram.parse_webhook(ig)
    assert len(parsed) == 1, parsed
    assert parsed[0]["message_id"] == "m.text1"
    assert parsed[0]["contact_id"] == "USER1"
    assert parsed[0]["timestamp"] == 1700000000.0
    assert instagram.parse_webhook({}) == []


def test_messaging_autoreply_engine():
    """The engine with a stub brain + stub sender (no live calls):
    fresh message -> replied; same id again -> duplicate (one send);
    25h-old message -> outside window; platform OFF / unconfigured ->
    skipped; 30 replies in the last hour -> rate-limited; Instagram
    path works the same way."""
    import time

    from backend.app.config import settings
    from backend.app.messaging import autoreply, store

    orig = (settings.whatsapp_token, settings.whatsapp_phone_number_id)
    orig_enabled = store.get_platform_enabled("whatsapp")
    sent = []

    def stub_chat(messages, temperature=0.2, timeout=180):
        # Persona prompt present, history passed through.
        assert messages[0]["role"] == "system"
        assert "same language and script" in messages[0]["content"]
        assert messages[-1]["role"] == "user"
        return "Haan bhai, ho jayega!"

    def stub_send(platform, contact_id, text):
        sent.append((platform, contact_id, text))
        return "sent-id-1"

    try:
        store.set_platform_enabled("whatsapp", True)  # v0.7: store, not settings
        settings.whatsapp_token = "fake-test-token-1234567890"
        settings.whatsapp_phone_number_id = "999888777666555"
        now = time.time()

        # 1. Fresh message -> replied, history records both turns.
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e1", "919999999999", "hello", now,
            chat_fn=stub_chat, send_fn=stub_send)
        assert out["action"] == "replied", out
        assert len(sent) == 1 and sent[0][2] == "Haan bhai, ho jayega!"
        hist = store.get_history("whatsapp", "919999999999")
        assert [h["role"] for h in hist] == ["user", "assistant"], hist

        # 2. Same message id again -> duplicate, no second send.
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e1", "919999999999", "hello", now,
            chat_fn=stub_chat, send_fn=stub_send)
        assert out == {"action": "skipped", "reason": "duplicate"}, out
        assert len(sent) == 1

        # 3. 25h-old message -> outside window, no send.
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e2", "918888888888", "old hello",
            now - 25 * 3600, chat_fn=stub_chat, send_fn=stub_send)
        assert out["reason"] == "outside_24h_window", out
        assert len(sent) == 1

        # 4. Platform OFF -> skipped, no send.
        store.set_platform_enabled("whatsapp", False)
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e3", "919999999999", "hello?", now,
            chat_fn=stub_chat, send_fn=stub_send)
        assert out["reason"] == "platform_off_or_unconfigured", out
        assert len(sent) == 1
        store.set_platform_enabled("whatsapp", True)

        # 5. Unconfigured (no token) -> skipped, no send.
        settings.whatsapp_token = ""
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e4", "919999999999", "hello?", now,
            chat_fn=stub_chat, send_fn=stub_send)
        assert out["reason"] == "platform_off_or_unconfigured", out
        assert len(sent) == 1
        settings.whatsapp_token = "fake-test-token-1234567890"

        # 6. Rate limit: 30 replies in the last hour -> 31st skipped.
        for i in range(30):
            store.record_message("whatsapp", "917777777777", "assistant",
                                 f"r{i}")
        out = autoreply.handle_incoming(
            "whatsapp", "wamid.e5", "917777777777", "hello?", now,
            chat_fn=stub_chat, send_fn=stub_send)
        assert out["reason"] == "rate_limited", out
        assert len(sent) == 1

        # 7. Instagram path works the same way.
        orig_ig = (settings.instagram_token, settings.instagram_page_id)
        orig_ig_enabled = store.get_platform_enabled("instagram")
        try:
            store.set_platform_enabled("instagram", True)
            settings.instagram_token = "fake-ig-token-1234567890"
            settings.instagram_page_id = "111222333444555"
            out = autoreply.handle_incoming(
                "instagram", "m.e1", "IGUSER1", "hi", now,
                chat_fn=stub_chat, send_fn=stub_send)
            assert out["action"] == "replied", out
            assert sent[-1][0] == "instagram"
        finally:
            (settings.instagram_token,
             settings.instagram_page_id) = orig_ig
            store.set_platform_enabled("instagram", orig_ig_enabled)
    finally:
        (settings.whatsapp_token,
         settings.whatsapp_phone_number_id) = orig
        store.set_platform_enabled("whatsapp", orig_enabled)


def test_messaging_send_ignores_proxy_env():
    """Real send_text calls (WhatsApp + Instagram) against a local stub
    Meta server, with a bracketed-IPv6 NO_PROXY entry in the env.
    httpx with trust_env=True crashes Client construction on that
    ("Invalid port: ':1]'") — the messaging clients must pass
    trust_env=False like brain.py does. Regression test: before the
    fix, every send died before any request was made."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.messaging import instagram, whatsapp

    sent = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = _json.loads(self.rfile.read(length) or b"{}")
            sent.append((self.path, body))
            if body.get("messaging_product"):
                payload = {"messages": [{"id": "wamid.stub1"}]}
            else:
                payload = {"message_id": "mid.stub1"}
            data = _json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = _start_stub(Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    orig = (whatsapp.GRAPH_BASE, instagram.GRAPH_BASE,
            os.environ.get("NO_PROXY"), os.environ.get("no_proxy"))
    try:
        whatsapp.GRAPH_BASE = base
        instagram.GRAPH_BASE = base
        # The exact shape that crashed httpx client construction.
        os.environ["NO_PROXY"] = "localhost,127.0.0.1,[::1]"
        os.environ["no_proxy"] = "localhost,127.0.0.1,[::1]"
        assert whatsapp.send_text("919999999999", "hello",
                                  "tok", "12345") == "wamid.stub1"
        assert instagram.send_text("IGUSER1", "hi",
                                   "tok", "67890") == "mid.stub1"
        assert len(sent) == 2, sent
        assert sent[0][1]["text"]["body"] == "hello"
        assert sent[1][1]["message"]["text"] == "hi"
    finally:
        whatsapp.GRAPH_BASE, instagram.GRAPH_BASE = orig[0], orig[1]
        for name, value in (("NO_PROXY", orig[2]), ("no_proxy", orig[3])):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        server.shutdown()


def test_messaging_webhook_end_to_end():
    """Full path with mock payloads: POST a WhatsApp webhook (valid
    signature) -> 200 and exactly one send; POST the same payload again
    -> still one send (dedupe through the real path); bad signature ->
    403 and no send; no app secret configured while auto-reply is ON
    -> 403 and no send (fail closed, fix15: an unsigned delivery must
    never trigger a reply from the owner's account). Brain + send are stubbed —
    no live Meta call."""
    import hashlib
    import hmac
    import json as _json
    import time

    from backend.app.config import settings
    from backend.app.messaging import autoreply, store, webhooks, whatsapp

    client = _client()
    orig = (settings.whatsapp_token,
            settings.whatsapp_phone_number_id, settings.whatsapp_app_secret)
    orig_enabled = store.get_platform_enabled("whatsapp")
    sent = []
    orig_dispatch = webhooks._dispatch
    orig_send = whatsapp.send_text
    orig_chat = brain.chat

    def sync_dispatch(platform, message):
        autoreply.handle_incoming(
            platform, message["message_id"], message["contact_id"],
            message["text"], message["timestamp"])

    def stub_send(to, text, token, phone_number_id, timeout=30):
        sent.append((to, text))
        return "wamid.sent1"

    def stub_chat(messages, temperature=0.2, timeout=180):
        return "Bilkul, kar deta hoon!"

    try:
        store.set_platform_enabled("whatsapp", True)  # v0.7: store, not settings
        settings.whatsapp_token = "fake-test-token-1234567890"
        settings.whatsapp_phone_number_id = "999888777666555"
        settings.whatsapp_app_secret = "test-app-secret-123"
        webhooks._dispatch = sync_dispatch
        whatsapp.send_text = stub_send
        brain.chat = stub_chat

        payload = {"object": "whatsapp_business_account", "entry": [
            {"id": "123", "changes": [{"field": "messages", "value": {
                "messaging_product": "whatsapp",
                "messages": [
                    {"from": "916666666666", "id": "wamid.e2e1",
                     "timestamp": str(int(time.time())), "type": "text",
                     "text": {"body": "bhai kal milte hain?"}},
                ],
            }}]}]}
        raw = _json.dumps(payload).encode()
        good_sig = "sha256=" + hmac.new(
            b"test-app-secret-123", raw, hashlib.sha256).hexdigest()

        # Valid signature -> 200, one send.
        resp = client.post("/webhook/whatsapp", content=raw, headers={
            "X-Hub-Signature-256": good_sig,
            "Content-Type": "application/json",
        })
        assert resp.status_code == 200, resp.text
        assert len(sent) == 1, sent
        assert sent[0][0] == "916666666666"
        assert sent[0][1] == "Bilkul, kar deta hoon!"

        # Same delivery again (Meta redelivery) -> 200, still one send.
        resp = client.post("/webhook/whatsapp", content=raw, headers={
            "X-Hub-Signature-256": good_sig,
            "Content-Type": "application/json",
        })
        assert resp.status_code == 200, resp.text
        assert len(sent) == 1, sent

        # Bad signature -> 403, no send.
        resp = client.post("/webhook/whatsapp", content=raw, headers={
            "X-Hub-Signature-256": "sha256=" + "0" * 64,
            "Content-Type": "application/json",
        })
        assert resp.status_code == 403, resp.text
        assert len(sent) == 1, sent

        # No app secret + auto-reply ON -> refused, no send (fix15
        # fail-closed; previously accepted with a warning, which let
        # anyone forge a message and trigger a reply).
        settings.whatsapp_app_secret = ""
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["id"] = \
            "wamid.e2e2"
        raw2 = _json.dumps(payload).encode()
        resp = client.post("/webhook/whatsapp", content=raw2, headers={
            "Content-Type": "application/json",
        })
        assert resp.status_code == 403, resp.text
        assert len(sent) == 1, sent
    finally:
        (settings.whatsapp_token, settings.whatsapp_phone_number_id,
         settings.whatsapp_app_secret) = orig
        store.set_platform_enabled("whatsapp", orig_enabled)
        webhooks._dispatch = orig_dispatch
        whatsapp.send_text = orig_send
        brain.chat = orig_chat


def test_messaging_chat_control():
    """v0.7: messaging is controlled from chat, not Settings.
    (a) set_messaging("instagram", True) with a configured token+page
    persists + enables; set_messaging(..., False) disables; status
    reports it. (b) enabling without a token returns the one-time
    secure-box blocker, does NOT enable, and records a pending
    request. (c) the Settings UI has no messaging fields anywhere
    (PWA modal, PWA JS, Flutter settings screen, GET /settings);
    POST /settings with a whatsapp_token is ignored. The secure-box
    UI is wired in the PWA + Flutter chat, and the system prompt
    tells the brain about chat control."""
    from backend.app.agent import SYSTEM_PROMPT
    from backend.app.config import settings
    from backend.app.messaging import store
    from backend.app.tools import messaging_tool

    client = _client()
    orig = (settings.instagram_token, settings.instagram_page_id,
            settings.instagram_verify_token, settings.instagram_app_secret,
            settings.whatsapp_token, settings.whatsapp_phone_number_id,
            settings.whatsapp_verify_token, settings.whatsapp_app_secret)
    orig_ig = store.get_platform_enabled("instagram")
    orig_wa = store.get_platform_enabled("whatsapp")
    try:
        # --- (a) enable with everything configured -> clean confirm ---
        settings.instagram_token = "EAAFakeIGToken1234567890"
        settings.instagram_page_id = "111222333444555"
        settings.instagram_verify_token = "fake-verify-ig-1"
        settings.instagram_app_secret = "fake-secret-ig-12345"
        msg = messaging_tool.set_messaging("instagram", True)
        assert msg.startswith("Done"), msg
        assert "without asking you" in msg, msg
        assert store.get_platform_enabled("instagram") is True
        status = messaging_tool.get_messaging_status()
        assert "Instagram: ON" in status, status
        # Aliases work too (small local models vary).
        msg = messaging_tool.set_messaging("insta", False)
        assert "is now off" in msg, msg
        assert store.get_platform_enabled("instagram") is False
        assert "Instagram: OFF" in messaging_tool.get_messaging_status()

        # --- (a2) enable with verify token missing -> still enables,
        # but records a pending request for the webhook fields. ---
        settings.instagram_verify_token = ""
        settings.instagram_app_secret = ""
        msg = messaging_tool.set_messaging("instagram", True)
        assert "Done" in msg and "verify token" in msg, msg
        assert store.get_platform_enabled("instagram") is True
        pending = store.get_pending_credential("instagram")
        assert pending is not None and "verify_token" in pending, pending
        store.clear_pending_credential("instagram")
        messaging_tool.set_messaging("instagram", False)

        # --- (b) enable without a token -> blocker, not enabled,
        # pending request recorded for the secure box. ---
        settings.whatsapp_token = ""
        settings.whatsapp_phone_number_id = ""
        settings.whatsapp_verify_token = ""
        settings.whatsapp_app_secret = ""
        msg = messaging_tool.set_messaging("whatsapp", True)
        assert "WHATSAPP_TOKEN" in msg, msg
        assert "WHATSAPP_PHONE_NUMBER_ID" in msg, msg
        assert "secure box" in msg, msg
        assert "Never type a token in a chat message" in msg, msg
        assert store.get_platform_enabled("whatsapp") is False
        pending = store.get_pending_credential("whatsapp")
        assert pending is not None, "no pending secure-box request"
        assert "token" in pending and "target_id" in pending, pending
        # Unknown platform -> plain-language nudge, no crash.
        msg = messaging_tool.set_messaging("telegram", True)
        assert "Couldn't understand the platform" in msg, msg

        # --- (c) Settings has no messaging fields anywhere. ---
        static = ROOT / "backend" / "static"
        html = (static / "index.html").read_text()
        js = (static / "app.js").read_text()
        css = (static / "style.css").read_text()
        # Field identifiers from the removed v0.6 Settings section.
        gone_ids = ("setWhatsapp", "setInstagram", "msgWhatsapp",
                    "msgInstagram", "whatsapp_enabled",
                    "instagram_enabled", "whatsapp_token",
                    "instagram_token", "whatsapp_phone_number_id",
                    "instagram_page_id")
        for text, where in ((html, "index.html"), (js, "app.js")):
            for gone in gone_ids:
                assert gone not in text, f"{where} still has {gone}"
        dart_settings = (ROOT / "mobile_app" / "lib" / "screens"
                         / "settings_screen.dart").read_text()
        for gone in ("whatsapp_token", "instagram_token", "whatsappEnabled",
                     "instagramEnabled", "_waTokenCtrl", "_igTokenCtrl"):
            assert gone not in dart_settings, \
                f"Flutter settings still has {gone}"
        data = client.get("/settings").json()
        leaked = [k for k in data
                  if k.startswith(("whatsapp_", "instagram_"))]
        assert not leaked, f"GET /settings still has messaging keys: {leaked}"
        # POST /settings with a messaging key is ignored: the unknown
        # key is dropped, nothing is saved (400 = "nothing to change").
        resp = client.post("/settings", json={
            "whatsapp_token": "EAAIgnoredToken1234567890"})
        assert resp.status_code == 400, resp.text
        assert "Nothing to change" in resp.json()["detail"], resp.text
        assert settings.whatsapp_token == "", settings.whatsapp_token

        # --- secure-box UI wiring (PWA + Flutter chat) ---
        for want in ("secure-card", "checkMessagingPending",
                     "/messaging/pending", "/messaging/credentials"):
            assert want in js, f"app.js missing {want}"
        assert ".secure-card" in css, "style.css missing .secure-card"
        dart_chat = (ROOT / "mobile_app" / "lib" / "screens"
                     / "chat_screen.dart").read_text()
        assert "_SecureCredentialCard" in dart_chat
        assert "getMessagingPending" in dart_chat
        dart_api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
        assert "saveMessagingCredentials" in dart_api
        assert "MessagingPending" in dart_api
        icons_dir = ROOT / "mobile_app" / "assets" / "icons"
        assert (icons_dir / "lock.svg").is_file(), "missing lock icon"
        # The system prompt tells the brain about chat control.
        assert "set_messaging" in SYSTEM_PROMPT
        assert "secure box" in SYSTEM_PROMPT.lower()
    finally:
        (settings.instagram_token, settings.instagram_page_id,
         settings.instagram_verify_token, settings.instagram_app_secret,
         settings.whatsapp_token, settings.whatsapp_phone_number_id,
         settings.whatsapp_verify_token, settings.whatsapp_app_secret) = orig
        store.set_platform_enabled("instagram", orig_ig)
        store.set_platform_enabled("whatsapp", orig_wa)
        store.clear_pending_credential("instagram")
        store.clear_pending_credential("whatsapp")


def test_messaging_secure_credentials():
    """v0.7 secure box: POST /messaging/credentials saves to .env,
    returns masked previews only (full values never in the response),
    auto-enables when token+id are complete; bad values are 400s.
    GET /messaging/pending lists the request after a failed enable
    and is empty once everything is saved."""
    from dotenv import dotenv_values

    from backend.app.config import settings
    from backend.app.messaging import store
    from backend.app.tools import messaging_tool

    client = _client()
    env_file = Path(os.environ["LINDA_ENV_FILE"])
    orig = (settings.whatsapp_token, settings.whatsapp_phone_number_id,
            settings.whatsapp_verify_token, settings.whatsapp_app_secret)
    orig_enabled = store.get_platform_enabled("whatsapp")
    try:
        settings.whatsapp_token = ""
        settings.whatsapp_phone_number_id = ""
        settings.whatsapp_verify_token = ""
        settings.whatsapp_app_secret = ""
        store.set_platform_enabled("whatsapp", False)
        store.clear_pending_credential("whatsapp")

        # A failed enable (no token) makes /messaging/pending list it.
        messaging_tool.set_messaging("whatsapp", True)
        resp = client.get("/messaging/pending")
        assert resp.status_code == 200, resp.text
        pending = resp.json()["pending"]
        assert len(pending) == 1, pending
        assert pending[0]["platform"] == "whatsapp"
        assert "token" in pending[0]["fields"]
        assert "target_id" in pending[0]["fields"]

        # Bad values -> 400 with an English message, nothing saved.
        for bad in ({"token": "short"},
                    {"token": "has space in it"},
                    {"target_id": "has space"},
                    {"verify_token": "x"},
                    {"platform": "telegram"}):
            if "platform" in bad:
                payload = {"platform": "telegram",
                           "values": {"token": "x" * 20}}
            else:
                payload = {"platform": "whatsapp", "values": bad}
            resp = client.post("/messaging/credentials", json=payload)
            assert resp.status_code == 400, \
                f"{bad} -> {resp.status_code} {resp.text}"
            assert resp.json()["detail"], resp.text
        assert settings.whatsapp_token == ""

        # Save token+id+verify via the secure box -> auto-enabled.
        resp = client.post("/messaging/credentials", json={
            "platform": "whatsapp",
            "values": {
                "token": "EAAFakeSecureBoxToken1234567890",
                "target_id": "999888777666555",
                "verify_token": "fake-verify-secure-1",
            }})
        assert resp.status_code == 200, resp.text
        body = resp.text
        assert "EAAFakeSecureBoxToken1234567890" not in body, "TOKEN LEAKED"
        assert "fake-verify-secure-1" not in body, "VERIFY TOKEN LEAKED"
        data = resp.json()
        assert data["enabled"] is True, data
        assert data["still_missing"] == ["app_secret"], data
        assert data["saved"] == ["token", "target_id", "verify_token"], data
        masked = data["masked"]["token"]
        assert masked.startswith("EAAF"), masked
        assert masked.endswith("7890"), masked
        assert "•" in masked, masked
        assert settings.whatsapp_token == "EAAFakeSecureBoxToken1234567890"
        assert settings.whatsapp_phone_number_id == "999888777666555"
        assert store.get_platform_enabled("whatsapp") is True
        saved = dotenv_values(str(env_file))
        assert saved.get("WHATSAPP_TOKEN") == \
            "EAAFakeSecureBoxToken1234567890", saved
        assert saved.get("WHATSAPP_PHONE_NUMBER_ID") == "999888777666555"

        # The reply says plainly it is NOT ready without the app
        # secret (required — deliveries are refused without it).
        assert "optional" not in data["message"], data
        assert "not ready" in data["message"], data
        assert "app secret" in data["message"], data

        # Pending now lists only the app_secret (still missing).
        resp = client.get("/messaging/pending")
        pending = resp.json()["pending"]
        assert len(pending) == 1, pending
        assert pending[0]["fields"] == ["app_secret"], pending

        # Save the last field -> pending is empty.
        resp = client.post("/messaging/credentials", json={
            "platform": "whatsapp",
            "values": {"app_secret": "fake-app-secret-secure-12345"}})
        assert resp.status_code == 200, resp.text
        assert "fake-app-secret-secure-12345" not in resp.text
        assert resp.json()["still_missing"] == [], resp.text
        resp = client.get("/messaging/pending")
        assert resp.json()["pending"] == [], resp.text
    finally:
        (settings.whatsapp_token, settings.whatsapp_phone_number_id,
         settings.whatsapp_verify_token,
         settings.whatsapp_app_secret) = orig
        store.set_platform_enabled("whatsapp", orig_enabled)
        store.clear_pending_credential("whatsapp")


# --- v0.8: Gmail (stubbed service — no live Google calls) ---
import base64  # noqa: E402
from datetime import datetime, timezone  # noqa: E402


def _b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def _raw_msg(mid, sender, subject, body, ms, kind="plain"):
    """Build a Gmail API messages.get payload. kind: 'plain' (single
    text/plain part), 'multipart' (plain + html — plain must win),
    'html' (html only — must be stripped to text)."""
    headers = [
        {"name": "From", "value": sender},
        {"name": "Subject", "value": subject},
        {"name": "Date", "value": "Mon, 23 Nov 2026 10:00:00 +0530"},
    ]
    if kind == "plain":
        payload = {"mimeType": "text/plain", "headers": headers,
                   "body": {"data": _b64(body)}}
    elif kind == "multipart":
        payload = {
            "mimeType": "multipart/alternative", "headers": headers,
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64(body)}},
                {"mimeType": "text/html",
                 "body": {"data": _b64(f"<p>{body}</p>")}},
            ],
        }
    else:  # html only
        payload = {"mimeType": "text/html", "headers": headers,
                   "body": {"data": _b64(f"<div><p>{body}</p></div>")}}
    return {"id": mid, "snippet": body[:60], "internalDate": str(ms),
            "payload": payload, "_from": sender}


class _FakeExecute:
    def __init__(self, payload):
        self._payload = payload

    def execute(self):
        return self._payload


class _FakeMessages:
    """Mimics users().messages() — list + get, with a from: filter."""

    def __init__(self, messages):
        self._messages = messages

    def list(self, userId=None, q=None, maxResults=None):
        ids = list(self._messages)
        if q and q.startswith("from:"):
            sender = q[5:].strip().strip(chr(34)).lower()
            ids = [i for i in ids
                   if sender in self._messages[i].get("_from", "").lower()]
        return _FakeExecute(
            {"messages": [{"id": i} for i in ids[: maxResults or 5]]})

    def get(self, userId=None, id=None, format=None):
        return _FakeExecute(self._messages[id])


class _FakeUsers:
    def __init__(self, messages):
        self._m = _FakeMessages(messages)

    def messages(self):
        return self._m


class _FakeGmailService:
    def __init__(self, messages):
        self._u = _FakeUsers(messages)

    def users(self):
        return self._u


def test_gmail_stub_search_and_parse():
    """Stubbed Gmail service: search + parse (plain, multipart, HTML
    fallback, headers, received_at)."""
    from backend.app.gmail import client as gmail_client

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    msgs = {
        "m1": _raw_msg("m1", "Internshala <noreply@internshala.com>",
                       "New internship matches", "Hi Linda, 3 new matches.",
                       now_ms),
        "m2": _raw_msg("m2", "Friend <friend@example.com>",
                       "Hello", "Plain body wins.", now_ms, "multipart"),
        "m3": _raw_msg("m3", "Shop <hi@shop.example>",
                       "Your order", "Order confirmed, thanks!",
                       now_ms, "html"),
    }
    service = _FakeGmailService(msgs)
    found = gmail_client.search_messages(service, "from:internshala")
    assert len(found) == 1, found
    assert found[0]["sender"].startswith("Internshala"), found[0]
    assert found[0]["subject"] == "New internship matches"
    assert "3 new matches" in found[0]["body"], found[0]
    assert found[0]["received_at"] is not None

    all_msgs = gmail_client.search_messages(service, "", max_results=5)
    assert len(all_msgs) == 3, all_msgs
    by_id = {m["id"]: m for m in all_msgs}
    assert by_id["m2"]["body"] == "Plain body wins.", by_id["m2"]
    assert by_id["m3"]["body"] == "Order confirmed, thanks!", by_id["m3"]
    assert "<" not in by_id["m3"]["body"], by_id["m3"]


def test_gmail_otp_extraction():
    """OTP extraction across formats, plus the no-match and year cases."""
    from backend.app.gmail.otp import extract_otp

    cases = [
        ("Your OTP is 482916. It expires in 10 minutes.", "482916"),
        ("Your verification code is 12345678", "12345678"),
        ("aapka OTP: 7392", "7392"),
        ("Use 552134 as your login code.", "552134"),
        ("Your one-time password is 884210. Do not share it.", "884210"),
        ("Your Internshala verification code is 90210", "90210"),
    ]
    for text, want in cases:
        assert extract_otp(text) == want, (text, extract_otp(text))
    # No plausible code at all.
    assert extract_otp("Hello! Your order shipped. Thanks!") is None
    assert extract_otp("") is None
    # A year is never an OTP, even near the word "code".
    assert extract_otp("Your code for 2024 is ready.") is None
    # Long numbers (order ids) are not grabbed by the fallback.
    assert extract_otp("Order 123456789012 confirmed.") is None
    # "code" inside another word ("decode") is not a keyword — the
    # digits after it must not be grabbed. (4 digits, so the bare
    # 6-digit fallback can't mask the regression.)
    assert extract_otp("Please decode the QR 1234 to continue.") is None


def test_gmail_find_otp_window():
    """find_otp_code: fresh email found, stale email ignored, no-match
    returns None. Time is injected so the test is deterministic."""
    from backend.app.gmail.otp import find_otp_code

    now = datetime(2026, 11, 23, 10, 0, tzinfo=timezone.utc)
    now_ms = int(now.timestamp() * 1000)
    fresh_ms = now_ms - 2 * 60 * 1000       # 2 minutes ago
    stale_ms = now_ms - 30 * 60 * 1000      # 30 minutes ago
    msgs = {
        "old": _raw_msg("old", "Internshala <noreply@internshala.com>",
                        "Your OTP", "Your OTP is 111111.", stale_ms),
        "new": _raw_msg("new", "Internshala <noreply@internshala.com>",
                        "Your OTP", "Your OTP is 482916.", fresh_ms),
    }
    service = _FakeGmailService(msgs)
    found = find_otp_code(service, "internshala", minutes=10, now=now)
    assert found is not None, "fresh OTP not found"
    assert found["code"] == "482916", found

    # Only the stale one exists -> nothing (never a stale OTP).
    service2 = _FakeGmailService({"old": msgs["old"]})
    assert find_otp_code(service2, "internshala", minutes=10,
                         now=now) is None
    # No OTP in the mail at all -> None.
    msgs3 = {"n": _raw_msg("n", "Internshala <noreply@internshala.com>",
                           "Newsletter", "This week's internships.",
                           fresh_ms)}
    assert find_otp_code(_FakeGmailService(msgs3), "internshala",
                         minutes=10, now=now) is None


def test_gmail_not_configured():
    """Without token.json / client_secret.json, the Gmail tools return a
    clear setup message — never a crash, never a traceback in chat."""
    from backend.app.tools import gmail_tool

    # The test env points DATA_DIR at a temp dir (no token.json), and the
    # real project has no client_secret.json checked in.
    result = gmail_tool.read_gmail("in:inbox")
    assert "GMAIL_SETUP.md" in result, result
    assert "Traceback" not in result
    result = gmail_tool.find_otp("Internshala")
    assert "GMAIL_SETUP.md" in result, result
    assert gmail_tool.get_otp_code("Internshala") is None


def test_gmail_tools_and_prompt():
    """Gmail + form tools are registered, the system prompt documents
    Gmail/OTP/Google sign-in, and the Internshala site profile exists."""
    from backend.app.agent import SYSTEM_PROMPT, TOOLS

    for name in ("read_gmail", "find_otp", "browser_fill_form",
                 "browser_fill_otp"):
        assert name in TOOLS, f"tool {name} not registered"
    assert "GMAIL (read-only" in SYSTEM_PROMPT
    assert "GOOGLE SIGN-IN" in SYSTEM_PROMPT
    assert "browser_fill_otp" in SYSTEM_PROMPT
    assert "site-profiles.yaml" in SYSTEM_PROMPT
    import yaml
    profiles = yaml.safe_load((ROOT / "site-profiles.yaml").read_text())
    assert "internshala" in profiles, profiles
    assert profiles["internshala"]["login_url"].startswith("https://")
    assert "My Applications" in profiles["internshala"]["notes"]


# --- v0.8: browser upgrades (persistent profile, form fill, OTP fill) ---
def _skip_if_no_chromium(e):
    if "Executable doesn't exist" in str(e) or "launch" in str(e).lower():
        skip("browser test", f"Chromium not installed/launchable here: {e}")
        return True
    return False


def test_browser_persistent_profile():
    """A cookie set in the persistent profile survives close + relaunch
    (this is what keeps Google signed in across restarts)."""
    from backend.app.tools import browser_tool

    try:
        browser_tool.browser_open("data:text/html,<h1>first</h1>")
        ctx = browser_tool.browser._context
        assert ctx is not None
        # A cookie needs a future expiry to be written to disk — session
        # cookies (no expires) live in memory only and never persist.
        expires = int(time.time()) + 86400
        ctx.add_cookies([{"name": "linda-persist-test", "value": "yes",
                          "domain": "example.com", "path": "/",
                          "expires": expires}])
        profile_dir = browser_tool.browser.profile_dir
        assert profile_dir.is_dir(), profile_dir
        browser_tool.browser_close()

        browser_tool.browser_open("data:text/html,<h1>second</h1>")
        cookies = browser_tool.browser._context.cookies("https://example.com")
        assert any(c["name"] == "linda-persist-test" and c["value"] == "yes"
                   for c in cookies), cookies
    except Exception as e:  # noqa: BLE001
        if _skip_if_no_chromium(e):
            return
        raise
    finally:
        try:
            browser_tool.browser_close()
        except Exception:  # noqa: BLE001 — close is best-effort in tests
            pass


_FORM_HTML = """<!doctype html><html><body>
<form id="f" onsubmit="document.getElementById('out').textContent =
 'Submitted: name=' + document.querySelector('[name=name]').value +
 ' email=' + document.querySelector('[name=email]').value +
 ' city=' + document.querySelector('[name=city]').value +
 ' msg=' + document.querySelector('[name=msg]').value; return false;">
<label>Full Name <input name="name" type="text"></label><br>
<label>Email Address <input name="email" type="email"></label><br>
<label>City <select name="city"><option value="">--</option>
<option value="Patna">Patna</option><option value="Delhi">Delhi</option>
</select></label><br>
<label>Message <textarea name="msg"></textarea></label><br>
<button type="submit">Submit</button>
</form>
<div id="out"></div>
</body></html>"""

_OTP_HTML = """<!doctype html><html><body>
<form><label>Enter OTP <input name="otp" inputmode="numeric"></label></form>
<div id="boxes">
<input maxlength="1"><input maxlength="1"><input maxlength="1">
<input maxlength="1"><input maxlength="1"><input maxlength="1">
</div>
</body></html>"""


def test_browser_fill_form():
    """Fill + submit a LOCAL test form (no network): label, name, select
    and textarea fields, then verify the submitted values."""
    from backend.app.tools import browser_tool

    page_path = TMP / "form.html"
    page_path.write_text(_FORM_HTML)
    try:
        result = browser_tool.browser_fill_form(
            page_path.as_uri(),
            [{"label": "Full Name", "value": "Satyam Patel"},
             {"name": "email", "value": "test@test.local"},
             {"label": "City", "value": "Patna", "type": "select"},
             {"name": "msg", "value": "hello world"}],
            submit=True)
        assert "Full Name" in result and "email" in result, result
        assert "Skip hue" not in result, result
        text = browser_tool.browser_read()
        assert ("Submitted: name=Satyam Patel email=test@test.local "
                "city=Patna msg=hello world") in text, text[:500]
    except Exception as e:  # noqa: BLE001
        if _skip_if_no_chromium(e):
            return
        raise
    finally:
        try:
            browser_tool.browser_close()
        except Exception:  # noqa: BLE001 — close is best-effort in tests
            pass


def test_browser_fill_otp_stub():
    """OTP auto-fill against a LOCAL test page, with the Gmail lookup
    stubbed (no live Google call): single field + multi-box, and the
    code is never echoed back in the result."""
    from backend.app.tools import browser_tool, gmail_tool

    page_path = TMP / "otp.html"
    page_path.write_text(_OTP_HTML)
    original = gmail_tool.get_otp_code
    gmail_tool.get_otp_code = lambda sender, minutes=10: "482916"
    try:
        browser_tool.browser_open(page_path.as_uri())
        result = browser_tool.browser_fill_otp("TestSite")
        assert "OTP filled" in result, result
        assert "482916" not in result, "OTP code leaked into the result"
        page = browser_tool.browser._page
        assert page.input_value('input[name="otp"]') == "482916"
        # Multi-box: remove the single field, the boxes get the digits.
        page.evaluate(
            "document.querySelector('input[name=otp]').remove()")
        result = browser_tool.browser_fill_otp("TestSite")
        assert "OTP filled" in result, result
        values = page.eval_on_selector_all(
            '#boxes input', "els => els.map(e => e.value).join('')")
        assert values == "482916", values
    except Exception as e:  # noqa: BLE001
        if _skip_if_no_chromium(e):
            return
        raise
    finally:
        gmail_tool.get_otp_code = original
        try:
            browser_tool.browser_close()
        except Exception:  # noqa: BLE001 — close is best-effort in tests
            pass


# --- v0.8.1: SMS OTP ask-and-fill ---
def test_browser_fill_otp_user_code():
    """A USER-PROVIDED code (SMS OTP) fills the OTP field on a LOCAL
    test page: single field + multi-box, Gmail never consulted, the
    code never echoed back, and the page is still open across the
    ask-and-reply gap (no reopen needed). Also covers the invalid-code
    message and the new Gmail-miss guidance."""
    from backend.app.tools import browser_tool, gmail_tool

    page_path = TMP / "otp_user.html"
    page_path.write_text(_OTP_HTML)
    original = gmail_tool.get_otp_code

    def _must_not_be_called(sender, minutes=10):
        raise AssertionError("Gmail consulted for a user-provided code")

    gmail_tool.get_otp_code = _must_not_be_called
    try:
        browser_tool.browser_open(page_path.as_uri())
        page_before = browser_tool.browser._page
        # The "ask gap": the agent asked in chat, the user replies later.
        # The next turn just reads the page — the OTP page must still be
        # there, same page object, no reopen.
        text = browser_tool.browser_read()
        assert "Enter OTP" in text, text[:300]
        assert browser_tool.browser._page is page_before
        assert browser_tool.browser._page.url == page_path.as_uri()

        result = browser_tool.browser_fill_otp(code="739284")
        assert "OTP filled" in result, result
        assert "739284" not in result, "user code leaked into the result"
        page = browser_tool.browser._page
        assert page.input_value('input[name="otp"]') == "739284"

        # Multi-box: remove the single field, the boxes get the digits.
        page.evaluate(
            "document.querySelector('input[name=otp]').remove()")
        result = browser_tool.browser_fill_otp(code="7392")
        assert "OTP filled" in result, result
        assert "7392" not in result, "user code leaked into the result"
        values = page.eval_on_selector_all(
            '#boxes input', "els => els.map(e => e.value).join('')")
        assert values == "7392", values

        # An invalid code is refused cleanly, never echoed, never filled.
        result = browser_tool.browser_fill_otp(code="abc")
        assert "doesn't look right" in result, result
        assert "abc" not in result, result

        # Gmail-miss guidance (no code given, no email OTP found): the
        # agent must ASK the user — never "fill it yourself".
        gmail_tool.get_otp_code = lambda sender, minutes=10: None
        result = browser_tool.browser_fill_otp("TestSite")
        assert "in the user's language" in result, result
        assert "don't close the browser" in result, result
        assert "khud bharna hoga" not in result, result
    except Exception as e:  # noqa: BLE001
        if _skip_if_no_chromium(e):
            return
        raise
    finally:
        gmail_tool.get_otp_code = original
        try:
            browser_tool.browser_close()
        except Exception:  # noqa: BLE001 — close is best-effort in tests
            pass


def test_otp_code_redaction():
    """A one-time code the user types is used once and never stored:
    the redact helper masks bare-code messages, step args are masked
    in the task store, and the DB task log carries no code even when
    the agent's finish answer echoes it."""
    from backend.app.agent import redact_otp_text, task_store

    assert "482916" not in redact_otp_text("482916")
    assert "••••••" in redact_otp_text("482916")
    assert "482916" not in redact_otp_text("otp 482916")
    assert "482916" not in redact_otp_text("OTP: 482916")
    # Normal messages pass through untouched.
    assert redact_otp_text("mere Gmail me kya aaya hai?") == \
        "mere Gmail me kya aaya hai?"
    assert redact_otp_text("order 1234 shipped, total 500") == \
        "order 1234 shipped, total 500"

    # Step args: the code is masked in the stored step, and the
    # caller's dict is not mutated.
    task_id = task_store.create("redaction probe")
    args = {"code": "482916"}
    task_store.add_step(task_id, {
        "n": 1, "thought": "fill", "action": "browser_fill_otp",
        "args": args, "result": "OTP bhar diya (6-digit code).",
    })
    stored = task_store.get(task_id)["steps"][0]
    assert stored["args"]["code"] == "••••••", stored["args"]
    assert args["code"] == "482916", "caller args were mutated"
    # A finish answer that echoes the code is masked in the step too.
    task_store.add_step(task_id, {
        "n": 2, "thought": "done", "action": "finish", "args": {},
        "result": "OTP 482916 bhar diya.",
    })
    stored = task_store.get(task_id)["steps"][1]
    assert "482916" not in stored["result"], stored["result"]

    # DB log: run a stub-brain task whose message IS the code and whose
    # finish answer echoes it — neither may reach the tasks table.
    script = ['{"thought": "done", "action": "finish", '
              '"answer": "OTP 482916 bhar diya."}']
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        return script[0]

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id2 = task_store.create(redact_otp_text("482916"))
        agent.run_task(task_id2, "482916")
        task = task_store.get(task_id2)
        assert task["status"] == "done", task
        assert "482916" not in task["message"], task["message"]
        for row in memory.recent_tasks(limit=5):
            assert "482916" not in (row["task"] or ""), row
            assert "482916" not in (row["result"] or ""), row
    finally:
        brain.chat_stream = original


def test_sms_otp_prompt():
    """The system prompt tells the agent to ASK the user for an SMS OTP
    and fill it itself — the old 'fill it yourself in the visible
    browser' wording is gone from the prompt and the OTP code paths."""
    from backend.app.agent import SYSTEM_PROMPT, TOOLS

    # Ask-and-fill wording is present — the agent asks in the user's
    # own language (no hardcoded phrase in any one language).
    assert "whatever language the user is chatting in" in SYSTEM_PROMPT
    assert "SMS pe aaya OTP bhejo" not in SYSTEM_PROMPT
    assert '"code": "482916"' in SYSTEM_PROMPT
    assert "do NOT close the browser" in SYSTEM_PROMPT
    assert "never ask the user for an email OTP" in SYSTEM_PROMPT
    # The tool advertises the code argument.
    assert '"code"' in TOOLS["browser_fill_otp"]["desc"]
    # The old wording is gone — nowhere does the agent tell the user
    # to fill an SMS OTP himself any more.
    for gone in ("fill those himself", "khud bharna hoga",
                 "tell the user to fill"):
        assert gone not in SYSTEM_PROMPT, f"prompt still has {gone!r}"
    for path in ("backend/app/tools/browser_tool.py",
                 "backend/app/tools/gmail_tool.py"):
        src = (ROOT / path).read_text()
        assert "khud bharna hoga" not in src, f"{path} still has it"
        assert "fill those himself" not in src, f"{path} still has it"


# --- v0.8.2: English welcome + composer snap-back ---
# (v0.8.3: the welcome bubble is now the greeting ONLY — the
# capabilities paragraph and first-time hints were removed.)
def test_welcome_message_english():
    """The welcome message is plain English in BOTH the PWA and the
    Flutter app — the app must not greet a first-time user in a fixed
    Hinglish greeting. The brain still auto-adapts: it answers in
    whatever language/script the user chats in, from their first
    message. No language setting exists anywhere. v0.8.3: the bubble
    holds ONLY the greeting — no capabilities paragraph, no hints."""
    import re
    from backend.app.agent import SYSTEM_PROMPT

    expected = ("Hey! I'm Linda — your personal AI agent. "
                "Just tell me what you need, and I'll get it done.")

    # PWA: the welcome bubble holds exactly the greeting.
    html = (ROOT / "backend" / "static" / "index.html").read_text()
    m = re.search(r'bubble-welcome">(.*?)</div>', html, re.DOTALL)
    assert m, "welcome bubble not found in index.html"
    bubble = re.sub(r"<[^>]+>", "", m.group(1))
    bubble = re.sub(r"\s+", " ", bubble).strip()
    assert bubble == expected, f"welcome bubble is not the greeting only: {bubble!r}"
    for gone in ("Namaste", "Main Linda hoon", "tumhara",
                 "Mujhe koi kaam bolo", "writing code, pushing to GitHub",
                 "First time here?"):
        assert gone not in bubble, f"welcome bubble still has {gone!r}"

    # Flutter: the initial chat message. (Dart escapes the apostrophe
    # as \' in the source, so normalize before matching.)
    dart = (ROOT / "mobile_app" / "lib" / "screens"
            / "chat_screen.dart").read_text().replace("\\'", "'")
    assert "Hey! I'm Linda" in dart, "Flutter welcome is not English"
    assert "Just tell me what you need, and I'll get it done." in dart
    for gone in ("Namaste", "Main Linda hoon",
                 "writing code, pushing to GitHub",
                 "researching the web and making Excel sheets",
                 "Kaggle work — anything"):
        assert gone not in dart, f"Flutter welcome still has {gone!r}"

    # The brain auto-adapts from the very first message, and there is
    # still no language setting to pick from.
    assert "from their very first message" in SYSTEM_PROMPT
    assert "same language and script the user used" in SYSTEM_PROMPT
    assert "default to English when unclear" in SYSTEM_PROMPT
    from backend.app.config import SETTABLE_KEYS, settings
    assert "language" not in SETTABLE_KEYS
    assert "language" not in settings.public_dict()


# --- v0.8.3: clean chat screen ---
def test_chat_ui_english_and_clean():
    """The chat screen is fresh and clean in BOTH the PWA and Flutter:
    the composer placeholder and every chat-visible toast/hint is
    short clean English, and the header has no model subtitle (brain
    info lives in the Status panel). The Settings/Status modals keep
    their Hinglish fix hints — they are separate screens, not chat."""
    html = (ROOT / "backend" / "static" / "index.html").read_text()
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    chat_dart = (ROOT / "mobile_app" / "lib" / "screens"
                 / "chat_screen.dart").read_text().replace("\\'", "'")
    main_dart = (ROOT / "mobile_app" / "lib" / "main.dart").read_text()
    voice_dart = (ROOT / "mobile_app" / "lib" / "voice.dart").read_text()
    api_dart = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()

    # English placeholder in all three composer spots.
    for name, text in (("index.html", html), ("app.js", js),
                       ("chat_screen.dart", chat_dart)):
        assert "Tell Linda what to do…" in text, f"{name} lacks the English placeholder"

    # English listening hint + steps empty state, both apps.
    assert "Listening… speak — tap the mic again to stop" in html
    assert "Listening… speak — tap the mic again to stop" in chat_dart
    assert "Your agent's steps will appear here live." in html
    assert "Your agent's steps will appear here live." in chat_dart

    # No Hinglish chat strings left in any chat UI file.
    gone = (
        "Linda ko koi kaam bolo", "Sun raha hoon", "Bol ke likho",
        "Task roko", "Approval chahiye", "Kaam ho raha hai",
        "kuch galat ho gaya", "Yahan agent ke steps live dikhenge",
        "dekhne ke liye dabao", "Save karo — auto-reply chalu karo",
        "Kuch daalo toh", "khaali chhod sakte ho",
        "Voice input shuru nahi ho paya", "Mic ki permission nahi mili",
        "Server se connect nahi ho raha", "Task shuru nahi ho paya",
        "Task rok diya gaya", "Settings save ho gaye",
        "Credentials save ho gaye", "setup theek hai",
        "Token yahin paste karo", "Ho gaya.",
    )
    for name, text in (("index.html", html), ("app.js", js),
                       ("chat_screen.dart", chat_dart),
                       ("main.dart", main_dart), ("voice.dart", voice_dart),
                       ("api.dart", api_dart)):
        for g in gone:
            assert g not in text, f"{name} still has chat Hinglish {g!r}"

    # No model subtitle anywhere in the header code.
    for name, text in (("index.html", html), ("app.js", js),
                       ("main.dart", main_dart)):
        assert "statusLine" not in text, f"{name} still has a statusLine"
    assert 'id="statusLine"' not in html
    assert 'h.brain + " • "' not in js
    assert "approval_mode'] ?? ''} mode" not in main_dart
    assert "Connecting…" not in html and "Connecting…" not in main_dart


def test_pwa_composer_resets():
    """Typing two lines grows the PWA composer; sending snaps it back
    to a single line immediately (Playwright, live server)."""
    import socket
    import urllib.request

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("composer test", f"Playwright not installed here: {e}")

    # A free port, so the test never collides with a real server.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except Exception:  # noqa: BLE001 — server not up yet
                if time.time() > deadline:
                    raise AssertionError("test server did not come up")
                time.sleep(0.5)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(
                    viewport={"width": 390, "height": 844})
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_timeout(800)
                # The health modal auto-pops when a check fails (VM: fake key).
                if page.locator("#healthModal:not(.hidden)").count():
                    page.locator("#healthClose").click()
                    page.wait_for_timeout(300)
                ta = page.locator("#input")
                h_single = ta.evaluate("el => el.offsetHeight")
                ta.click()
                ta.type("a long message that wraps across two lines"
                        " for sure in this narrow view", delay=5)
                ta.press("Shift+Enter")
                ta.type("plus a second line", delay=5)
                page.wait_for_timeout(300)
                h_grown = ta.evaluate("el => el.offsetHeight")
                assert h_grown > h_single, (h_single, h_grown)
                page.locator("#sendBtn").click()
                page.wait_for_timeout(200)
                assert ta.evaluate("el => el.value") == ""
                h_after = ta.evaluate("el => el.offsetHeight")
                assert h_after == h_single, (h_single, h_after)
                browser.close()
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _live_server_port():
    """A free port for a throwaway live server (run.py subprocess)."""
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _wait_for_live_server(base, timeout=30):
    import urllib.request

    deadline = time.time() + timeout
    while True:
        try:
            urllib.request.urlopen(base + "/health", timeout=1)
            return
        except Exception:  # noqa: BLE001 — server not up yet
            if time.time() > deadline:
                raise AssertionError("test server did not come up")
            time.sleep(0.5)


def test_pwa_history_race():
    """Switching chats fast must not mix transcripts: a slow
    /chat/history response for the chat the user already left used to
    render into the new chat (both transcripts visible at once — and
    the retry button then re-sent the WRONG chat's last message).
    Playwright, live server; chat A's history is delayed 2.5s while
    the user switches A -> B. (async API: a blocking sleep in a sync
    route handler would stall the driver; service_workers="block":
    requests served through the service worker bypass page.route.)"""
    import asyncio
    import re

    from backend.app import memory as mem

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("history race test", f"Playwright not installed here: {e}")

    a_id = mem.create_conversation("Chat AAA")
    mem.log_message("user", "AAA-marker-question", conversation_id=a_id)
    mem.log_message("agent", "AAA-marker-answer", conversation_id=a_id)
    b_id = mem.create_conversation("Chat BBB")
    mem.log_message("user", "BBB-marker-question", conversation_id=b_id)
    mem.log_message("agent", "BBB-marker-answer", conversation_id=b_id)

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()

                async def delayed(route):
                    await asyncio.sleep(2.5)
                    await route.continue_()

                await page.route(
                    re.compile(r"conversation_id=%d" % a_id), delayed)
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1200)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#chatsBtn").click()
                await page.wait_for_timeout(300)
                await page.locator(".chat-item",
                                   has_text="Chat AAA").click()
                await page.wait_for_timeout(200)
                await page.locator("#chatsBtn").click()
                await page.wait_for_timeout(300)
                await page.locator(".chat-item",
                                   has_text="Chat BBB").click()
                # A's delayed response lands inside this window,
                # after B already rendered.
                await page.wait_for_timeout(3500)
                text = await page.locator("#messages").inner_text()
                await browser.close()
                assert "BBB-marker-answer" in text, text[-300:]
                assert "AAA-marker-answer" not in text, text[-300:]

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_settings_save_keeps_edits():
    """A Settings save response must not wipe edits made while the
    save was in flight: switch provider + type a model/key during a
    slow save, and the fields keep the new values (the late reply
    used to reset the model to the saved default and clear the key).
    Playwright, live server; async API so the route delay does not
    stall the driver (see test_pwa_history_race)."""
    import asyncio
    import json as _json
    import urllib.request

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("settings save test", f"Playwright not installed here: {e}")

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()

                async def delayed(route):
                    if route.request.method == "POST":
                        await asyncio.sleep(2)
                    await route.continue_()

                await page.route("**/settings", delayed)
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#settingsBtn").click()
                await page.wait_for_timeout(600)
                await page.locator("#setProvider").select_option("gemini")
                await page.evaluate(
                    "document.getElementById('settingsSave').click()")
                await asyncio.sleep(0.3)
                # Edits while the save is still in flight.
                await page.evaluate("""() => {
                  const sel = document.getElementById('setProvider');
                  sel.value = 'groq';
                  sel.dispatchEvent(new Event('change', {bubbles: true}));
                  const model = document.getElementById('setProviderModel');
                  model.value = 'llama-test-model-xyz';
                  model.dispatchEvent(new Event('input', {bubbles: true}));
                  const key = document.getElementById('setProviderKey');
                  key.value = 'gsk_testkey123';
                  key.dispatchEvent(new Event('input', {bubbles: true}));
                }""")
                await asyncio.sleep(3)
                fields = await page.evaluate("""() => ({
                  provider: document.getElementById('setProvider').value,
                  model: document.getElementById('setProviderModel').value,
                  key: document.getElementById('setProviderKey').value })""")
                await browser.close()
                assert fields["provider"] == "groq", fields
                assert fields["model"] == "llama-test-model-xyz", fields
                assert fields["key"] == "gsk_testkey123", fields

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
        # The save itself wrote the provider selected at click time.
        with urllib.request.urlopen(base + "/settings", timeout=5) as r:
            saved = _json.loads(r.read().decode())
        assert saved.get("provider") == "gemini", saved
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_test_key_stale_result_dropped():
    """Switching provider while a key test runs must drop the late
    result: a Gemini verdict shown under the Groq fields answers a
    question nobody asked. Playwright, live server; async API."""
    import asyncio

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("test key test", f"Playwright not installed here: {e}")

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()

                async def delayed(route):
                    if route.request.method == "POST":
                        await asyncio.sleep(2)
                    await route.continue_()

                await page.route("**/settings/test-provider", delayed)
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#settingsBtn").click()
                await page.wait_for_timeout(600)
                await page.locator("#setProvider").select_option("gemini")
                await page.evaluate(
                    "document.getElementById('testProviderBtn').click()")
                await asyncio.sleep(0.3)
                await page.locator("#setProvider").select_option("groq")
                await asyncio.sleep(3)
                hidden = await page.evaluate(
                    "document.getElementById('testProviderMsg')"
                    ".classList.contains('hidden')")
                text = await page.locator("#testProviderMsg").inner_text()
                await browser.close()
                assert hidden, text
                assert text.strip() == "", text

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_chat_http_error_not_offline():
    """A /chat that answers 401 (wrong API token) must not show the
    Offline banner: the server is up and the bubble already says the
    token is wrong. Playwright, live server started with
    API_TOKEN=secret123; the browser carries a wrong token."""
    import asyncio
    import urllib.request

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("auth offline test", f"Playwright not installed here: {e}")

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    env["API_TOKEN"] = "secret123"
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()

                async def _dismiss(dialog):
                    await dialog.dismiss()

                # The 401 prompts for a token once per page load.
                page.on("dialog", _dismiss)
                await page.add_init_script(
                    "localStorage.setItem('linda_api_token',"
                    " 'wrong-token')")
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#input").fill("hello with wrong token")
                await page.locator("#sendBtn").click()
                await page.wait_for_timeout(1500)
                banner = await page.locator(
                    "#offlineBanner").is_visible()
                pill = await page.locator("#statusPill").inner_text()
                bubble = await page.locator(
                    "#messages .bubble").last.inner_text()
                await browser.close()
                assert not banner, pill
                assert "Offline" not in pill, pill
                assert "token" in bubble.lower(), bubble

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
        # Proof the server was up the whole time: /health answers.
        with urllib.request.urlopen(base + "/health", timeout=5) as r:
            assert r.status == 200
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_restore_rejects_nonarray_conversations():
    """A backup whose conversations is not an array must be refused
    in the UI before any confirm: the confirm used to quote a bogus
    count ("4 chat(s)" for a string, "undefined chat(s)" for a
    number) before the server rejected the file anyway. Playwright,
    live server; async API."""
    import asyncio
    import json as _json

    from backend.app import memory as mem

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("restore test", f"Playwright not installed here: {e}")

    before = len(mem.list_conversations())
    # Seed one chat first: opening the PWA with zero chats makes the
    # server create one on load, which would move the count below.
    if before == 0:
        mem.create_conversation("restore probe chat")
        before = 1
    bad = TMP / "weird-restore.json"
    bad.write_text(_json.dumps(
        {"app": "linda", "version": 1, "conversations": "oops"}))

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()
                dialogs = []

                async def _on_dialog(dialog):
                    dialogs.append(dialog.message)
                    await dialog.accept()

                page.on("dialog", _on_dialog)
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#settingsBtn").click()
                await page.wait_for_timeout(500)
                await page.set_input_files("#backupFileInput", str(bad))
                await page.wait_for_timeout(1200)
                msg = await page.locator("#backupMsg").inner_text()
                await browser.close()
                assert not dialogs, dialogs
                assert "isn't a valid backup" in msg, msg

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
        assert len(mem.list_conversations()) == before
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_large_history_renders():
    """A 200-message chat renders fully without horizontal overflow,
    and the chat stays scrollable after the render (each bubble used
    to scroll the chat on insert). Playwright, live server; history
    seeded straight into the shared test DB."""
    import asyncio
    import time as _time

    from backend.app import memory as mem

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("large history test", f"Playwright not installed here: {e}")

    cid = mem.create_conversation("Big History")
    for i in range(200):
        mem.log_message("user" if i % 2 == 0 else "agent",
                        f"history message {i} " + "filler text. " * 40,
                        conversation_id=cid)

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                t0 = _time.time()
                await page.locator("#chatsBtn").click()
                await page.wait_for_timeout(300)
                await page.locator(".chat-item-main",
                                   has_text="Big History").click()
                await page.wait_for_function(
                    "document.querySelectorAll('#messages .msg').length"
                    " >= 201",
                    timeout=15000)
                elapsed = _time.time() - t0
                await page.wait_for_timeout(500)
                count = await page.locator("#messages .msg").count()
                overflow = await page.evaluate(
                    "document.documentElement.scrollWidth"
                    " > window.innerWidth")
                # Instant jump (the premium CSS smooth-scrolls, so a
                # plain scrollTop = 0 animates and reads back > 0).
                await page.evaluate(
                    "var m = document.getElementById('messages');"
                    "m.style.scrollBehavior = 'auto'; m.scrollTop = 0;")
                await page.wait_for_timeout(300)
                top = await page.evaluate(
                    "document.getElementById('messages').scrollTop")
                await browser.close()
                assert count >= 201, count
                assert not overflow
                assert top == 0, top
                assert elapsed < 10, elapsed

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_long_message_renders():
    """A very long single message (20,000 unbroken characters)
    renders inside the viewport — no horizontal overflow — and the
    copy button still carries the full text. Playwright, live
    server; message seeded straight into the shared test DB."""
    import asyncio

    from backend.app import memory as mem

    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        skip("long message test", f"Playwright not installed here: {e}")

    cid = mem.create_conversation("Long One")
    mem.log_message("user", "show me the long one", conversation_id=cid)
    mem.log_message("agent", "x" * 20000, conversation_id=cid)

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)

        async def _run():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(
                    service_workers="block",
                    viewport={"width": 390, "height": 844})
                page = await ctx.new_page()
                await page.goto(base + "/", wait_until="load")
                await page.wait_for_timeout(1000)
                if await page.locator("#healthModal:not(.hidden)").count():
                    await page.locator("#healthClose").click()
                    await page.wait_for_timeout(300)
                await page.locator("#chatsBtn").click()
                await page.wait_for_timeout(300)
                await page.locator(".chat-item",
                                   has_text="Long One").click()
                await page.wait_for_function(
                    "document.querySelectorAll('#messages .msg').length"
                    " >= 3",
                    timeout=10000)
                info = await page.evaluate("""() => {
                  const bubbles =
                    document.querySelectorAll('#messages .bubble');
                  return {
                    overflow: document.documentElement.scrollWidth
                      > window.innerWidth,
                    width: bubbles[2]
                      ? bubbles[2].getBoundingClientRect().width : -1,
                    copyLen: bubbles[2]
                      ? (bubbles[2].dataset.copyText || '').length : -1 };
                }""")
                await browser.close()
                assert not info["overflow"], info
                assert info["copyLen"] == 20000, info
                assert info["width"] <= 390, info

        try:
            asyncio.run(_run())
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_pwa_hidden_tab_pauses_polling():
    """A hidden tab must stop polling: the browser-state poll (1/s)
    and the health poll (30s) burned ~3,600 state polls an hour for
    a tab left open in the background. Playwright, live server;
    document.hidden is stubbed (the handler reads document.hidden,
    not visibilityState) and visibilitychange is dispatched."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("hidden tab test", f"Playwright not installed here: {e}")

    port = _live_server_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_live_server(base)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 390,
                                                  "height": 844})
                counts = {"state": 0}

                def on_request(req):
                    if "/browser/state" in req.url:
                        counts["state"] += 1

                page.on("request", on_request)
                page.goto(base + "/", wait_until="load")
                page.wait_for_timeout(1500)
                counts["state"] = 0
                page.wait_for_timeout(6000)
                visible_n = counts["state"]
                assert visible_n >= 2, f"visible: {visible_n} polls in 6s"  # 2s poll while overlay closed
                page.evaluate("""() => {
                  Object.defineProperty(Document.prototype, 'hidden',
                    { get: () => true, configurable: true });
                  Object.defineProperty(Document.prototype,
                    'visibilityState',
                    { get: () => 'hidden', configurable: true });
                  document.dispatchEvent(new Event('visibilitychange'));
                }""")
                counts["state"] = 0
                page.wait_for_timeout(6000)
                assert counts["state"] == 0, (
                    f"hidden: {counts['state']} polls in 6s")
                page.evaluate("""() => {
                  Object.defineProperty(Document.prototype, 'hidden',
                    { get: () => false, configurable: true });
                  Object.defineProperty(Document.prototype,
                    'visibilityState',
                    { get: () => 'visible', configurable: true });
                  document.dispatchEvent(new Event('visibilitychange'));
                }""")
                page.wait_for_timeout(3000)
                assert counts["state"] >= 1, (
                    "polling did not resume on visible")
                browser.close()
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


# --- v0.9: chat history persists + desktop launcher ---
def test_chat_history_store():
    """Message store round-trip: save, read back, history comes back
    in chat order (oldest first); the table prunes past 200 messages."""
    from backend.app import memory as mem

    mem.log_message("user", "history-probe-user-1")
    mem.log_message("agent", "history-probe-agent-1")
    mem.log_message("user", "history-probe-user-2")
    msgs = mem.recent_messages()
    texts = [m["text"] for m in msgs]
    i1 = texts.index("history-probe-user-1")
    i2 = texts.index("history-probe-agent-1")
    i3 = texts.index("history-probe-user-2")
    assert i1 < i2 < i3, "history is not in chat order"
    assert all(m["role"] in ("user", "agent") for m in msgs)
    assert all(m["created_at"] for m in msgs)

    # Cap: flood the table, only the newest 200 survive.
    for i in range(205):
        mem.log_message("user", f"history-flood-{i:03d}")
    msgs = mem.recent_messages()
    assert len(msgs) == 200, len(msgs)
    texts = [m["text"] for m in msgs]
    assert "history-flood-000" not in texts, "oldest message was not pruned"
    assert "history-flood-004" not in texts
    assert "history-flood-005" in texts
    assert texts[-1] == "history-flood-204"
    # The earlier probes were pruned too (older than the flood).
    assert "history-probe-user-1" not in texts


def test_chat_history_endpoint():
    """GET /chat/history returns the saved transcript, oldest first,
    and is protected by the API token like the other /chat routes."""
    from backend.app import memory as mem
    from backend.app.config import settings

    mem.log_message("user", "endpoint-probe-user")
    mem.log_message("agent", "endpoint-probe-agent")
    client = _client()
    original = settings.api_token
    try:
        settings.api_token = ""
        resp = client.get("/chat/history")
        assert resp.status_code == 200, resp.text
        msgs = resp.json()["messages"]
        texts = [m["text"] for m in msgs]
        assert texts.index("endpoint-probe-user") < texts.index(
            "endpoint-probe-agent"), texts[-4:]
        # Token set: no header -> 401, right token -> 200.
        settings.api_token = "test-token-abc123"
        assert client.get("/chat/history").status_code == 401
        resp = client.get(
            "/chat/history",
            headers={"Authorization": "Bearer test-token-abc123"})
        assert resp.status_code == 200, resp.text
        assert "endpoint-probe-agent" in [
            m["text"] for m in resp.json()["messages"]]
    finally:
        settings.api_token = original


def test_chat_history_redaction():
    """A one-time code typed in chat is never persisted in the
    transcript — checked through the real paths: POST /chat (user
    message) and task finish (an agent reply that echoes the code)."""
    from backend.app.agent import task_store

    client = _client()
    # User side: a bare SMS code sent via /chat.
    resp = client.post("/chat", json={"message": "738291"})
    assert resp.status_code == 200, resp.text
    # Agent side: a task whose finish answer echoes a code.
    task_id = task_store.create("redaction probe 2")
    task_store.finish(task_id, result="OTP 482916 bhar diya.")
    msgs = client.get("/chat/history").json()["messages"]
    blob = "\n".join(m["text"] for m in msgs)
    assert "738291" not in blob, "user OTP code persisted in chat history"
    assert "482916" not in blob, "agent-echoed OTP code persisted"
    assert "••••••" in blob, "masked code not found in history"
    # A normal message with numbers is untouched.
    client.post("/chat", json={"message": "order 1234 shipped"})
    msgs = client.get("/chat/history").json()["messages"]
    assert "order 1234 shipped" in [m["text"] for m in msgs]


def test_conversations_store():
    """Side chats: separate transcripts per conversation, auto-title
    from the first user message, newest-active-first listing, and
    delete removes the chat with its messages."""
    from backend.app import memory as mem

    a = mem.create_conversation()
    b = mem.create_conversation()
    assert a != b
    mem.log_message("user", "conv-a first message", conversation_id=a)
    mem.log_message("agent", "conv-a reply", conversation_id=a)
    mem.log_message("user", "conv-b only message", conversation_id=b)

    a_texts = [m["text"] for m in mem.recent_messages(a)]
    b_texts = [m["text"] for m in mem.recent_messages(b)]
    assert a_texts == ["conv-a first message", "conv-a reply"], a_texts
    assert b_texts == ["conv-b only message"], b_texts

    # Auto-title from the first user message.
    assert mem.get_conversation(a)["title"] == "conv-a first message"
    assert mem.get_conversation(b)["title"] == "conv-b only message"

    # Listing: both present with counts; B most recently active first.
    convs = {c["id"]: c for c in mem.list_conversations()}
    assert convs[a]["message_count"] == 2
    assert convs[b]["message_count"] == 1
    assert mem.list_conversations()[0]["id"] == b

    # resolve: an EXPLICIT bogus id raises (the API turns it into a
    # 404 — it must never silently switch to a different chat);
    # valid id passes through; None falls back to most recent.
    try:
        mem.resolve_conversation(999999)
        raise AssertionError("bogus conversation id did not raise")
    except LookupError:
        pass
    assert mem.resolve_conversation(a) == a
    assert mem.resolve_conversation(None) == b

    # Delete: chat and its messages are gone.
    assert mem.delete_conversation(a) is True
    assert mem.get_conversation(a) is None
    assert mem.delete_conversation(a) is False
    assert b in {c["id"] for c in mem.list_conversations()}


def test_conversations_migration():
    """A pre-conversations database (messages without conversation_id)
    is migrated on init: orphan messages are grouped into one chat
    titled from the first user message — no history lost, and the
    migration is idempotent."""
    import sqlite3
    from backend.app import memory as mem

    legacy = TMP / "legacy.db"
    # Isolation: a previous run in this same process (or a crashed run)
    # leaves a migrated file behind; bare CREATE TABLE below would then
    # fail with "table already exists" instead of testing the migration.
    legacy.unlink(missing_ok=True)
    conn = sqlite3.connect(legacy)
    conn.execute("""CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL)""")
    conn.execute(
        "INSERT INTO messages(role, text, created_at) VALUES(?,?,?)",
        ("user", "legacy first message here", "2026-01-01T00:00:00+00:00"))
    conn.execute(
        "INSERT INTO messages(role, text, created_at) VALUES(?,?,?)",
        ("agent", "legacy reply", "2026-01-01T00:01:00+00:00"))
    conn.commit()
    conn.close()

    original = mem.DB_PATH
    try:
        mem.DB_PATH = legacy
        mem.init_db()
        convs = mem.list_conversations()
        assert len(convs) == 1, convs
        assert convs[0]["title"] == "legacy first message here", convs
        msgs = mem.recent_messages(convs[0]["id"])
        assert [m["text"] for m in msgs] == [
            "legacy first message here", "legacy reply"], msgs
        # Idempotent: a second init does not create another chat.
        mem.init_db()
        assert len(mem.list_conversations()) == 1
    finally:
        mem.DB_PATH = original


def test_conversations_endpoint():
    """Side-chat endpoints over HTTP: create/list/history/delete, and
    POST /chat keeps the message in the chat it was sent to."""
    client = _client()
    resp = client.post("/conversations")
    assert resp.status_code == 200, resp.text
    cid = resp.json()["id"]

    resp = client.post("/chat", json={
        "message": "endpoint conv probe", "conversation_id": cid})
    assert resp.status_code == 200, resp.text
    assert resp.json()["conversation_id"] == cid

    resp = client.get(f"/chat/history?conversation_id={cid}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["conversation_id"] == cid
    assert "endpoint conv probe" in [
        m["text"] for m in resp.json()["messages"]]

    resp = client.get("/conversations")
    assert resp.status_code == 200, resp.text
    mine = [c for c in resp.json()["conversations"] if c["id"] == cid]
    assert mine and mine[0]["title"] == "endpoint conv probe", mine

    resp = client.delete(f"/conversations/{cid}")
    assert resp.status_code == 200, resp.text
    resp = client.get("/conversations")
    assert cid not in [c["id"] for c in resp.json()["conversations"]]
    assert client.delete(f"/conversations/{cid}").status_code == 404


def test_conversations_search():
    """Chat search: GET /conversations/search matches title or message
    text (case-insensitive), an empty query returns everything, LIKE
    wildcards in the query match literally, and the PWA chats modal
    has the search box wired to the endpoint."""
    client = _client()
    cid = client.post("/conversations").json()["id"]
    resp = client.post("/chat", json={
        "message": "search probe banana", "conversation_id": cid})
    assert resp.status_code == 200, resp.text

    # Message-text match, case-insensitive.
    resp = client.get("/conversations/search", params={"q": "BANANA"})
    assert resp.status_code == 200, resp.text
    assert cid in [c["id"] for c in resp.json()["conversations"]]
    # No match -> chat absent.
    resp = client.get("/conversations/search",
                      params={"q": "zzz-no-match-zzz"})
    assert cid not in [c["id"] for c in resp.json()["conversations"]]
    # Empty query -> everything.
    resp = client.get("/conversations/search")
    assert cid in [c["id"] for c in resp.json()["conversations"]]
    # LIKE wildcards are literal, not patterns.
    resp = client.get("/conversations/search", params={"q": "%"})
    assert cid not in [c["id"] for c in resp.json()["conversations"]]
    client.delete(f"/conversations/{cid}")

    # PWA wiring.
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="chatsSearch"' in html, "index.html missing chatsSearch"
    js = (static / "app.js").read_text()
    for want in ("/conversations/search", "chatsSearch", "searchChats"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".chats-search" in css, "style.css missing .chats-search"


def test_conversations_rename():
    """Rename a side chat over HTTP: PATCH /conversations/{id} updates
    the title (trimmed), an unknown id -> 404, and /conversations sits
    behind the API token like the other chat endpoints. The PWA chats
    list carries a rename button wired to it."""
    client = _client()
    cid = client.post("/conversations").json()["id"]
    resp = client.patch(f"/conversations/{cid}",
                        json={"title": "  Renamed chat  "})
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Renamed chat", resp.text
    resp = client.get("/conversations")
    mine = [c for c in resp.json()["conversations"] if c["id"] == cid]
    assert mine and mine[0]["title"] == "Renamed chat", mine
    assert client.patch("/conversations/999999",
                        json={"title": "x"}).status_code == 404
    client.delete(f"/conversations/{cid}")

    # Token gate covers /conversations like /chat.
    from backend.app.config import settings
    original = settings.api_token
    try:
        settings.api_token = "test-token-abc123"
        assert client.get("/conversations").status_code == 401
        headers = {"Authorization": "Bearer test-token-abc123"}
        assert client.get("/conversations",
                          headers=headers).status_code == 200
    finally:
        settings.api_token = original

    # PWA wiring: rename is INLINE in the chats list (the row turns
    # into a text field with Save/Cancel) — no browser prompt.
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("startInlineRename", "chat-rename-btn",
                 "chat-rename-form", "chat-rename-input",
                 "chat-rename-save", '"PATCH"'):
        assert want in js, f"app.js missing {want}"
    assert "Rename chat:" not in js, "app.js still uses the rename prompt"
    assert "renameConversation" not in js, \
        "app.js still has the old renameConversation helper"
    css = (static / "style.css").read_text()
    assert ".chat-rename-btn" in css, "style.css missing .chat-rename-btn"
    assert ".chat-rename-form" in css, "style.css missing .chat-rename-form"



def test_pwa_browser_screenshot_removed():
    """Removal regression: the browser's "Save screenshot" button is
    gone (full-screen redesign) — no button, label, download handler
    or .btn-shot style in the PWA, and no save-screenshot UI in
    Flutter. The live frame itself still shows (browserOverlayImg)."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    js = (static / "app.js").read_text()
    css = (static / "style.css").read_text()
    for gone in ("browserShotBtn", "Save screenshot"):
        assert gone not in html, f"index.html still has {gone}"
        assert gone not in js, f"app.js still has {gone}"
    assert 'a.download = "linda-browser-"' not in js, \
        "app.js still downloads the browser frame"
    assert ".btn-shot" not in css, "style.css still has .btn-shot"
    assert 'id="browserOverlayImg"' in html, \
        "index.html missing the live browser frame"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    assert "Save screenshot" not in dart, \
        "Flutter still has a Save screenshot button"

def test_pwa_header_logo():
    """The header shows the real app icon, not a plain letter (PWA +
    Flutter): index.html uses an <img class="logo"> pointing at
    /icons/icon-192.png (the plain "L" div is gone), the .logo CSS
    fits an image (object-fit), Flutter's LindaLogo renders
    assets/icon.png, and the service-worker cache is v34 so installed
    PWAs pick the new shell up."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert '<img class="logo" src="/icons/icon-192.png"' in html, \
        "index.html header does not use the app icon image"
    assert '<div class="logo"' not in html, \
        "index.html still has the plain-letter logo div"
    css = (static / "style.css").read_text()
    assert ".logo {" in css and "object-fit: cover" in css, \
        "style.css .logo is not image-ready"
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"
    dart = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "Image.asset(" in dart and "'assets/icon.png'" in dart, \
        "Flutter LindaLogo does not use the app icon asset"
    pubspec = (ROOT / "mobile_app" / "pubspec.yaml").read_text()
    assert "assets/icon.png" in pubspec, "pubspec missing icon asset"


def test_premium_header():
    """Premium header + polish (approved mockup): the PWA header has a
    "<Brain> • Online" subtitle under the name and a green "● Ready"
    pill while the server answers with a brain key set — and an amber
    "● No key" pill (subtitle "<Brain> • No key") when the server is
    up but no key is set, so first run never claims to be ready; the
    user bubble is a rich blue gradient with white text; the composer
    input is 28px round with a 48px gradient send button; the browser
    mini preview is a larger 18px card. Flutter mirrors it: AppBar subtitle
    + Ready pill, rich-blue user bubble gradient, white user text."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="brandSub"', "Gemini", 'id="statusPill"'):
        assert want in html, f"index.html missing premium header {want!r}"
    js = (static / "app.js").read_text()
    assert '● Ready' in js and '● No key' in js and 'brandSub' in js, \
        "app.js does not set the Ready / No-key pill / subtitle"
    css = (static / "style.css").read_text()
    for want in (".brand-sub", ".pill-on { color: #15803d; background: #dcfce7",
                 "--user-bubble: linear-gradient(135deg, #3b6fe0",
                 ".msg.user .bubble {\n  background: var(--user-bubble);\n  color: #fff;",
                 "border-radius: 28px", "width: 48px; height: 48px"):
        assert want in css, f"style.css missing premium {want!r}"
    dart_main = (ROOT / "mobile_app" / "lib" / "main.dart").read_text()
    assert "• Online" in dart_main and "_providerLabel" in dart_main \
        and "● Ready" in dart_main, \
        "Flutter AppBar missing subtitle / Ready pill"
    theme = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "0xFF5B8DEF" in theme and "0xFF7C6CF0" in theme, \
        "Flutter user bubble gradient is not the rich blue"
    chat = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart").read_text()
    assert "isUser" in chat and "? Colors.white" in chat, \
        "Flutter user bubble text is not white"


def test_connections_endpoint():
    """GET /connections (Settings Connections card): returns WhatsApp,
    Instagram and Gmail with a status in connected/incomplete/
    not_connected, reusing the existing health checks — no tokens in
    the response. In this clean test env nothing is set up, so all
    three honestly report not_connected. The PWA Settings modal has
    the Connections section and the JS loader; Flutter has the same
    endpoint client + Settings section."""
    from fastapi.testclient import TestClient
    from backend.app.main import app
    c = TestClient(app)
    r = c.get("/connections")
    assert r.status_code == 200, r.status_code
    conns = r.json()["connections"]
    assert [x["id"] for x in conns] == ["whatsapp", "instagram", "gmail"], conns
    for x in conns:
        assert x["status"] in ("connected", "incomplete", "not_connected"), x
        assert isinstance(x["detail"], str) and isinstance(x["hint"], str), x
        # No secret values ever ride in this response — health checks
        # only return labels and short detail/hint strings.
    # Clean env: nothing connected — the card must say so, not fake it.
    assert all(x["status"] == "not_connected" for x in conns), conns
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="connectionsRow"', 'id="connectionsView"',
                 'id="connectionsList"', 'id="connectionsSummary"',
                 'aria-controls="connectionsView"', "Connections"):
        assert want in html, f"index.html missing Connections {want!r}"
    js = (static / "app.js").read_text()
    for want in ("loadConnections", "renderConnections",
                 "renderConnectionDetail", "connDetailId",
                 "All connections", '"/connections"',
                 "renderSecureCard"):
        assert want in js, f"app.js missing Connections wiring {want!r}"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "getConnections" in api and "ConnectionStatus" in api, \
        "Flutter api.dart missing getConnections"
    settings = (ROOT / "mobile_app" / "lib" / "screens" / "settings_screen.dart").read_text()
    assert "_section('Connections')" in settings and "_connectionRow" in settings, \
        "Flutter Settings missing the Connections section"
    assert "_showConnectionDetail" in settings, \
        "Flutter Settings missing the connection detail sheet"



def test_pwa_settings_view_key_connections_wiring():
    """Premium Settings wiring (PWA + Flutter): the saved key shows
    as masked bullets with View/Hide (viewKeyBtn -> POST
    /settings/view-key, Hide re-masks and wipes the DOM value) and
    Remove; Connections is an expandable settings row
    (connectionsRow -> connectionsView) whose list rows open a
    detail view with an "All connections" back button; the chats
    search box sits inside the chats modal. Flutter mirrors
    View/Hide + the connection detail sheet."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="setProviderKey"', 'id="viewKeyBtn"',
                 'id="removeKeyBtn"', 'id="providerKeyState"',
                 ">View<", ">Remove<",
                 'id="connectionsRow"', 'id="connectionsView"',
                 'id="connectionsList"', 'id="connectionsSummary"',
                 'aria-expanded="false"',
                 'aria-controls="connectionsView"',
                 'id="chatsModal"', 'id="chatsSearch"'):
        assert want in html, f"index.html missing {want}"
    # Chats search is inside the chats modal, above the list.
    assert html.index('id="chatsModal"') < html.index('id="chatsSearch"') \
        < html.index('id="chatsList"'), \
        "chatsSearch is not inside the chats modal"
    # Connections live inside Settings, nowhere else in the shell.
    assert html.index('id="settingsModal"') \
        < html.index('id="connectionsRow"') \
        < html.index('id="chatsModal"'), \
        "connections row is not inside the Settings modal"

    js = (static / "app.js").read_text()
    for want in ("viewKeyBtn", "removeKeyBtn", "/settings/view-key",
                 "keyFieldMode", "resetKeyField", "syncKeyButtons",
                 '"••••••••••••"', '"Hide"', '"View"',
                 "connectionsRow", "connectionsView",
                 "connectionsList", "connectionsSummary",
                 "loadConnections", "renderConnections",
                 "renderConnectionDetail", "connDetailId",
                 "All connections", '"/connections"',
                 "chatsSearch", "/conversations/search"):
        assert want in js, f"app.js missing {want}"
    # The expandable row really toggles the sub-view + aria state.
    assert 'connectionsView.classList.toggle("hidden", !opening)' in js
    assert 'connectionsRow.setAttribute("aria-expanded"' in js
    # Hide re-masks via resetKeyField (the revealed key leaves the DOM).
    assert 'keyFieldMode === "revealed"' in js

    css = (static / "style.css").read_text()
    for want in (".key-row", ".key-btn", ".settings-row",
                 ".connections-view", ".conn-row", ".conn-back",
                 ".chats-search"):
        assert want in css, f"style.css missing {want}"

    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "viewProviderKey" in api and "/settings/view-key" in api, \
        "api.dart missing viewProviderKey"
    settings_dart = (ROOT / "mobile_app" / "lib" / "screens"
                     / "settings_screen.dart").read_text()
    for want in ("_viewKey", "_hideKey", "_revealedKey",
                 "'View'", "'Hide'", "'••••••••'",
                 "_section('Connections')", "_connectionRow",
                 "_showConnectionDetail"):
        assert want in settings_dart, f"settings_screen.dart missing {want}"


def test_desktop_launcher():
    """The Windows desktop launcher is shipped and well-formed: the
    .bat reads server.txt, starts the local server only for local
    URLs, waits on /health, and opens an app-mode window (Chrome,
    Edge fallback); the PowerShell script builds the Desktop shortcut
    with the S-logo icon and an -AutoStart flag; the .ico is a real
    multi-size ICO; the guide covers cloud + auto-start + fixes."""
    import struct

    desktop = ROOT / "desktop"
    bat = (desktop / "Linda.bat").read_text()
    for want in ("server.txt", "127.0.0.1", "localhost", "/health",
                 "--app=", "chrome.exe", "msedge.exe",
                 ".venv\\Scripts\\python.exe", "run.py",
                 "goto :local", "goto :open"):
        assert want in bat, f"Linda.bat missing {want!r}"
    ps1 = (desktop / "create-shortcut.ps1").read_text()
    for want in ("WScript.Shell", "CreateShortcut", "Linda.lnk",
                 "linda.ico", "AutoStart", "Startup",
                 'GetFolderPath("Desktop")'):
        assert want in ps1, f"create-shortcut.ps1 missing {want!r}"
    wrapper = (desktop / "create-shortcut.bat").read_text()
    assert "ExecutionPolicy Bypass" in wrapper
    assert "create-shortcut.ps1" in wrapper
    server_txt = (desktop / "server.txt").read_text()
    assert "http://127.0.0.1:8000" in server_txt
    # The .ico is a real multi-size Windows icon — parse the header
    # directly (no PIL dependency in the test venv): 6-byte header,
    # then one 16-byte entry per size (width/height byte, 0 = 256).
    raw = (desktop / "linda.ico").read_bytes()
    reserved, typ, count = struct.unpack("<HHH", raw[:6])
    assert reserved == 0 and typ == 1 and count >= 4, (reserved, typ, count)
    sizes = set()
    for i in range(count):
        w, h = raw[6 + i * 16], raw[6 + i * 16 + 1]
        sizes.add((w or 256, h or 256))
    for want in ((16, 16), (32, 32), (48, 48), (256, 256)):
        assert want in sizes, f"ICO missing size {want}: {sizes}"
    guide = (desktop / "DESKTOP_GUIDE.md").read_text()
    for want in ("create-shortcut.bat", "server.txt", "Auto-start",
                 "Oracle", "Troubleshooting"):
        assert want in guide, f"DESKTOP_GUIDE.md missing {want!r}"


def test_chat_history_ui_wiring():
    """Both apps load the saved transcript on start: the PWA fetches
    /chat/history and renders it below the welcome bubble; the
    Flutter app has the same call and renders it after its welcome."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("/chat/history", "loadChatHistory"):
        assert want in js, f"app.js missing {want}"
    # The export-chat button is GONE (redesign) — no button in the
    # app bar and no export handler left in app.js. (Backup export in
    # Settings is a different feature and stays.)
    html = (static / "index.html").read_text()
    assert 'id="exportChatBtn"' not in html, \
        "index.html still has the export-chat button"
    assert "exportChat" not in js, "app.js still has the export handler"
    dart_api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "getChatHistory" in dart_api, "api.dart missing getChatHistory"
    assert "ChatHistoryMessage" in dart_api
    dart_chat = (ROOT / "mobile_app" / "lib" / "screens"
                 / "chat_screen.dart").read_text()
    assert "_loadChatHistory" in dart_chat
    assert "getChatHistory" in dart_chat


def test_pwa_chat_history_renders():
    """First open starts a fresh new chat (seeded old messages are
    NOT shown); opening that chat from history renders its messages
    below the welcome bubble (Playwright, live server)."""
    import socket
    import urllib.request
    from backend.app import memory as mem
    from backend.app.agent import task_store

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("history render test", f"Playwright not installed here: {e}")

    # Earlier tests spawn task threads (POST /chat) whose late replies
    # touch whichever conversation is most recent — wait for them to
    # finish so the seeded chat stays the one the app opens.
    deadline = time.time() + 30
    while time.time() < deadline:
        if not any(t["status"] in ("running", "waiting_approval")
                   for t in task_store.list_recent(limit=50)):
            break
        time.sleep(0.25)

    probe_cid = mem.create_conversation("Render Probe")
    mem.log_message("user", "render-probe-user-msg",
                    conversation_id=probe_cid)
    mem.log_message("agent", "render-probe-agent-reply",
                    conversation_id=probe_cid)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except Exception:  # noqa: BLE001 — server not up yet
                if time.time() > deadline:
                    raise AssertionError("test server did not come up")
                time.sleep(0.5)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(
                    viewport={"width": 390, "height": 844})
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_timeout(800)
                # The health modal auto-pops when a check fails (VM: fake key).
                if page.locator("#healthModal:not(.hidden)").count():
                    page.locator("#healthClose").click()
                    page.wait_for_timeout(300)
                # Fresh new chat on first open: seeded old messages
                # are not shown until that chat is opened from history.
                assert "render-probe-user-msg" not in \
                    page.locator("#messages").inner_text()
                page.locator("#chatsBtn").click()
                page.wait_for_timeout(500)
                page.locator(".chat-item-main",
                             has_text="Render Probe").click()
                page.locator("#messages").get_by_text(
                    "render-probe-user-msg").wait_for(timeout=15000)
                body = page.locator("#messages").inner_text()
                assert "Hey! I'm Linda" in body, "welcome bubble missing"
                assert "render-probe-user-msg" in body, body
                assert "render-probe-agent-reply" in body, body
                # History renders BELOW the welcome bubble.
                assert body.index("Hey! I'm Linda") < body.index(
                    "render-probe-user-msg")
                # Every bubble carries an HH:MM timestamp under it.
                times = page.locator("#messages .msg-time").all_inner_texts()
                assert len(times) >= 3, times  # welcome + 2 seeded
                import re as _re
                assert all(_re.fullmatch(r"\d{2}:\d{2}", t.strip())
                           for t in times), times
                browser.close()
        except Exception as e:  # noqa: BLE001
            if _skip_if_no_chromium(e):
                return
            raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_conversations_pin():
    """Legacy pin column/endpoint stay harmless after the pin UI was
    removed: the endpoint still answers (old clients/backups), but
    list + search order is purely most-recently-active — a pinned
    flag no longer floats a chat to the top."""
    from backend.app import memory as mem

    client = _client()
    a = client.post("/conversations").json()["id"]
    b = client.post("/conversations").json()["id"]
    try:
        assert mem.set_conversation_pinned(999999, True) is False
        assert mem.set_conversation_pinned(a, True) is True
        # Touch B afterwards: B is most recent, so B lists first even
        # though A carries the legacy pinned flag.
        client.patch(f"/conversations/{b}", json={"title": "B recent"})
        convs = client.get("/conversations").json()["conversations"]
        ids = [c["id"] for c in convs]
        assert ids.index(b) < ids.index(a), ids
        convs = client.get("/conversations/search",
                           params={"q": ""}).json()["conversations"]
        ids = [c["id"] for c in convs]
        assert ids.index(b) < ids.index(a), ids
        # Endpoint still honours the old contract.
        resp = client.post(f"/conversations/{b}/pin",
                           json={"pinned": True})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"pinned": True}, resp.text
        assert client.post("/conversations/999999/pin",
                           json={"pinned": True}).status_code == 404
    finally:
        client.delete(f"/conversations/{a}")
        client.delete(f"/conversations/{b}")


def test_conversations_pin_migration():
    """A database created before pinning existed (conversations table
    with no pinned column) migrates on init: the column appears with
    0 for old chats, listing works, and a second init is a no-op."""
    import sqlite3
    from backend.app import memory as mem

    legacy = TMP / "legacy-pin.db"
    # Isolation: same as test_conversations_migration — a stale file
    # from an earlier run in this process must not break this test.
    legacy.unlink(missing_ok=True)
    conn = sqlite3.connect(legacy)
    conn.execute("""CREATE TABLE conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL DEFAULT 'New chat',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL,
        text TEXT NOT NULL, created_at TEXT NOT NULL,
        conversation_id INTEGER)""")
    conn.execute("""CREATE TABLE memories (
        key TEXT PRIMARY KEY, value TEXT NOT NULL,
        updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE tasks (
        id TEXT PRIMARY KEY, task TEXT NOT NULL, result TEXT,
        status TEXT NOT NULL, created_at TEXT NOT NULL)""")
    conn.execute("INSERT INTO conversations(title, created_at, updated_at) "
                 "VALUES('old chat', '2026-01-01T00:00:00+00:00', "
                 "'2026-01-01T00:00:00+00:00')")
    conn.commit()
    conn.close()

    original = mem.DB_PATH
    try:
        mem.DB_PATH = legacy
        mem.init_db()
        mem.init_db()  # idempotent: no second column, no error
        convs = mem.list_conversations()
        assert len(convs) == 1, convs
        assert convs[0]["title"] == "old chat"
        assert convs[0]["pinned"] is False, convs
        assert mem.set_conversation_pinned(convs[0]["id"], True) is True
        assert mem.list_conversations()[0]["pinned"] is True
    finally:
        mem.DB_PATH = original


def test_conversations_truncate():
    """Truncate a chat over HTTP: POST /conversations/{id}/truncate
    keeps the first N messages (oldest first) and reports kept +
    deleted; keep above the total deletes nothing, keep 0 clears the
    chat, keep < 0 -> 400, unknown id -> 404. The PWA "edit your own
    message" flow truncates here, then resends."""
    from backend.app import memory as mem

    client = _client()
    cid = client.post("/conversations").json()["id"]
    try:
        for i in range(5):
            mem.log_message("user" if i % 2 == 0 else "agent", f"msg {i}",
                            conversation_id=cid)
        resp = client.post(f"/conversations/{cid}/truncate",
                           json={"keep": 2})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"kept": 2, "deleted": 3}, resp.text
        resp = client.get(f"/chat/history?conversation_id={cid}")
        assert [m["text"] for m in resp.json()["messages"]] == [
            "msg 0", "msg 1"], resp.text
        # keep above the total: nothing deleted.
        resp = client.post(f"/conversations/{cid}/truncate",
                           json={"keep": 99})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"kept": 2, "deleted": 0}, resp.text
        # keep 0 clears the chat.
        resp = client.post(f"/conversations/{cid}/truncate",
                           json={"keep": 0})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"kept": 0, "deleted": 2}, resp.text
        assert client.get(
            f"/chat/history?conversation_id={cid}").json()["messages"] == []
        # Validation + unknown id.
        assert client.post(f"/conversations/{cid}/truncate",
                           json={"keep": -1}).status_code == 400
        assert client.post("/conversations/999999/truncate",
                           json={"keep": 1}).status_code == 404
    finally:
        client.delete(f"/conversations/{cid}")


def test_chat_upload():
    """POST /chat/upload: a text file is saved under workspace/uploads
    and answered with its relative path only; a name clash gets -1;
    .exe / extension-less / oversize (> 2 MB) files are 400s; a
    traversal filename is sanitised and never escapes the workspace;
    no file sent -> 400. Uploaded files are deleted afterwards so
    the suite stays re-runnable."""
    from backend.app.config import settings

    client = _client()
    uploads = settings.workspace_dir / "uploads"
    try:
        resp = client.post("/chat/upload", files={
            "file": ("notes.txt", b"hello linda", "text/plain")})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data == {"name": "notes.txt", "size": 11,
                        "path": "uploads/notes.txt"}, data
        assert (uploads / "notes.txt").read_bytes() == b"hello linda"
        assert not data["path"].startswith("/") and "workspace" not in data["path"]

        # Same name again -> -1 suffix, original untouched.
        resp = client.post("/chat/upload", files={
            "file": ("notes.txt", b"second", "text/plain")})
        assert resp.status_code == 200, resp.text
        assert resp.json()["name"] == "notes-1.txt", resp.text
        assert (uploads / "notes-1.txt").read_bytes() == b"second"

        # Traversal in the filename is stripped; nothing escapes uploads/.
        resp = client.post("/chat/upload", files={
            "file": ("../../evil.py", b"bad", "text/x-python")})
        assert resp.status_code == 200, resp.text
        assert resp.json()["name"] == "evil.py", resp.text
        assert not (TMP / "evil.py").exists()
        assert not (settings.workspace_dir / "evil.py").exists()

        # Rejected: executable, no extension, oversize.
        resp = client.post("/chat/upload", files={
            "file": ("setup.exe", b"MZ", "application/octet-stream")})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"], resp.text
        resp = client.post("/chat/upload", files={
            "file": ("noext", b"x", "text/plain")})
        assert resp.status_code == 400, resp.text
        big = b"x" * (2 * 1024 * 1024 + 1)
        resp = client.post("/chat/upload", files={
            "file": ("big.txt", big, "text/plain")})
        assert resp.status_code == 400, resp.text

        # No file sent -> 400.
        resp = client.post("/chat/upload", files={})
        assert resp.status_code == 400, resp.text
    finally:
        for name in ("notes.txt", "notes-1.txt", "evil.py"):
            try:
                (uploads / name).unlink()
            except FileNotFoundError:
                pass


def test_health_uptime():
    """GET /health/detailed reports uptime_seconds (int, >= 0) and
    started_at (ISO-8601 UTC with timezone), with every existing
    field/check unchanged."""
    from datetime import datetime

    client = _client()
    resp = client.get("/health/detailed")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert isinstance(data["uptime_seconds"], int), data
    assert data["uptime_seconds"] >= 0, data
    assert isinstance(data["started_at"], str) and data["started_at"], data
    parsed = datetime.fromisoformat(data["started_at"])
    assert parsed.tzinfo is not None, "started_at must carry UTC timezone"
    for field in ("all_ok", "provider", "model", "gemini_key_set", "checks"):
        assert field in data, f"missing existing field {field}"


def test_pwa_dark_mode():
    """Dark mode (PWA): toggle in Settings, persisted in localStorage
    as "linda-dark-mode", applied via [data-theme="dark"] on <html>
    (with an inline head script so the saved theme applies before
    first paint), and a dark palette in style.css."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="setDarkMode"' in html, "index.html missing setDarkMode"
    assert 'linda-dark-mode' in html, "index.html missing dark-mode head script"
    assert 'data-theme' in html, "index.html missing data-theme"
    js = (static / "app.js").read_text()
    for want in ("linda-dark-mode", "applyDarkMode", "isDarkMode",
                 'setAttribute("data-theme"', "loadDarkMode"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert '[data-theme="dark"]' in css, "style.css missing dark theme"
    for want in ("--bg-gradient", "--agent-bubble", "#appbar", "#composer",
                 ".modal-card", ".chat-item"):
        assert want in css.split('[data-theme="dark"]', 1)[1], \
            f"dark theme missing override for {want}"


def test_pwa_voice_input():
    """Voice input (PWA): mic button + listening hint in index.html,
    Web Speech API in app.js, visible listening state, transcript
    lands in the composer, and the exact toast on unsupported
    browsers."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="micBtn"', 'id="listenHint"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("SpeechRecognition", "webkitSpeechRecognition",
                 "Listening…", "startListening",
                 '"Voice input needs Chrome"', "setListeningUI"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert "#micBtn.listening" in css, "style.css missing mic listening state"


def test_no_pin_fresh_chat_confirm_remove():
    """2026-12-12 user fixes: (1) no pin button anywhere (it looked
    like a location pin) — chat rows keep rename + delete only;
    (2) first open starts a fresh new chat, never reopens the last
    old one, and the fresh chat is created by its first message
    (new_conversation) so history gets no empty chats; (3) a saved
    API key stays saved until another key is given — Settings saves
    without a key field, provider switches and an emptied field
    never wipe it; (4) Remove asks first in a Confirm/Cancel dialog
    (PWA modal + Flutter AlertDialog)."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    html = (static / "index.html").read_text()
    css = (static / "style.css").read_text()
    for gone in ("PIN_SVG", "chat-pin-btn", "togglePinConversation",
                 "Pin chat", "Unpin chat"):
        assert gone not in js, f"app.js still has {gone}"
    assert ".chat-pin-btn" not in css and ".chat-item.pinned" not in css
    for want in ("chat-rename-btn", "chat-del-btn", "openFreshChat",
                 "new_conversation: currentConversationId === null",
                 "removeKeyModal", "removeKeyConfirm", "removeKeyCancel",
                 "Confirm remove"):
        assert want in js or want in html, f"PWA missing {want}"
    assert 'id="removeKeyModal"' in html
    assert "Confirm remove" in html and ">Cancel<" in html
    # Empty edited key field must not send a clear.
    assert 'keyFieldMode === "edit" && setProviderKey.value.trim()' in js
    # First open: init never opens conversations[0].
    init = js[js.index("function initConversations()"):]
    init = init[:init.index("\n  }")]
    assert "conversations[0]" not in init, init
    assert "currentConversationId = null" in init, init

    dart_chat = (ROOT / "mobile_app" / "lib" / "screens"
                 / "chat_screen.dart").read_text()
    dart_api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    dart_set = (ROOT / "mobile_app" / "lib" / "screens"
                / "settings_screen.dart").read_text()
    for gone in ("_togglePin", "pinConversation", "c.pinned",
                 "Pin chat", "Unpin chat"):
        assert gone not in dart_chat and gone not in dart_api, gone
    for want in ("_openFreshChat", "newConversation: _conversationId == null"):
        assert want in dart_chat, f"chat_screen.dart missing {want}"
    assert "'new_conversation': newConversation" in dart_api
    for want in ("_removeKey", "Confirm remove", "'Cancel'",
                 "Remove saved key?"):
        assert want in dart_set, f"settings_screen.dart missing {want}"

    # Backend: first message of a fresh chat creates a NEW chat and
    # lands there; the old chat is untouched.
    client = _client()
    old = client.post("/conversations").json()["id"]
    new_id = None
    try:
        resp = client.post("/chat", json={
            "message": "fresh chat first message",
            "conversation_id": None,
            "new_conversation": True,
        })
        assert resp.status_code == 200, resp.text
        new_id = resp.json()["conversation_id"]
        assert new_id and new_id != old, resp.json()
        hist = client.get("/chat/history",
                          params={"conversation_id": new_id}).json()
        texts = [m["text"] for m in hist["messages"]]
        assert "fresh chat first message" in texts, texts
        hist_old = client.get("/chat/history",
                              params={"conversation_id": old}).json()
        assert hist_old["messages"] == [], hist_old
    finally:
        client.delete(f"/conversations/{old}")
        if new_id:
            client.delete(f"/conversations/{new_id}")

    # Backend key persistence: save a key, then saves that omit the
    # key field (incl. provider switches) keep it; only an explicit
    # empty key (the confirmed Remove) clears it.
    from backend.app.config import settings
    orig_groq = settings.groq_api_key
    orig_provider = settings.provider
    fake_key = "gsk-fake-persist-key-0123456789abcdef"
    try:
        resp = client.post("/settings", json={"groq_api_key": fake_key})
        assert resp.status_code == 200, resp.text
        assert settings.groq_api_key == fake_key
        resp = client.post("/settings", json={"provider": "groq"})
        assert resp.status_code == 200, resp.text
        assert settings.groq_api_key == fake_key, "provider switch wiped key"
        resp = client.post("/settings", json={"provider": "gemini",
                                              "max_agent_steps": 9})
        assert resp.status_code == 200, resp.text
        assert settings.groq_api_key == fake_key, "plain save wiped key"
        resp = client.get("/settings")
        assert resp.json()["groq_key_set"] is True, resp.text
        assert fake_key not in resp.text
        resp = client.post("/settings", json={"groq_api_key": ""})
        assert resp.status_code == 200, resp.text
        assert not settings.groq_api_key, "explicit remove did not clear"
    finally:
        settings.groq_api_key = orig_groq
        settings.provider = orig_provider


def test_pwa_edit_message():
    """Edit your own message (PWA): pencil button on user bubbles,
    text loads back into the composer, send first truncates the
    conversation (POST /conversations/{id}/truncate {"keep": N})
    and only then re-sends the edited text."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="editHint"', 'id="editCancelBtn"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("attachEditButton", "edit-btn", "startEditMessage",
                 "submitEdit", "cancelEdit", "editingMsg",
                 '/truncate', '"keep"', "chatMsgCount",
                 "Couldn't edit that message"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".edit-btn", ".edit-hint"):
        assert want in css, f"style.css missing {want}"
    # The endpoint itself honours the contract.
    client = _client()
    resp = client.post("/conversations/999999/truncate", json={"keep": 0})
    assert resp.status_code in (200, 404), resp.text


def test_pwa_code_block_copy():
    """Copy button on code blocks (PWA): fenced ``` blocks in replies
    render as <pre><code> with a Copy button (Clipboard API +
    textarea fallback, "Copied" feedback), via one delegated
    listener on #messages."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("renderMessageHtml", "code-block", "code-copy-btn",
                 "code-lang", '"Copied"', "copyTextFallback",
                 "navigator.clipboard"):
        assert want in js, f"app.js missing {want}"
    # The renderer is used on every path that shows a reply.
    for want in ("renderMessageHtml(text)", "renderMessageHtml(errText)"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".code-block", ".code-copy-btn", ".code-copy-btn.copied"):
        assert want in css, f"style.css missing {want}"


def test_pwa_draft_autosave():
    """Draft auto-save (PWA): the composer text is saved per open
    chat (localStorage key includes the conversation id) as the
    user types, restored when the chat reopens, cleared on send."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("linda-draft-", "draftKey", "saveDraftNow",
                 "scheduleDraftSave", "restoreDraft", "clearDraft",
                 "readDraft"):
        assert want in js, f"app.js missing {want}"
    assert 'localStorage.setItem(draftKey()' in js, "draft not saved"
    assert "restoreDraft()" in js, "draft not restored on open"


def test_pwa_offline_reconnect():
    """Offline indicator + auto-reconnect (PWA): a banner shows on a
    network failure of /health or /chat, /health is retried with
    backoff (2s, 5s, 10s, then 15s), and the first success hides
    the banner and restores Ready."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="offlineBanner"' in html, "index.html missing offlineBanner"
    assert "Offline — reconnecting…" in html, "banner text missing"
    js = (static / "app.js").read_text()
    for want in ("markOffline", "markOnline", "scheduleOfflineRetry",
                 "OFFLINE_BACKOFF", "offlineRetryTimer", "Back online",
                 "showOfflineBanner", "hideOfflineBanner"):
        assert want in js, f"app.js missing {want}"
    assert "2000, 5000, 10000, 15000" in js, "backoff schedule wrong"
    css = (static / "style.css").read_text()
    assert ".offline-banner" in css, "style.css missing .offline-banner"


def test_pwa_file_upload():
    """File upload UI (PWA): attach button + file picker in the
    composer, multipart field "file" to POST /chat/upload, then a
    chat message pointing Linda at the file; upload errors are
    toasts, and a missing endpoint fails gracefully. The uploaded
    file is deleted afterwards so the suite stays re-runnable."""
    from backend.app.config import settings

    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="attachBtn"', 'id="fileInput"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("uploadFile", "/chat/upload", "FormData",
                 'formData.append("file", file)',
                 '"I attached "', '" — please read it: "',
                 "File upload isn't available on this server yet."):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert "#attachBtn" in css, "style.css missing #attachBtn"
    # The endpoint itself honours the contract.
    client = _client()
    try:
        resp = client.post("/chat/upload", files={"file": ("x.txt", b"hi")})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["name"] == "x.txt" and data["path"] == "uploads/x.txt", data
    finally:
        try:
            (settings.workspace_dir / "uploads" / "x.txt").unlink()
        except FileNotFoundError:
            pass


def test_pwa_install_splash():
    """PWA install + splash: beforeinstallprompt is stashed and an
    "Install app" button in Settings calls prompt(); a splash
    overlay with the logo + "Linda" shows while loading and fades
    out once the app is ready."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="splash"', 'id="installAppBtn"', 'class="splash-logo"',
                 'src="/icons/icon-192.png"', "Linda</span>"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("beforeinstallprompt", "deferredInstallPrompt",
                 "hideSplash", "splash-hide", ".prompt()"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".splash", ".splash-hide", ".splash-logo", ".splash-name"):
        assert want in css, f"style.css missing {want}"
    # The service worker cache is bumped to v30 with this batch.
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"


def test_pwa_health_panel():
    """Health panel UI (PWA): the Status modal is one panel with
    sections — uptime, model in use, token/config status,
    connections summary — calling GET /health/detailed and
    GET /connections; uptime renders as "3h 12m" and is omitted
    when the server does not report it."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("formatUptime", "renderHealth", "health-section",
                 "uptime_seconds", "started_at", "/connections",
                 "Connections", "Uptime: ", "Active brain: "):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".health-section" in css, "style.css missing .health-section"
    # The endpoint itself reports the uptime fields the panel reads.
    client = _client()
    resp = client.get("/health/detailed")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "uptime_seconds" in data and "started_at" in data, data
    assert isinstance(data["uptime_seconds"], int), data
    resp = client.get("/connections")
    assert resp.status_code == 200, resp.text
    assert "connections" in resp.json(), resp.text


def test_backup_export_restore():
    """Backup: GET /backup/export returns every chat + transcript,
    saved facts and task history — and NO secrets (the fake Gemini
    key never appears in it). POST /backup/restore merges by default
    (nothing current is deleted), rejects a damaged file and a wrong
    version, and replace only runs with confirm_replace=true."""
    client = _client()
    cid = client.post("/conversations").json()["id"]
    resp = client.post("/chat", json={
        "message": "backup probe message", "conversation_id": cid})
    assert resp.status_code == 200, resp.text
    memory.remember("backup-fact", "backup-fact-value")
    memory.log_task("task-backup-1", "backup probe task", "ok", "done")

    resp = client.get("/backup/export")
    assert resp.status_code == 200, resp.text
    backup = resp.json()
    assert backup["app"] == "linda" and backup["version"] == 1, backup
    assert "AIzaFakeTestKey1234567890abcdef" not in str(backup), \
        "backup leaks the Gemini key"
    mine = [c for c in backup["conversations"] if c["id"] == cid]
    assert mine, "exported backup is missing the test chat"
    assert "backup probe message" in [
        m["text"] for m in mine[0]["messages"]], mine[0]
    assert {"key": "backup-fact", "value": "backup-fact-value"} in \
        backup["memories"], backup["memories"]
    assert "task-backup-1" in [t["id"] for t in backup["tasks"]], backup["tasks"]

    # Merge: delete the chat, restore the backup, the chat comes back
    # as a NEW chat alongside whatever is current.
    client.delete(f"/conversations/{cid}")
    resp = client.post("/backup/restore", json={"backup": backup})
    assert resp.status_code == 200, resp.text
    assert resp.json()["mode"] == "merge", resp.text
    assert resp.json()["restored"]["conversations"] >= 1, resp.text
    resp = client.get("/conversations/search", params={"q": "backup probe"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["conversations"], "merged chat did not come back"

    # Damaged files are rejected before anything is written.
    assert client.post("/backup/restore",
                       json={"backup": {"nope": True}}).status_code == 400
    bad_version = dict(backup, version=99)
    assert client.post("/backup/restore",
                       json={"backup": bad_version}).status_code == 400
    # Replace without the confirm flag is refused.
    resp = client.post("/backup/restore",
                       json={"backup": backup, "mode": "replace"})
    assert resp.status_code == 400, resp.text
    # Replace WITH confirm restores the backup as-is.
    resp = client.post("/backup/restore", json={
        "backup": backup, "mode": "replace", "confirm_replace": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["mode"] == "replace", resp.text
    resp = client.get("/conversations/search", params={"q": "backup probe"})
    assert resp.json()["conversations"], "replaced chat did not come back"


def test_task_history_endpoint():
    """Task history: GET /tasks/history serves the saved log (SQLite)
    — finished tasks with their result and status — newest first,
    and the limit is clamped to 1–100."""
    client = _client()
    memory.log_task("task-hist-1", "history probe one", "done ok", "done")
    memory.log_task("task-hist-2", "history probe two", "", "error")
    resp = client.get("/tasks/history")
    assert resp.status_code == 200, resp.text
    tasks = resp.json()["tasks"]
    mine = [t for t in tasks if t["id"] in ("task-hist-1", "task-hist-2")]
    assert len(mine) == 2, tasks
    assert mine[0]["id"] == "task-hist-2", "newest task is not first"
    assert mine[0]["status"] == "error" and mine[1]["status"] == "done"
    resp = client.get("/tasks/history", params={"limit": 1})
    assert len(resp.json()["tasks"]) == 1, resp.text
    resp = client.get("/tasks/history", params={"limit": 500})
    assert len(resp.json()["tasks"]) <= 100, resp.text



def test_browser_bookmarks_removed():
    """Removal regression: the bookmark endpoints are gone
    (full-screen redesign) — GET /browser/bookmarks is a 404 and
    POST/DELETE are 405, so no client can save or list bookmarks.
    The browser endpoints that remain still answer."""
    client = _client()
    assert client.get("/browser/bookmarks").status_code == 404
    assert client.post("/browser/bookmarks", json={
        "url": "https://example.com/kaggle",
        "title": "Kaggle"}).status_code == 405
    assert client.delete("/browser/bookmarks/1").status_code in (404, 405)
    assert client.get("/browser/state").status_code == 200

def test_browser_open_validation():
    """POST /browser/open validates its input: an empty URL is a 400
    with a plain-English message. (A real open launches Chromium and
    is verified live, not in the smoke suite.)"""
    client = _client()
    resp = client.post("/browser/open", json={"url": "   "})
    assert resp.status_code == 400, resp.text
    assert "URL" in resp.json()["detail"], resp.text
    resp = client.post("/browser/open", json={"url": "has space.com/x y"})
    assert resp.status_code == 400, resp.text


def test_service_worker_never_caches_api():
    """The service worker caches ONLY the app shell. Its fetch handler
    must send every non-shell request (every API call) to the network
    and must never put an arbitrary GET response into the cache — the
    old handler cached API GETs at first load, so a list fetched once
    kept showing its first (stale) answer after a reload."""
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"
    for want in ("isShell", "SHELL_FILES.indexOf(url.pathname)",
                 "event.respondWith(fetch(event.request))",
                 'fetch(event.request, { cache: "no-cache" })'):
        assert want in sw, f"sw.js missing {want}"
    # Runtime caching is allowed ONLY for shell code (network-first
    # refresh), guarded by the isShell check above it. (The install
    # handler has its own cache.put for the shell list — that one is
    # install-time, not runtime, so it doesn't count here.)
    assert "isCode" in sw and sw.index("isShell") < sw.index(
        "cache.put(event.request, copy)")
    assert 'url.pathname === "/health/detailed"' not in sw, \
        "sw.js still has the old per-path API allowlist"


def test_pwa_backup():
    """Backup & restore (PWA, Settings): an Export button downloads
    the backup as JSON (GET /backup/export), a Restore button reads a
    .json file and POSTs it to /backup/restore (merge, or replace with
    an explicit double confirm). The service-worker cache is v34
    with this batch."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ("backupExportBtn", "backupRestoreBtn",
                 "backupFileInput", "Backup &amp; restore"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("exportBackup", "restoreBackupFile", "sendRestore",
                 "/backup/export", "/backup/restore", "confirm_replace",
                 "linda-backup-", "backupMsgEl"):
        assert want in js, f"app.js missing {want}"
    # Regression: the status-message helper and its DOM element must
    # NOT share the name backupMsg — the var assignment once overwrote
    # the function, so every backupMsg("...") call threw
    # "backupMsg is not a function" and restore showed nothing.
    assert "var backupMsg = " not in js, \
        "app.js still has var backupMsg shadowing function backupMsg"
    assert "function backupMsg(text, isError)" in js, \
        "app.js missing the backupMsg helper"
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v39" in sw, "service worker cache not bumped to v39"



def test_chats_search_inside_modal():
    """Chat search lives INSIDE the chats list only (redesign): the
    PWA chats modal carries the search box wired to
    GET /conversations/search, and the old in-chat find bar
    (findBtn/findBar/highlighting) is gone from PWA + Flutter.
    Flutter's search box sits inside the history sheet."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="chatsSearch"' in html, "index.html missing chatsSearch"
    # Inside the chats modal, above the list it filters.
    assert html.index('id="chatsModal"') < html.index('id="chatsSearch"') \
        < html.index('id="chatsList"'), \
        "chatsSearch is not inside the chats modal above the list"
    js = (static / "app.js").read_text()
    for want in ("chatsSearch", "searchChats", "/conversations/search"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".chats-search" in css, "style.css missing .chats-search"
    # The in-chat find bar is gone everywhere.
    for gone in ("findBtn", "findBar", "findInput", "findCount",
                 "findPrev", "findNext", "findClose"):
        assert gone not in html, f"index.html still has {gone}"
        assert gone not in js, f"app.js still has {gone}"
    for gone in ("runFind", "stepFind", "openFind", "closeFind",
                 "find-hit", "find-current"):
        assert gone not in js, f"app.js still has {gone}"
    for gone in (".find-bar", "mark.find-hit", ".find-current"):
        assert gone not in css, f"style.css still has {gone}"
    dart = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart"
            ).read_text()
    for want in ("searchConversations", "searchCtrl", "searchResults",
                 "Search chats"):
        assert want in dart, f"chat_screen.dart missing {want}"
    for gone in ("_runFind", "_stepFind", "_findMatches",
                 "_highlightSpans"):
        assert gone not in dart, f"chat_screen.dart still has {gone}"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "/conversations/search" in api, \
        "api.dart missing the conversations search endpoint"
    assert (ROOT / "mobile_app" / "assets" / "icons" / "search.svg"
            ).exists(), "search.svg icon missing"

def test_pwa_task_notifications():
    """Task-finish notifications (PWA): a Settings toggle asks the
    browser for Notification permission once; when a task finishes
    while the tab is in the background, finishTaskUI shows a system
    notification (done / stopped / failed). Off by default."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="setNotifyFinish"' in html, \
        "index.html missing notify toggle"
    js = (static / "app.js").read_text()
    for want in ("notifyTaskFinished", "notifyOnFinishEnabled",
                 "NOTIFY_KEY", "Notification.requestPermission",
                 "document.hidden", "new Notification"):
        assert want in js, f"app.js missing {want}"
    assert "notifyTaskFinished(task.status, text)" in js, \
        "finishTaskUI does not notify on task finish"


def test_pwa_font_size():
    """Text size (PWA + Flutter): a Settings select (Small / Medium /
    Large) applies via [data-font-size] on <html> before first paint
    (inline head script, like dark mode) and persists in localStorage;
    Flutter has the same three sizes via FontSizePrefs + a Settings
    dropdown, applied to bubble text."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="setFontSize"' in html, "index.html missing setFontSize"
    assert "linda-font-size" in html, \
        "index.html inline script does not apply the saved font size"
    js = (static / "app.js").read_text()
    for want in ("applyFontSize", "FONT_SIZE_KEY", "data-font-size"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert 'html[data-font-size="small"]' in css, \
        "style.css missing small font size"
    assert 'html[data-font-size="large"]' in css, \
        "style.css missing large font size"
    storage = (ROOT / "mobile_app" / "lib" / "storage.dart").read_text()
    assert "FontSizePrefs" in storage, "storage.dart missing FontSizePrefs"
    theme = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "chatFontSize" in theme, "theme.dart missing chatFontSize"
    settings = (ROOT / "mobile_app" / "lib" / "screens" /
                "settings_screen.dart").read_text()
    assert "onFontSizeChanged" in settings, \
        "settings_screen.dart missing font size selector"


def test_pwa_welcome_tour():
    """Welcome tour (PWA + Flutter): four short steps (chat,
    full-screen browser, connections, settings) in a modal — shown once
    automatically on first run (localStorage / secure-storage flag),
    reopenable from Settings → Help, and Skip/Back/Next/Done."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ("tourModal", "tourStepTitle", "tourStepText",
                 "tourDots", "tourNext", "tourBack", "tourSkip",
                 "tourBtn"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("TOUR_STEPS", "openTour", "closeTour", "TOUR_KEY",
                 "linda-tour-done", "renderTourStep",
                 "healthSettledOk", "anyModalOpen",
                 "clearInterval(tourTimer)"):
        assert want in js, f"app.js missing {want}"
    assert "fills the screen" in js and "Take control" in js, \
        "tour does not describe the full-screen browser"
    css = (static / "style.css").read_text()
    assert ".tour-dot" in css, "style.css missing .tour-dot"
    storage = (ROOT / "mobile_app" / "lib" / "storage.dart").read_text()
    assert "TourPrefs" in storage, "storage.dart missing TourPrefs"
    main = (ROOT / "mobile_app" / "lib" / "main.dart").read_text()
    for want in ("_WelcomeTourDialog", "_showTour", "loadTourDone"):
        assert want in main, f"main.dart missing {want}"


def test_pwa_task_history():
    """Task history / Activity (PWA + Flutter): an Activity button
    opens a modal listing finished tasks from GET /tasks/history
    (the durable SQLite log) with status pills and results; Flutter
    shows the same as a "Past tasks (saved)" section on the Tasks tab."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ("activityBtn", "activityModal", "activityList",
                 "activityRefresh"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("loadActivity", "renderActivity", "/tasks/history",
                 "act-pill"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".activity-row" in css, "style.css missing .activity-row"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "TaskHistoryEntry" in api, "api.dart missing TaskHistoryEntry"
    assert "getTaskHistory" in api, "api.dart missing getTaskHistory"
    tasks = (ROOT / "mobile_app" / "lib" / "screens" /
             "tasks_screen.dart").read_text()
    assert "Past tasks (saved)" in tasks, \
        "tasks_screen.dart missing the past-tasks section"



def test_pwa_fullscreen_browser_wiring():
    """Full-screen browser (PWA + Flutter): tab bar, address bar,
    back/forward/reload, minimize/close in the top corner and
    Take control / Give back at the bottom; app.js sends
    navigate/new_tab/close_tab/switch_tab/back/forward/reload.
    The removed pieces stay removed: no screenshot/bookmark buttons,
    no typing row, no bookmarks list, no lightbox, no export-chat
    button, no in-chat find bar. Flutter mirrors it with BrowserTab
    tabs and no Bookmark class/getBookmarks/_saveBookmark."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="browserOverlay"', 'id="browserTabs"',
                 'id="browserNewTab"', 'id="browserAddr"',
                 'id="browserBackBtn"', 'id="browserFwdBtn"',
                 'id="browserReloadBtn"', 'id="browserMinBtn"',
                 'id="browserCloseBtn"', 'id="browserViewport"',
                 'id="browserOverlayImg"', 'id="browserControlBtn"',
                 'id="browserStopBtn"', 'id="browserPill"',
                 "Take control", "Minimize"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("openBrowserOverlay", "hideBrowserOverlay",
                 "minimizeBrowser", "closeBrowserView",
                 "renderBrowserTabs", "sendBrowserInput",
                 'type: "navigate"', 'type: "new_tab"',
                 'type: "close_tab"', 'type: "switch_tab"',
                 'type: "back"', 'type: "forward"',
                 'type: "reload"', "Give back to Linda",
                 "/browser/state", "/browser/control",
                 "/browser/input"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".browser-overlay", ".browser-tabbar",
                 ".browser-navbar", ".browser-tab",
                 ".browser-control-btn", ".browser-pill"):
        assert want in css, f"style.css missing {want}"
    # Removed UI stays removed in all three PWA files.
    for gone in ("browserShotBtn", "browserBookmarkBtn",
                 "browserTypeRow", "bookmarksList", "shotLightbox",
                 "exportChatBtn", "findBtn", "findBar",
                 "Save screenshot", "Saved pages"):
        assert gone not in html, f"index.html still has {gone}"
        assert gone not in js, f"app.js still has {gone}"
        assert gone not in css, f"style.css still has {gone}"
    for gone in ("loadBookmarks", "renderBookmarks", "openBookmark",
                 "deleteBookmark", "/browser/bookmarks"):
        assert gone not in js, f"app.js still has {gone}"
    for gone in (".bookmarks-list", ".btn-bookmark", ".btn-shot"):
        assert gone not in css, f"style.css still has {gone}"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    for want in ("class BrowserTab", "class BrowserState",
                 "activeTabId", "browserInput"):
        assert want in api, f"api.dart missing {want}"
    for gone in ("class Bookmark", "getBookmarks", "saveBookmark",
                 "deleteBookmark"):
        assert gone not in api, f"api.dart still has {gone}"
    dart = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart"
            ).read_text()
    for want in ("_BrowserFullScreen", "_addressCtrl", "_navigate",
                 "'navigate'", "'new_tab'", "'close_tab'",
                 "'switch_tab'", "Take control",
                 "Give back to Linda", "Minimize"):
        assert want in dart, f"chat_screen.dart missing {want}"
    for gone in ("_saveBookmark", "_openBookmark", "_deleteBookmark",
                 "Saved pages", "Type into the browser",
                 "Save screenshot"):
        assert gone not in dart, f"chat_screen.dart still has {gone}"

# --- Deep quality round regressions ---------------------------------------
def test_deep_api_hardening():
    """No API docs map, no wildcard CORS, security headers, input caps,
    and the removed bookmark endpoints refusing writes (405)."""
    client = _client()
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    resp = client.options("/chat", headers={
        "Origin": "https://evil.example",
        "Access-Control-Request-Method": "POST"})
    assert resp.headers.get("access-control-allow-origin") != "*"
    resp = client.get("/health")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert client.post("/chat", json={
        "message": "x" * 50001}).status_code == 400
    # Bookmarks are removed: writes are refused outright (405),
    # whatever scheme/credentials the URL carries.
    assert client.post("/browser/bookmarks", json={
        "url": "javascript:alert(1)"}).status_code == 405
    assert client.post("/browser/bookmarks", json={
        "url": "https://user:pass@example.com/"}).status_code == 405
    assert client.get("/browser/bookmarks").status_code == 404
    assert client.post("/browser/input", json={
        "type": "click", "x": 99999, "y": 1}).status_code == 400


def test_deep_backup_and_webhook_robustness():
    """Malformed backups/webhooks are clean 400/200, never 500."""
    client = _client()
    bad_title = {"app": "linda", "version": 1, "conversations": [
        {"title": 123, "messages": []}], "memories": [], "tasks": []}
    assert client.post("/backup/restore", json={
        "backup": bad_title}).status_code == 400
    dup = {"app": "linda", "version": 1, "conversations": [
        {"id": 1, "messages": []}, {"id": 1, "messages": []}],
        "memories": [], "tasks": []}
    assert client.post("/backup/restore", json={
        "backup": dup, "mode": "replace",
        "confirm_replace": True}).status_code == 400
    # Unsigned malformed deliveries ack 200 only with no app secret
    # configured and auto-reply off — an earlier test may have saved
    # a secret to the temp .env and a settings refresh resurrected
    # it, so pin that state here instead of depending on order.
    from backend.app.config import settings as _settings
    from backend.app.messaging import store as _msg_store
    _orig = (_settings.whatsapp_app_secret,
             _settings.instagram_app_secret,
             _msg_store.get_platform_enabled("whatsapp"),
             _msg_store.get_platform_enabled("instagram"))
    _settings.whatsapp_app_secret = ""
    _settings.instagram_app_secret = ""
    _msg_store.set_platform_enabled("whatsapp", False)
    _msg_store.set_platform_enabled("instagram", False)
    try:
        assert client.post("/webhook/whatsapp", json={
            "entry": ["x"]}).status_code == 200
        assert client.post("/webhook/instagram", json={
            "entry": [{"messaging": ["x"]}]}).status_code == 200
    finally:
        (_settings.whatsapp_app_secret,
         _settings.instagram_app_secret) = _orig[:2]
        _msg_store.set_platform_enabled("whatsapp", _orig[2])
        _msg_store.set_platform_enabled("instagram", _orig[3])
    from backend.app.messaging import store as msg_store
    assert msg_store.mark_message_seen("whatsapp", "deep-dedupe-1")
    # Same id on the other platform is a different message.
    assert msg_store.mark_message_seen("instagram", "deep-dedupe-1")
    assert not msg_store.mark_message_seen("whatsapp", "deep-dedupe-1")


def test_deep_tool_safety():
    """Workspace root undeletable, bounded reads, git/kaggle/browser
    argument + path injection refused, messaging string booleans."""
    from backend.app.tools import (browser_tool, code_run, kaggle_tool,
                                   messaging_tool)
    files_tool.files_write("deep/keep.txt", "keep")
    try:
        files_tool.files_delete(".")
        raise AssertionError("workspace root delete was allowed")
    except ValueError:
        pass
    assert files_tool.files_read("deep/keep.txt") == "keep"
    files_tool.files_write("deep/big.txt", "y" * 50000)
    assert len(files_tool.files_read("deep/big.txt")) < 13000
    for fn in (lambda: github_tool.github_clone("--upload-pack=touch x", "d"),
               lambda: github_tool.github_push("d", remote="--force"),
               lambda: kaggle_tool._dest("../outside", "comp"),
               lambda: kaggle_tool._dest("kaggle_data", "../comp"),
               lambda: browser_tool._validate_url("file:///home/user/.env"),
               lambda: browser_tool._validate_url("javascript:alert(1)")):
        try:
            fn()
            raise AssertionError("unsafe call was allowed")
        except ValueError:
            pass
    assert browser_tool._validate_url("example.com") == \
        "https://example.com"
    # "false" as a string must turn auto-reply OFF, never on.
    out = messaging_tool.set_messaging("whatsapp", "false")
    assert "already off" in out or "now off" in out, out
    # run_python timeout type/clamp + bounded output.
    files_tool.files_write("deep/noisy.py",
                           "print('z' * 200000)\n")
    try:
        code_run.run_python("deep/noisy.py", timeout="bad")
        raise AssertionError("bad timeout accepted")
    except ValueError:
        pass
    out = code_run.run_python("deep/noisy.py", timeout=99999)
    assert "Exit code: 0" in out and len(out) < 10000


def test_deep_agent_robustness():
    """Braces in strings parse; malformed model fields degrade cleanly;
    task store copies are isolated."""
    parsed = agent.extract_json(
        'prefix {"thought": "use {name} } here", "action": "finish", '
        '"answer": "ok"} suffix')
    assert parsed and parsed["answer"] == "ok", parsed
    replies = iter([
        '{"thought": 5, "action": ["finish"], "args": "nope"}',
        '{"thought": "done", "action": "finish", "answer": 42}',
    ])

    def stub(messages, temperature=0.2, timeout=180):
        return next(replies)

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub)
    try:
        task_id = agent.task_store.create("malformed probe")
        agent.run_task(task_id, "malformed probe")
        task = agent.task_store.get(task_id)
        assert task["status"] == "done" and task["result"] == "42", task
        task["steps"].append({"action": "mutated"})
        assert all(s.get("action") != "mutated"
                   for s in agent.task_store.get(task_id)["steps"])
    finally:
        brain.chat_stream = original


def test_deep_config_and_memory_caps():
    """Env max-steps clamp, memory fact caps at the store layer."""
    from backend.app import config as _config
    from backend.app.config import settings
    env_file = TMP / "deep.env"
    original = _config.ENV_PATH
    try:
        _config.ENV_PATH = env_file
        env_file.write_text("MAX_AGENT_STEPS=9999\n")
        settings.refresh()
        assert settings.max_steps == 50
        env_file.write_text("MAX_AGENT_STEPS=0\n")
        settings.refresh()
        assert settings.max_steps == 1
    finally:
        _config.ENV_PATH = original
        settings.refresh()
    memory.remember("deep-cap", "v" * 900)
    assert len(memory.recall("deep-cap")) == 500
    memory.delete_memory("deep-cap")


def test_deep_pwa_accessibility_wiring():
    """Chats modal closes on Escape/backdrop, focus is managed,
    offline events are heard, live regions exist, SW is network-first
    for shell code."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    assert "closeModal(chatsModal)" in js
    assert "modalReturnFocus" in js
    assert 'addEventListener("offline"' in js
    html = (static / "index.html").read_text()
    assert 'id="toast" class="toast hidden" role="status"' in html
    assert 'aria-label="Fact name"' in html
    sw = (static / "sw.js").read_text()
    assert "network first" in sw and "linda-shell-v39" in sw



def _contrast_ratio(fg, bg):
    """WCAG relative-luminance contrast ratio between two #rrggbb colours."""
    def lum(hexs):
        r, g, b = (int(hexs[i:i + 2], 16) / 255 for i in (1, 3, 5))
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = f(r), f(g), f(b)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    la, lb = lum(fg), lum(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_pwa_accessibility_round1():
    """Accessibility round 1 (Dec 2026): keyboard focus is visible and
    trapped in modals, Escape closes everything, live regions announce
    status/approval, the live browser image is keyboard
    reachable, and white text/icons on coloured surfaces actually meet
    contrast (4.5:1 for text, 3:1 for icons) — several of these were
    below 2.5:1 before (pastel gradient buttons, pale placeholder,
    light-red stop/mic states)."""
    import re

    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    js = (static / "app.js").read_text()
    css = (static / "style.css").read_text()

    # Focus trap: Tab cycles inside the open modal, never the page
    # behind it; focus is pulled back if it somehow left the dialog.
    for want in ("TRAPPABLE_MODALS", "focusables",
                 "open.contains(document.activeElement)",
                 "first.focus()", "last.focus()"):
        assert want in js, f"app.js missing focus-trap piece: {want}"
    # A visible focus ring on every button/link (inputs already had
    # a box-shadow ring; buttons had nothing at all).
    assert "button:focus-visible" in css, "style.css missing :focus-visible rule"
    assert "outline: 2px solid var(--accent)" in css
    # Escape closes the phone steps sheet as well as every modal.
    assert "closeSheet(); // Esc also closes" in js
    # Live regions / roles.
    assert 'id="statusPill" class="pill pill-off" role="status" aria-live="polite"' in html,         "status pill has no live region"
    assert 'id="approvalCard" class="approval hidden" role="alert"' in html,         "approval card has no alert role"
    assert 'aria-controls="stepsCol"' in html, "steps button lacks aria-controls"
    assert 'setAttribute("aria-expanded", "true")' in js, "openSheet lacks aria-expanded"
    assert 'setAttribute("aria-expanded", "false")' in js, "closeSheet lacks aria-expanded"
    # Full-screen browser: a real dialog; minimize/close return to
    # chat (the old screenshot lightbox is gone).
    assert 'id="browserOverlay" class="browser-overlay hidden" role="dialog" aria-modal="true"' in html, \
        "browser overlay is not an aria-modal dialog"
    for want in ("openBrowserOverlay", "hideBrowserOverlay",
                 "minimizeBrowser", "closeBrowserView"):
        assert want in js, f"app.js missing overlay helper {want}"
    assert "openLightbox" not in js and "shotLightbox" not in html, \
        "the screenshot lightbox came back"
    # Live browser image: keyboard-reachable, Enter/Space enlarges.
    assert 'tabindex="0" role="button"' in html,         "browser live image is not keyboard-focusable"
    assert 'browserLiveImg.addEventListener("keydown"' in js

    # Contrast: every surface carrying white text must be >= 4.5:1,
    # every icon stroke/fill on white glass must be >= 3:1.
    def gradient_stops(decl):
        m = re.search(re.escape(decl) + r"[^;]*", css)
        assert m, f"missing CSS declaration {decl}"
        stops = re.findall(r"#[0-9a-f]{6}", m.group(0))
        assert stops, f"no colour stops in {decl}"
        return stops

    def rule_body(selector):
        m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
        assert m, f"missing CSS rule {selector}"
        return m.group(1)

    for name, stops, floor in (
            ("--accent-2 (primary green buttons)",
             re.findall(r"#[0-9a-f]{6}",
                        re.search(r"--accent-2:\s*(#[0-9a-f]{6})", css).group(0)),
             4.5),
            ("--user-bubble", gradient_stops("--user-bubble"), 4.5),
            ("--gradient-accent (send / take-control / rename-save)",
             gradient_stops("--gradient-accent"), 4.5),
            (".browser-control-btn.controlled (give-back green)",
             re.findall(r"#[0-9a-f]{6}",
                        rule_body(".browser-control-btn.controlled")), 4.5),
            ("#stopBtn",
             re.findall(r"#[0-9a-f]{6}", rule_body("#stopBtn")), 4.5),
            ("#micBtn.listening (white glyph is an icon)",
             re.findall(r"#[0-9a-f]{6}", rule_body("#micBtn.listening")), 3.0),
            (".code-copy-btn.copied",
             re.findall(r"#[0-9a-f]{6}", rule_body(".code-copy-btn.copied")), 4.5)):
        for stop in stops:
            ratio = _contrast_ratio("#ffffff", stop)
            assert ratio >= floor, \
                f"{name}: white on {stop} is {ratio:.2f}:1, below {floor}:1"
    # Composer placeholder, light and dark.
    assert _contrast_ratio(
        "#ffffff",
        re.search(r"#input::placeholder \{ color: (#[0-9a-f]{6})", css).group(1)) >= 4.5, \
        "light placeholder contrast below 4.5:1"
    assert _contrast_ratio(
        "#1e293b",
        re.search(r'\[data-theme="dark"\] #input::placeholder \{ color: (#[0-9a-f]{6})',
                   css).group(1)) >= 4.5, \
        "dark placeholder contrast below 4.5:1"
    # Shared icon gradient (index.html): strokes on white glass >= 3:1.
    for stop in re.findall(r'stop-color="(#[0-9a-f]{6})"', html):
        ratio = _contrast_ratio("#ffffff", stop)
        assert ratio >= 3.0, f"voiceGrad stop {stop} is {ratio:.2f}:1 vs white, below 3:1"


def test_pwa_modal_focus_trap():
    """Keyboard-only, live in Chromium: Tab from the composer reaches
    the Settings button with a visible :focus-visible ring, Enter
    opens Settings, forty Tabs never leave the modal, and Escape
    closes it and returns focus to the Settings button."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("pwa_modal_focus_trap", f"Playwright not installed here: {e}")
        return

    import socket
    import urllib.request

    import uvicorn

    from backend.app.main import app

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except Exception:  # noqa: BLE001 — server not up yet
                if time.time() > deadline:
                    raise AssertionError("test server did not come up")
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 800, "height": 600})
            try:
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_timeout(1500)
                # Dismiss whatever auto-popped (Status panel on the
                # fake key, first-run tour) until the composer is free.
                # Skipping the tour marks it done, so it cannot pop
                # again mid-test.
                for _ in range(12):
                    if page.locator("#healthModal:not(.hidden)").count():
                        page.locator("#healthClose").click()
                        page.wait_for_timeout(300)
                    elif page.locator("#tourModal:not(.hidden)").count():
                        page.locator("#tourSkip").click()
                        page.wait_for_timeout(300)
                    else:
                        break
                page.wait_for_timeout(1200)
                for _ in range(4):
                    if page.locator("#tourModal:not(.hidden)").count():
                        page.locator("#tourSkip").click()
                        page.wait_for_timeout(300)
                assert page.locator("#settingsModal.hidden").count() == 1
                # Tab from the composer until Settings has keyboard focus.
                page.locator("#input").click()
                found = False
                for _ in range(25):
                    page.keyboard.press("Tab")
                    if page.evaluate("() => document.activeElement.id") == "settingsBtn":
                        found = True
                        break
                assert found, "Tab never reached the Settings button"
                outline = page.evaluate(
                    "() => { const cs = getComputedStyle(document.activeElement);"
                    " return cs.outlineStyle + ' ' + cs.outlineWidth; }")
                assert outline.startswith("solid 2px"), \
                    f"no :focus-visible ring on Settings button: {outline}"
                # Enter opens Settings; Tab must stay inside the modal.
                page.keyboard.press("Enter")
                page.wait_for_timeout(300)
                assert page.locator("#settingsModal:not(.hidden)").count() == 1
                for _ in range(40):
                    inside = page.evaluate(
                        "() => document.getElementById('settingsModal')"
                        ".contains(document.activeElement)")
                    if not inside:
                        where = page.evaluate(
                            "() => document.activeElement.id || document.activeElement.tagName")
                        raise AssertionError(f"Tab escaped the Settings modal to {where}")
                    page.keyboard.press("Tab")
                # Escape closes and returns focus to the opener.
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
                assert page.locator("#settingsModal.hidden").count() == 1
                assert page.evaluate("() => document.activeElement.id") == "settingsBtn", \
                    "focus did not return to Settings button after Escape"
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)


# --- Deep quality round 1 (Dec 2026): reliability / speed / errors ----
def test_round1_brain_unknown_provider():
    """A provider id that isn't in PROVIDERS (stale .env, direct
    assignment) fails as a clean BrainError — the old code raised a
    raw KeyError out of _chat_once/_chat_stream_once, which the agent
    loop only caught as a generic "sudden error"."""
    from backend.app.config import settings
    orig = settings.provider
    settings.provider = "nope-provider"
    try:
        try:
            brain.chat([{"role": "user", "content": "hi"}], timeout=5)
        except brain.BrainError as e:
            assert "Unknown provider" in str(e), str(e)
            assert not e.transient
        else:
            raise AssertionError("BrainError not raised for bad provider")
        try:
            brain.chat_stream([{"role": "user", "content": "hi"}], timeout=5)
        except brain.BrainError as e:
            assert "Unknown provider" in str(e), str(e)
        else:
            raise AssertionError("BrainError not raised for bad provider (stream)")
    finally:
        settings.provider = orig


def test_round1_stream_timeout_no_triple_retry():
    """The ~271.9s stall chain: stream timeout (90s) + plain attempt
    (90s) + plain retry (90s) + backoff. After a timed-out stream the
    plain call IS the retry — one plain attempt, no further retry —
    so the worst case drops to ~2 timeouts (~181s at real timeouts)
    while a slow-but-alive reply still gets its full timeout. A
    non-timeout transient failure (500) still gets the full retry
    and recovers (next test). Groq stub that sleeps past a 1s timeout."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    hits = {"n": 0}

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            hits["n"] += 1
            time.sleep(3)
            try:
                body = _json.dumps({"choices": [{"message": {
                    "role": "assistant", "content": "hi"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except BrokenPipeError:
                pass

        def log_message(self, *a):
            pass

    server = _start_stub(Slow)
    orig = (brain.GROQ_API_BASE_URL, settings.provider,
            settings.groq_api_key)
    brain.GROQ_API_BASE_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.provider = "groq"
    settings.groq_api_key = "gsk_test"
    try:
        t0 = time.time()
        try:
            brain.chat_stream([{"role": "user", "content": "hi"}], timeout=1)
        except brain.BrainError as e:
            assert e.transient and e.timed_out, (e.transient, e.timed_out)
        else:
            raise AssertionError("BrainError not raised for timed-out stream")
        # Exactly 2 calls (stream + one plain), not 3 — and ~2s, not ~3s.
        assert hits["n"] == 2, hits
        assert time.time() - t0 < 5, "triple retry still happening?"
    finally:
        (brain.GROQ_API_BASE_URL, settings.provider,
         settings.groq_api_key) = orig
        server.shutdown()


def test_round1_stream_transient_still_retries():
    """Same fallback path, non-timeout failure: stream 500s, plain
    call 500s, retry succeeds — the timeout shortcut above must not
    steal the retry from failures that are cheap to retry."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.config import settings

    hits = {"n": 0}

    class Flaky(BaseHTTPRequestHandler):
        def do_POST(self):
            hits["n"] += 1
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            if hits["n"] <= 2:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"boom")
                return
            body = _json.dumps({"choices": [{"message": {
                "role": "assistant", "content": "recovered"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(Flaky)
    orig = (brain.GROQ_API_BASE_URL, settings.provider,
            settings.groq_api_key)
    brain.GROQ_API_BASE_URL = f"http://127.0.0.1:{server.server_address[1]}"
    settings.provider = "groq"
    settings.groq_api_key = "gsk_test"
    try:
        out = brain.chat_stream([{"role": "user", "content": "hi"}],
                                timeout=10)
        assert out == "recovered", out
        assert hits["n"] == 3, hits  # stream + plain + retry
    finally:
        (brain.GROQ_API_BASE_URL, settings.provider,
         settings.groq_api_key) = orig
        server.shutdown()


def test_round1_agent_history_trim():
    """The brain only ever sees the last 10 exchanges + the system
    prompt + the original instruction (22 messages), however long the
    task runs — the old code re-sent the whole history every step
    (~150k chars by step 50). Helper unit check + a 12-step stub task
    proving the live loop trims too."""
    msgs = [{"role": "system", "content": "sys"},
            {"role": "user", "content": "do the thing"}]
    for i in range(15):
        msgs.append({"role": "assistant", "content": f"step {i}"})
        msgs.append({"role": "user", "content": f"obs {i}"})
    trimmed = agent._trim_messages(msgs)
    assert len(trimmed) == 22, len(trimmed)
    assert trimmed[0]["content"] == "sys"
    assert trimmed[1]["content"] == "do the thing"  # task never trimmed
    assert trimmed[-1]["content"] == "obs 14"
    assert all("obs 0" not in str(m) for m in trimmed)

    seen = {"max": 0, "first_user": set()}

    def stub_chat(messages, temperature=0.2, timeout=180):
        seen["max"] = max(seen["max"], len(messages))
        seen["first_user"].add(messages[1]["content"])
        n = len([m for m in messages if m["role"] == "assistant"])
        if n >= 11:
            return ('{"thought": "done", "action": "finish", '
                    '"answer": "trimmed ok"}')
        return ('{"thought": "t", "action": "files_write", "args": '
                '{"path": "trim/x.txt", "content": "x"}}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = agent.task_store.create("trim probe")
        agent.run_task(task_id, "trim probe task")
        task = agent.task_store.get(task_id)
        assert task["status"] == "done", task
        assert seen["max"] <= 22, seen
        assert seen["first_user"] == {"trim probe task"}, seen
    finally:
        brain.chat_stream = original


def test_round1_init_db_race():
    """Two threads initialising an OLD-schema DB at once used to race
    the migrations: the second ALTER TABLE died with 'duplicate column
    name'. With the init lock, 16 threads on a pre-migration DB all
    succeed and the columns land."""
    import sqlite3

    race_dir = TMP / "race-db"
    race_dir.mkdir(parents=True, exist_ok=True)
    db_path = race_dir / "satyam.db"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE memories (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, task TEXT NOT NULL, result TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE bookmarks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, url TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT 'New chat', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.commit()
    conn.close()
    orig_path, orig_init = memory.DB_PATH, set(memory._INITIALISED)
    memory.DB_PATH = db_path
    memory._INITIALISED.discard(str(db_path))
    errs = []

    def run():
        try:
            memory.init_db()
        except Exception as e:  # noqa: BLE001
            errs.append(repr(e))

    try:
        threads = [threading.Thread(target=run) for _ in range(16)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert not errs, errs[:3]
        cols = [r[1] for r in sqlite3.connect(db_path).execute(
            "PRAGMA table_info(conversations)")]
        assert "pinned" in cols, cols
    finally:
        memory.DB_PATH = orig_path
        memory._INITIALISED.clear()
        memory._INITIALISED.update(orig_init)


def test_round1_memory_missing_data_dir():
    """The data dir vanishing mid-run (deleted folder) used to fail
    every memory call until a restart; _conn() re-creates it now."""
    gone_dir = TMP / "gone" / "deep"
    db_path = gone_dir / "satyam.db"
    orig_path, orig_init = memory.DB_PATH, set(memory._INITIALISED)
    memory.DB_PATH = db_path
    memory._INITIALISED.discard(str(db_path))
    try:
        assert not gone_dir.exists()
        memory.remember("heal-probe", "healed")
        assert memory.recall("heal-probe") == "healed"
        assert db_path.exists()
    finally:
        memory.DB_PATH = orig_path
        memory._INITIALISED.clear()
        memory._INITIALISED.update(orig_init)


def test_round1_kaggle_timeout():
    """The kaggle package has no HTTP timeout: a stalled call hung the
    agent thread forever. _timed() caps every call — a 5s sleep with
    a 1s cap fails cleanly in ~1s, a fast call still returns."""
    from backend.app.tools import kaggle_tool
    orig = kaggle_tool._KAGGLE_CALL_TIMEOUT
    kaggle_tool._KAGGLE_CALL_TIMEOUT = 1
    try:
        t0 = time.time()
        try:
            kaggle_tool._timed(lambda: time.sleep(5), "test sleep")
        except RuntimeError as e:
            assert "took too long" in str(e), str(e)
        else:
            raise AssertionError("slow Kaggle call did not time out")
        assert time.time() - t0 < 3, "timeout did not bound the call"
        assert kaggle_tool._timed(lambda: 42, "test fast") == 42
    finally:
        kaggle_tool._KAGGLE_CALL_TIMEOUT = orig


def test_round1_meta_error_shape():
    """A Meta error body that isn't {"error": {...}} (a list, a bare
    string) used to raise AttributeError out of send_text, masking
    the real HTTP error; a success body without the id now returns ""
    instead of raising TypeError. The id in the URL path is validated
    too — a '/' in it would rewrite the URL."""
    import json as _json
    from http.server import BaseHTTPRequestHandler

    from backend.app.messaging import instagram, whatsapp

    class ListError(BaseHTTPRequestHandler):
        def do_POST(self):
            body = _json.dumps(["not", "a", "dict"]).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = _start_stub(ListError)
    orig = (whatsapp.GRAPH_BASE, instagram.GRAPH_BASE)
    whatsapp.GRAPH_BASE = f"http://127.0.0.1:{server.server_address[1]}"
    # Instagram binds GRAPH_BASE at import — patch its copy too.
    instagram.GRAPH_BASE = whatsapp.GRAPH_BASE
    try:
        try:
            whatsapp.send_text("123", "hi", "tok", "456")
        except whatsapp.MessagingError as e:
            assert "400" in str(e), str(e)
        else:
            raise AssertionError("MessagingError not raised for 400")
        try:
            instagram.send_text("123", "hi", "tok", "456")
        except instagram.MessagingError as e:
            assert "400" in str(e), str(e)
        else:
            raise AssertionError("MessagingError not raised for 400 (IG)")
    finally:
        whatsapp.GRAPH_BASE, instagram.GRAPH_BASE = orig
        server.shutdown()
    for bad in ("../../messages", "12/34", ""):
        try:
            whatsapp.send_text("123", "hi", "tok", bad)
        except whatsapp.MessagingError:
            pass
        else:
            raise AssertionError(f"bad target id accepted: {bad!r}")


def test_round1_webhook_dispatch_bound():
    """A Meta burst used to spawn one auto-reply thread per message
    with no bound. With the worker semaphore saturated, a delivery is
    dropped (Meta redelivers — the message was never marked seen);
    normally it is handled exactly once."""
    from backend.app.messaging import autoreply, webhooks

    calls = []
    orig_handle = autoreply.handle_incoming
    autoreply.handle_incoming = lambda *a, **k: calls.append(a) or {
        "action": "replied"}
    try:
        msg = {"message_id": "m1", "contact_id": "c1",
               "text": "hi", "timestamp": time.time()}
        webhooks._dispatch_and_handle("whatsapp", msg)
        assert len(calls) == 1, calls
        # Saturate all 8 workers, then a delivery must be dropped.
        for _ in range(webhooks._MAX_CONCURRENT_REPLIES):
            assert webhooks._REPLY_SEMAPHORE.acquire(blocking=False)
        try:
            webhooks._dispatch_and_handle(
                "whatsapp", dict(msg, message_id="m2"))
            assert len(calls) == 1, calls  # dropped, not handled
        finally:
            for _ in range(webhooks._MAX_CONCURRENT_REPLIES):
                webhooks._REPLY_SEMAPHORE.release()
    finally:
        autoreply.handle_incoming = orig_handle


def test_round1_gmail_service_timeout():
    """get_service() builds the Gmail client through an httplib2
    client with a 30s timeout — the old default client had NO timeout,
    so a stalled network hung the agent thread forever."""
    from backend.app.gmail import client as gmail_client

    seen = {}
    orig_creds = gmail_client.get_credentials
    gmail_client.get_credentials = lambda: object()
    import googleapiclient.discovery as discovery
    orig_build = discovery.build

    def fake_build(*a, **k):
        seen.update(k)
        return object()

    discovery.build = fake_build
    try:
        gmail_client.get_service()
        http = seen.get("http")
        assert http is not None, "no http client passed to build()"
        assert getattr(http, "timeout", None) == 30, http.timeout
        assert seen.get("credentials") is not None
    finally:
        gmail_client.get_credentials = orig_creds
        discovery.build = orig_build


def test_round1_atomic_writes_and_corrupt_token():
    """Token/file writes are atomic (temp + rename): content lands
    whole, no temp leftovers, and a corrupt token.json reads back as
    'not configured' instead of crashing get_credentials()."""
    from backend.app.gmail import client as gmail_client

    tmp_path = TMP / "atomic-tok.json"
    gmail_client._atomic_write_text(tmp_path, '{"a": 1}')
    assert tmp_path.read_text() == '{"a": 1}'
    assert not list(TMP.glob("atomic-tok.json.*")), "temp file left behind"
    # Overwriting a workspace file keeps the new content, no leftovers.
    files_tool.files_write("atomic/x.txt", "first")
    files_tool.files_write("atomic/x.txt", "second")
    assert files_tool.files_read("atomic/x.txt") == "second"
    assert not list((TMP / "workspace" / "atomic").glob("x.txt.*"))
    # Corrupt token file -> None (re-auth path), never a raise.
    orig_token = gmail_client.TOKEN_PATH
    bad = TMP / "bad-token.json"
    bad.write_text("{not json")
    gmail_client.TOKEN_PATH = bad
    try:
        assert gmail_client.get_credentials() is None
    finally:
        gmail_client.TOKEN_PATH = orig_token


def test_round1_browser_snapshot_links_failure():
    """_snapshot() must not fail an open/click when the link list can't
    be read (page navigated away mid-read): text comes back, links
    just drop out."""
    from backend.app.tools import browser_tool

    class FakePage:
        def evaluate(self, js):
            return "page text here"

        def eval_on_selector_all(self, *a):
            raise RuntimeError("page went away")

    session = browser_tool.BrowserSession()
    out = session._snapshot(FakePage())
    assert "page text here" in out, out


def test_round1_config_env_heal():
    """_heal_env_encoding() must never kill startup: a .env that is a
    directory (or otherwise unreadable) used to raise OSError out of
    the import."""
    from backend.app import config as config_mod
    orig = config_mod.ENV_PATH
    config_mod.ENV_PATH = TMP  # a directory, not a file
    try:
        config_mod._heal_env_encoding()  # must not raise
    finally:
        config_mod.ENV_PATH = orig


# --- Deep quality round 2 (Dec 2026): backend reliability -----------
# Regressions for the round-2 audit (each bug reproduced live first):
#   * backup export built the whole history as one dict (+ a second
#     serialised copy) — a long history ate 2x its size in RAM — and
#     restore refused >1000 chats as "damaged" even though export can
#     produce more; a replace restore of a chat without an id detached
#     its messages (conversation_id NULL)
#   * a webhook payload past 20 messages silently lost the rest (acked
#     200, so Meta never redelivered them); a burst also spawned one
#     thread per message before hitting the worker semaphore
#   * approve-after-Stop-cancel reported success (decide() returned
#     True for an already-cancelled approval) and a decide landing
#     between the approval timeout and the pop was lost
#   * a task created but never finished left no DB trace — a server
#     restart mid-task made it vanish entirely, not even from history
#   * health said Gmail was "connected" for a corrupt token.json, and
#     said git was "not configured" for repo-local identity
#   * one saved chat message was stored unbounded (a 200k-char model
#     reply landed verbatim in the DB and every backup)


def test_round2_backup_streaming_large_history():
    """Export streams a large synthetic history (40 chats x 200
    messages x 1 KB) with flat memory — chunk-by-chunk consumption
    peaks far below the payload — and the streamed document is exactly
    what export_data() returns (ignoring exported_at)."""
    import json as _json
    import sqlite3
    import tracemalloc

    for c in range(40):
        cid = memory.create_conversation(f"r2-stream-{c}")
        conn = sqlite3.connect(memory.DB_PATH)
        conn.executemany(
            "INSERT INTO messages(role, text, created_at, conversation_id)"
            " VALUES('user', ?, '2026-01-01T00:00:00+00:00', ?)",
            [("y" * 1000, cid)] * 200)
        conn.commit()
        conn.close()
    tracemalloc.start()
    total = 0
    for chunk in memory.iter_export_json():
        total += len(chunk)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert total > 8 * 1024 * 1024, f"history too small: {total}"
    assert peak < 512 * 1024, f"streaming peak too high: {peak} bytes"
    streamed = _json.loads("".join(memory.iter_export_json()))
    whole = memory.export_data()
    streamed.pop("exported_at")
    whole.pop("exported_at")
    assert streamed == whole, "streamed export differs from export_data()"
    mine = [c for c in streamed["conversations"]
            if c["title"].startswith("r2-stream-")]
    assert len(mine) == 40, len(mine)
    assert all(len(c["messages"]) == 200 for c in mine), mine[0]


def test_round2_backup_roundtrip_over_1000_chats():
    """A backup with >1000 chats restores fine now (the old 1000 cap
    rejected a file export itself can produce, as 'damaged'), and an
    absurd file is still refused — with a clear 'too large', not
    'damaged'. Runs on an isolated temp DB so it can't disturb the
    shared test DB."""
    import sqlite3

    tmp_dir = TMP / "r2-backup-db"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_dir / "satyam.db"
    if db_path.exists():
        db_path.unlink()
    orig_path, orig_init = memory.DB_PATH, set(memory._INITIALISED)
    memory.DB_PATH = db_path
    memory._INITIALISED.discard(str(db_path))
    try:
        client = _client()
        backup = {"app": "linda", "version": 1, "conversations": [
            {"title": f"r2-chat-{i}", "messages": []}
            for i in range(1005)], "memories": [], "tasks": []}
        resp = client.post("/backup/restore", json={"backup": backup})
        assert resp.status_code == 200, resp.text
        assert resp.json()["restored"]["conversations"] == 1005, resp.text
        assert sqlite3.connect(db_path).execute(
            "SELECT COUNT(*) FROM conversations").fetchone()[0] == 1005
        huge = {"app": "linda", "version": 1, "conversations": [
            {"title": f"c{i}", "messages": []} for i in range(10001)],
            "memories": [], "tasks": []}
        resp = client.post("/backup/restore", json={"backup": huge})
        assert resp.status_code == 400, resp.text
        assert "too large" in resp.json()["detail"], resp.text
        assert "damaged" not in resp.json()["detail"], resp.text
    finally:
        memory.DB_PATH = orig_path
        memory._INITIALISED.clear()
        memory._INITIALISED.update(orig_init)


def test_round2_restore_replace_missing_id():
    """A replace restore of a chat without an id must keep its messages
    attached to the restored chat — the old code inserted the chat
    (SQLite assigned an id) but stored the messages with
    conversation_id NULL, detaching them. Isolated temp DB."""
    import sqlite3

    tmp_dir = TMP / "r2-replace-db"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_dir / "satyam.db"
    if db_path.exists():
        db_path.unlink()
    orig_path, orig_init = memory.DB_PATH, set(memory._INITIALISED)
    memory.DB_PATH = db_path
    memory._INITIALISED.discard(str(db_path))
    try:
        client = _client()
        backup = {"app": "linda", "version": 1, "conversations": [
            {"title": "r2-noid-chat", "messages": [
                {"role": "user", "text": "r2 hello",
                 "created_at": "2026-01-01T00:00:00+00:00"}]}],
            "memories": [], "tasks": []}
        resp = client.post("/backup/restore", json={
            "backup": backup, "mode": "replace", "confirm_replace": True})
        assert resp.status_code == 200, resp.text
        assert resp.json()["restored"]["messages"] == 1, resp.text
        orphans = sqlite3.connect(db_path).execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id IS NULL"
        ).fetchone()[0]
        assert orphans == 0, f"{orphans} orphaned message(s)"
        found = client.get("/conversations/search",
                           params={"q": "r2 hello"}).json()["conversations"]
        assert found and found[0]["title"] == "r2-noid-chat", found
    finally:
        memory.DB_PATH = orig_path
        memory._INITIALISED.clear()
        memory._INITIALISED.update(orig_init)


def test_round2_webhook_all_messages_and_saturation():
    """A 25-message webhook payload dispatches all 25 (the old [:20]
    slice silently dropped the rest, acked 200). And when the reply
    workers are saturated, _dispatch refuses before spawning a thread
    — the message is never marked seen, so Meta redelivers it."""
    from backend.app.messaging import store as msg_store
    from backend.app.messaging import webhooks

    seen = []
    orig_dispatch = webhooks._dispatch
    webhooks._dispatch = lambda p, m: seen.append(m["message_id"]) or True
    try:
        import hashlib
        import hmac
        import json as _json

        from backend.app.config import settings

        client = _client()
        msgs = [{"from": "91111", "id": f"wamid.r2-{i}",
                 "timestamp": str(int(time.time())), "type": "text",
                 "text": {"body": f"msg {i}"}} for i in range(25)]
        payload = {"object": "whatsapp_business_account", "entry": [
            {"id": "1", "changes": [{"field": "messages", "value": {
                "messaging_product": "whatsapp", "messages": msgs}}]}]}
        raw = _json.dumps(payload).encode()
        # An earlier test may have left a WhatsApp app secret configured
        # (secure-box test saves one) — sign when one is set, so this
        # test works regardless of ambient settings state.
        headers = {"Content-Type": "application/json"}
        secret = settings.whatsapp_app_secret
        if secret:
            headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(
                secret.encode(), raw, hashlib.sha256).hexdigest()
        resp = client.post("/webhook/whatsapp", content=raw, headers=headers)
        assert resp.status_code == 200, resp.text
        assert len(seen) == 25, f"only {len(seen)} of 25 dispatched"
    finally:
        webhooks._dispatch = orig_dispatch
    # Saturation: claim every worker slot, then a dispatch must refuse
    # (False) without spawning anything — and the message must still be
    # unseen, i.e. mark_message_seen returns True (first sight).
    for _ in range(webhooks._MAX_CONCURRENT_REPLIES):
        assert webhooks._REPLY_SEMAPHORE.acquire(blocking=False)
    try:
        msg = {"message_id": "wamid.r2-sat", "contact_id": "c1",
               "text": "hi", "timestamp": time.time()}
        assert webhooks._dispatch("whatsapp", msg) is False
        assert msg_store.mark_message_seen("whatsapp", "wamid.r2-sat"), \
            "saturated drop marked the message seen — Meta won't redeliver"
    finally:
        for _ in range(webhooks._MAX_CONCURRENT_REPLIES):
            webhooks._REPLY_SEMAPHORE.release()


def test_round2_approval_decide_after_cancel():
    """decide() returns False for an already-cancelled approval (Stop)
    and for one that already timed out — the old code returned True
    for both, so the API could claim 'approved' for an action the
    agent had already skipped. A fresh decision still returns True
    (covered by the ask approve/reject tests)."""
    mgr = ApprovalManager(mode="ask")
    result = {}

    def waiter():
        result["request"] = mgr.request("r2-task", "github_push", "push x",
                                        timeout=10)

    th = threading.Thread(target=waiter, daemon=True)
    th.start()
    try:
        deadline = time.time() + 5
        pending = None
        while time.time() < deadline:
            pending = mgr.pending_for_task("r2-task")
            if pending:
                break
            time.sleep(0.05)
        assert pending is not None, "approval never became pending"
        assert mgr.cancel_for_task("r2-task") == 1
        assert mgr.decide(pending["id"], True) is False, \
            "decide() after Stop-cancel must be False"
        th.join(timeout=12)
        assert result.get("request") is False, result
        # After the waiter returned (timeout path), decide is False too.
        assert mgr.decide(pending["id"], True) is False
    finally:
        mgr.cancel_for_task("r2-task")
        th.join(timeout=12)

    # The endpoint reports the same honestly: no false "approved".
    from backend.app.approvals import approvals

    orig_mode = approvals.mode
    approvals.mode = "ask"
    result2 = {}
    th2 = threading.Thread(
        target=lambda: result2.__setitem__(
            "request", approvals.request("r2-ep-task", "github_push",
                                         "push y", timeout=30)),
        daemon=True)
    th2.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not approvals.pending_for_task(
                "r2-ep-task"):
            time.sleep(0.05)
        assert approvals.pending_for_task("r2-ep-task") is not None
        approvals.cancel_for_task("r2-ep-task")
        client = _client()
        resp = client.post("/tasks/r2-ep-task/approve",
                           json={"approve": True})
        assert resp.status_code in (404, 409), resp.text
        assert resp.status_code != 200 or not resp.json().get("approved"), \
            "endpoint claimed an approval that was already cancelled"
    finally:
        approvals.cancel_for_task("r2-ep-task")
        th2.join(timeout=12)
        approvals.mode = orig_mode


def test_round2_task_restart_interrupted():
    """A created task is in the DB log as 'running' immediately (so a
    restart mid-task leaves a trace); a finished task stays 'done';
    mark_interrupted_tasks() (what startup runs) flips only the
    orphaned 'running' rows to 'interrupted' — and startup itself
    wires that in."""
    from backend.app import main as main_mod

    tid = agent.task_store.create("r2 restart probe")
    rows = {r["id"]: r for r in memory.recent_tasks(100)}
    assert tid in rows and rows[tid]["status"] == "running", rows.get(tid)

    # A task that finishes normally is 'done', never 'interrupted'.
    def stub(messages, temperature=0.2, timeout=180):
        return ('{"thought": "done", "action": "finish", '
                '"answer": "r2 done"}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub)
    try:
        tid2 = agent.task_store.create("r2 finish probe")
        agent.run_task(tid2, "r2 finish probe")
    finally:
        brain.chat_stream = original
    rows = {r["id"]: r for r in memory.recent_tasks(100)}
    assert rows[tid2]["status"] == "done", rows.get(tid2)

    assert memory.mark_interrupted_tasks() >= 1
    rows = {r["id"]: r for r in memory.recent_tasks(100)}
    assert rows[tid]["status"] == "interrupted", rows.get(tid)
    assert "did not finish" in (rows[tid]["result"] or ""), rows.get(tid)
    assert rows[tid2]["status"] == "done", rows.get(tid2)

    # Startup wires the same marking in (a fresh orphan is flipped by
    # calling the startup hook itself).
    tid3 = agent.task_store.create("r2 startup probe")
    main_mod._startup()
    rows = {r["id"]: r for r in memory.recent_tasks(100)}
    assert rows[tid3]["status"] == "interrupted", rows.get(tid3)


def test_round2_health_gmail_corrupt_token():
    """A corrupt token.json is a health FAIL (re-run auth), not 'Gmail
    connected' — the old check only asked whether the file exists,
    while every Gmail call failed. A token with a refresh token is
    still 'ok' (it refreshes on use)."""
    from backend.app import health
    from backend.app.gmail import client as gmail_client

    token_path = gmail_client.TOKEN_PATH
    assert not token_path.exists(), "test expects no token.json yet"
    try:
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text("this is not json {{{", encoding="utf-8")
        assert gmail_client.token_is_usable() is False
        check = health.check_gmail()
        assert check["status"] == "fail", check
        assert "auth" in check["hint"], check
        # Expired access token, no refresh token: not usable either.
        token_path.write_text(
            '{"client_id": "x", "client_secret": "y", "token": "t", '
            '"expiry": "2000-01-01T00:00:00Z"}', encoding="utf-8")
        assert gmail_client.token_is_usable() is False
        assert health.check_gmail()["status"] == "fail"
        # Refresh token present: usable (refresh on use) -> ok.
        token_path.write_text(
            '{"client_id": "x", "client_secret": "y", '
            '"refresh_token": "r"}', encoding="utf-8")
        assert gmail_client.token_is_usable() is True
        assert health.check_gmail()["status"] == "ok", health.check_gmail()
    finally:
        try:
            token_path.unlink()
        except FileNotFoundError:
            pass


def test_round2_health_git_local_config():
    """Git identity set per-repo (local config) counts as configured —
    the old check read --global only and failed a user whose commits
    work fine. With no identity anywhere it still fails."""
    import subprocess

    from backend.app import health

    repo = TMP / "r2-gitrepo"
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name",
                    "Local Only"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email",
                    "local@x.y"], check=True)
    empty = TMP / "r2-empty-gitconfig"
    empty.write_text("", encoding="utf-8")
    saved = {k: os.environ.get(k) for k in (
        "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
        "XDG_CONFIG_HOME")}
    os.environ["GIT_CONFIG_GLOBAL"] = str(empty)
    os.environ["GIT_CONFIG_SYSTEM"] = str(empty)
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    os.environ["XDG_CONFIG_HOME"] = str(TMP / "r2-xdg")
    try:
        assert health.check_git(repo_dir=repo)["status"] == "ok", \
            health.check_git(repo_dir=repo)
        assert health.check_git(repo_dir=TMP)["status"] == "fail", \
            health.check_git(repo_dir=TMP)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_round2_log_message_cap():
    """One saved chat message is capped (50k chars, cut marked) — a
    200k-char model reply used to land verbatim in the DB and every
    backup."""
    cid = memory.create_conversation("r2 cap probe")
    memory.log_message("agent", "y" * 200000, conversation_id=cid)
    msgs = memory.recent_messages(cid)
    assert msgs, "message not saved"
    assert len(msgs[-1]["text"]) <= 50000 + 100, len(msgs[-1]["text"])
    assert "too long to save" in msgs[-1]["text"], msgs[-1]["text"][-80:]


def test_round2_msg_seen_prune_index():
    """The 30-day dedupe prune deletes by received_at on every inbound
    message — it needs an index, or it is a full table scan per
    message."""
    import sqlite3

    from backend.app.messaging import store as msg_store

    msg_store.init_db()
    assert msg_store.mark_message_seen("whatsapp", "r2-idx-1")
    rows = sqlite3.connect(memory.DB_PATH).execute(
        "SELECT name FROM sqlite_master WHERE type='index' "
        "AND tbl_name='msg_seen' AND name='idx_msg_seen_received'"
    ).fetchall()
    assert rows, "idx_msg_seen_received missing"


# --- First-run + robustness audit (Dec 2026) -------------------------------
# Regressions for the audit that reproduced each bug live first:
#   * the header pill said "Ready" with no brain key set, and the
#     Status panel green-checked a brain whose key was missing
#   * a dead site came back as "the browser didn't start", and the
#     panel kept showing a stale/blank frame for the error page
#   * the service worker's network-first shell never refreshed after a
#     server update (heuristic HTTP cache served the old app.js)
#   * a long first reply showed only a frozen spinner, no feedback


def test_health_key_set_and_header_pill():
    """/health reports key_set, and the header pill is honest about it:
    "Ready" only when a key is set, amber "No key" when the server is
    up but chat can't work yet (first run). The static brand subtitle
    no longer hard-codes "Online" before any check runs."""
    from backend.app.config import settings

    client = _client()
    resp = client.get("/health")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "key_set" in data, "GET /health is missing key_set"
    # The smoke env sets a fake Gemini key, so this is True here.
    assert data["key_set"] is True, data
    orig_key = settings.gemini_api_key
    try:
        settings.gemini_api_key = ""
        resp = client.get("/health")
        assert resp.json()["key_set"] is False, resp.text
    finally:
        settings.gemini_api_key = orig_key
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    for want in ("brainKeySet", "● No key", "pill-warn",
                 "brainLabel + \" • No key\""):
        assert want in js, f"app.js missing {want}"
    css = (ROOT / "backend" / "static" / "style.css").read_text()
    assert ".pill-warn" in css, "style.css missing .pill-warn"
    html = (ROOT / "backend" / "static" / "index.html").read_text()
    assert "Gemini • Online" not in html, \
        "index.html still hard-codes 'Gemini • Online' before any check"


def test_health_model_row_fails_without_key():
    """The Status panel's Model row must fail (red cross) when the key
    is missing — it used to show a green check next to "key: not set",
    contradicting the failed key check directly below it."""
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    assert 'var modelCls = keySet ? "ok" : "fail"' in js, \
        "renderHealth still hard-codes the Model row as ok"
    assert "HEALTH_ICONS[modelCls]" in js, \
        "renderHealth Model row doesn't use the key-dependent icon"


def test_browser_open_failure_message():
    """A dead site is a dead SITE, not a dead browser: POST
    /browser/open with an unresolvable host (or a refused connection)
    is a 400 saying the site didn't load, the panel reports no page
    open (it used to show a chrome-error:// URL with a blank/stale
    frame), and browser_read says the same in plain words. A bad
    scheme still returns its own validation message."""
    from backend.app.tools import browser_tool

    client = _client()
    try:
        resp = client.post(
            "/browser/open",
            json={"url": "https://nonexistent-domain-xyz123.invalid/"})
        assert resp.status_code == 400, resp.text
        detail = resp.json()["detail"]
        if "didn't start" in detail:
            skip("browser_open_failure_message",
                 "Chromium not launchable here — browser never started")
            return
        assert "didn't load" in detail, detail
        assert "nonexistent-domain-xyz123.invalid" in detail, detail
        resp = client.post("/browser/open",
                           json={"url": "http://127.0.0.1:9/"})
        assert resp.status_code == 400, resp.text
        assert "didn't load" in resp.json()["detail"], resp.text
        # The panel hides: no page is open after a failed open.
        state = client.get("/browser/state").json()
        assert state["open"] is False, state
        assert not state["url"].startswith("chrome-error://"), state
        # The agent's read of the dead page is plain English too.
        assert "didn't load" in browser_tool.browser_read()
        # Bad scheme: its own validation message, not the generic one.
        resp = client.post("/browser/open",
                           json={"url": "gopher://example.com"})
        assert resp.status_code == 400, resp.text
        assert "Only http(s)" in resp.json()["detail"], resp.text
    finally:
        try:
            browser_tool.browser_close()
        except Exception:  # noqa: BLE001 — close is best-effort here
            pass


def test_sw_shell_refresh():
    """The shell actually refreshes after a server update. The service
    worker fetches shell code with cache:"no-cache" (a plain fetch was
    served the old app.js from the browser's heuristic HTTP cache for
    hours — two reloads after changing app.js on disk still served the
    old bytes), and the server sends Cache-Control: no-cache on the
    shell. Verified live: change app.js, reload, the page must see the
    new bytes. The file is restored in finally (checksum-checked)."""
    import hashlib
    import socket
    import urllib.request

    static = ROOT / "backend" / "static"
    sw = (static / "sw.js").read_text()
    assert '{ cache: "no-cache" }' in sw, \
        "sw.js shell fetch is not no-cache"
    assert "cache.addAll(" not in sw, \
        "sw.js install still uses cache.addAll (HTTP-cache stale risk)"
    client = _client()
    for path in ("/app.js", "/index.html", "/style.css", "/sw.js"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert resp.headers.get("cache-control") == "no-cache", \
            f"{path} lacks Cache-Control: no-cache: {resp.headers}"

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("sw_shell_refresh", f"Playwright not installed here: {e}")
        return

    app_js = static / "app.js"
    orig_bytes = app_js.read_bytes()
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()
    marker = "\n// __SW_UPDATE_MARKER_SMOKE__\n"
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "run.py"], cwd=ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except Exception:  # noqa: BLE001 — server not up yet
                if time.time() > deadline:
                    raise AssertionError("test server did not come up")
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 800, "height": 600})
            try:
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_timeout(2000)
                assert page.evaluate(
                    "() => !!navigator.serviceWorker.controller"), \
                    "service worker is not controlling the page"
                # Simulate a server update: change app.js on disk.
                app_js.write_text(orig_bytes.decode("utf-8") + marker)
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(1500)
                seen = page.evaluate(
                    "() => fetch('/app.js').then(r => r.text())"
                    ".then(t => t.includes('__SW_UPDATE_MARKER_SMOKE__'))")
                assert seen, "reload still served the old app.js"
            finally:
                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:  # noqa: BLE001 — already going away
            proc.kill()
        app_js.write_bytes(orig_bytes)
        assert hashlib.sha256(app_js.read_bytes()).hexdigest() == orig_sha, \
            "app.js was not restored after the SW refresh test"


def test_pwa_still_working_indicator():
    """A long first reply shows feedback, not a frozen spinner: with a
    brain that takes 24s to answer (and then fails), the step line
    must read "Still working — the reply is taking a while…" after
    20s of no steps and no streamed text, and the task must then end
    with a clean error bubble (no stack trace). Live, in-process
    server with a stubbed brain."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        skip("pwa_still_working_indicator",
             f"Playwright not installed here: {e}")
        return

    import socket
    import urllib.request

    from backend.app import brain
    from backend.app.main import app

    orig_stream = brain.chat_stream

    def slow_brain(messages, on_text=None, temperature=0.2, timeout=180,
                   should_cancel=None):
        time.sleep(24)
        raise brain.BrainError("Test stall — the fake slow brain gave up.")

    brain.chat_stream = slow_brain
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    import uvicorn
    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except Exception:  # noqa: BLE001 — server not up yet
                if time.time() > deadline:
                    raise AssertionError("test server did not come up")
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 800, "height": 600})
            try:
                page.goto(base + "/", wait_until="networkidle")
                page.wait_for_timeout(1500)
                # The fake key fails the health check, so the Status
                # panel auto-pops — it may arrive a little after load,
                # so keep dismissing it until the composer is usable.
                for _ in range(10):
                    if page.locator("#healthModal:not(.hidden)").count():
                        page.locator("#healthClose").click()
                        page.wait_for_timeout(300)
                    if page.locator("#input").is_enabled():
                        break
                    page.wait_for_timeout(500)
                page.locator("#input").fill("hello slow brain")
                page.locator("#sendBtn").click()
                seen = False
                for _ in range(28):
                    page.wait_for_timeout(1000)
                    lines = page.locator(".step-line").all_inner_texts()
                    if any("Still working" in t for t in lines):
                        seen = True
                        break
                assert seen, "no 'Still working' line after 20s of silence"
                # The task must then finish with a clean error bubble.
                done = False
                for _ in range(30):
                    page.wait_for_timeout(1000)
                    if "Test stall" in page.locator("body").inner_text():
                        done = True
                        break
                assert done, "slow task never finished with an error"
                assert "Traceback" not in page.locator("body").inner_text()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        brain.chat_stream = orig_stream


# --- Deep quality round 3 (Dec 2026): security audit --------------------
def test_round3_chunked_body_cap():
    """A chunked (no Content-Length) body must still hit the middleware
    body caps — 413 over the cap — and a small chunked body must still
    reach the endpoint intact (the bytes are replayed downstream)."""
    client = _client()

    def chunks(pieces):
        for p in pieces:
            yield p

    big = b"x" * (70 * 1024)  # over the 64 KiB /settings cap
    resp = client.post("/settings", content=chunks(
        [b'{"provider": "', big, b'"}']),
        headers={"Content-Type": "application/json"})
    assert resp.status_code == 413, (resp.status_code, resp.text[:200])
    # Same shape, small body: reaches the endpoint (200) — the replay works.
    resp = client.post("/settings", content=chunks(
        [b'{"prov', b'ider": "ge', b'mini"}']),
        headers={"Content-Type": "application/json"})
    assert resp.status_code == 200, (resp.status_code, resp.text[:200])
    assert resp.json()["settings"]["provider"] == "gemini", resp.text[:200]
    # /tasks/* was missing from the caps entirely — a chunked flood to an
    # approve endpoint must 413 too, without needing a real task.
    resp = client.post("/tasks/nope/approve", content=chunks([b"x" * 70000]),
                       headers={"Content-Type": "application/json"})
    assert resp.status_code == 413, (resp.status_code, resp.text[:200])


def test_round3_otp_and_secret_redaction():
    """Round-3 secret leakage: a find_otp step result must not keep the
    code; browser_type args and browser_fill_form values must be masked
    in stored steps; a git URL's password must be masked in stored args."""
    from backend.app.agent import _redact_args, _redact_step, task_store

    # find_otp's own result carries the code — masked in the stored step.
    step = _redact_step({"n": 1, "thought": "t", "action": "find_otp",
                         "args": {},
                         "result": "OTP found: 482916 (email: 'x' — y)"})
    assert "482916" not in step["result"], step
    assert "••••••" in step["result"], step
    # browser_type: the typed text (often a password) is masked in args,
    # and the caller's dict is not mutated.
    args = {"selector": "input[name=password]", "text": "hunter2-secret"}
    masked = _redact_args("browser_type", args)
    assert masked["text"] == "••••••", masked
    assert args["text"] == "hunter2-secret", "caller args were mutated"
    # browser_fill_form: every field value is masked (labels kept).
    masked = _redact_args("browser_fill_form", {"url": "https://x",
        "fields": [{"label": "Password", "value": "p4ssw0rd"},
                   {"label": "Name", "value": "Satyam"}]})
    assert masked["fields"][0] == {"label": "Password", "value": "••••••"}
    assert masked["fields"][1]["value"] == "••••••", masked["fields"]
    # git URL password masked in stored args (any string arg).
    masked = _redact_args("github_clone", {
        "url": "https://user:ghp_TOKEN123@github.com/u/r.git",
        "path": "r"})
    assert "ghp_TOKEN123" not in masked["url"], masked
    assert "github.com/u/r.git" in masked["url"], masked

    # End to end: a stub-brain task that calls find_otp stores the step
    # with the code masked.
    orig_fn = agent.TOOLS["find_otp"]["fn"]
    agent.TOOLS["find_otp"]["fn"] = lambda sender="", minutes=10: (
        "OTP found: 482916 (email: 'Your code' — noreply@x.com)")
    script = ['{"thought": "otp dhoondhta hoon", "action": "find_otp", '
              '"args": {"sender": "Internshala"}}',
              '{"thought": "mil gaya", "action": "finish", '
              '"answer": "OTP mil gaya, bhar diya."}']
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        return script[min(calls["n"] - 1, len(script) - 1)]

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = task_store.create("round3 otp check")
        agent.run_task(task_id, "round3 otp check")
        task = task_store.get(task_id)
        assert task["status"] == "done", task
        assert "482916" not in task["steps"][0]["result"], task["steps"][0]
        assert "••••••" in task["steps"][0]["result"], task["steps"][0]
    finally:
        brain.chat_stream = original
        agent.TOOLS["find_otp"]["fn"] = orig_fn


def test_round3_browser_type_no_echo():
    """browser_type must not echo the typed text back — it is often a
    password, and the return string lands in the step log + UI."""
    from backend.app.tools import browser_tool

    class _FakePage:
        def fill(self, selector, text, timeout=8000):
            pass

        def click(self, selector, timeout=8000):
            pass

        def wait_for_timeout(self, ms):
            pass

    session = browser_tool.BrowserSession()
    session._page_impl = _FakePage()
    out = session.type("input[name=password]", "hunter2-secret-pw")
    assert "hunter2-secret-pw" not in out, out
    assert "characters into input[name=password]" in out, out


def test_round3_git_url_masking():
    """A remote URL with embedded credentials must never be echoed back:
    not in the return value, not in a git error, not via the mask helper."""
    from backend.app.tools import github_tool

    assert "TOKEN123" not in github_tool.mask_url_credentials(
        "https://user:TOKEN123@github.com/u/r.git")
    assert github_tool.mask_url_credentials(
        "https://github.com/u/r.git") == "https://github.com/u/r.git"
    repo = TMP / "round3-repo"
    github_tool.github_init(str(repo))
    cred = "https://satyam:ghp_SECRET123@github.com/satyam/r.git"
    out = github_tool.github_remote_add(str(repo), cred)
    assert "ghp_SECRET123" not in out and "••••" in out, out
    # The _run_git error path (not a repo) must mask too.
    (TMP / "round3-notrepo").mkdir(exist_ok=True)
    try:
        github_tool.github_remote_add(str(TMP / "round3-notrepo"), cred)
        raise AssertionError("expected a git error")
    except RuntimeError as e:
        assert "ghp_SECRET123" not in str(e), str(e)


def test_round3_file_url_denylist():
    """file:// must not open system files, hidden files/dirs (where
    credentials live) or the token DB — but a plain local test page in
    a normal folder still loads (the fill-form tests rely on that)."""
    from backend.app.tools import browser_tool
    for bad in (
            "file:///etc/passwd",
            "file:///proc/self/environ",
            "file:///home/user/.bash_history",
            "file:///home/user/.ssh/id_ed25519",
            "file:///home/user/%2Essh/id_ed25519",  # encoded dot-segment
            "file:///home/user/.linda/data/satyam.db",
            "file:///home/user/.env",
            "file:///home/user/project/token.json"):
        try:
            browser_tool._validate_url(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"file URL was allowed: {bad}")
    page = TMP / "round3-page.html"
    page.write_text("<h1>hi</h1>")
    assert browser_tool._validate_url(page.as_uri()) == page.as_uri()
    # SSRF note: http(s) to localhost is INTENTIONALLY reachable — local
    # demos and dev servers run there (known design tension, not a bug
    # to "fix" by blocking local use).
    assert browser_tool._validate_url("http://127.0.0.1:8000/health") == \
        "http://127.0.0.1:8000/health"


def test_round3_webhook_rate_limit():
    """Dispatchable inbound TEXT is rate-limited per platform (429
    past the cap) so a forged-sender flood can't burn brain quota —
    but status receipts (sent/delivered/read, which Meta sends for
    every reply) do NOT count against that budget, and neither do
    unsigned deliveries acked while auto-reply is off. A generous
    raw-POST cap still bounds total flood CPU."""
    import hashlib
    import hmac
    import json as _json
    import time as _time

    from backend.app.config import settings
    from backend.app.messaging import store, webhooks

    client = _client()
    orig_limit = webhooks._WEBHOOK_RATE_LIMIT_PER_MINUTE
    orig_enabled = store.get_platform_enabled("whatsapp")
    orig_secret = settings.whatsapp_app_secret
    orig_token = settings.whatsapp_token
    orig_target = settings.whatsapp_phone_number_id
    orig_dispatch = webhooks._dispatch
    dispatched = []
    webhooks._dispatch = lambda platform, message: dispatched.append(
        message["message_id"]) or True
    secret = "r3-test-app-secret"
    settings.whatsapp_app_secret = secret
    settings.whatsapp_token = "r3-test-token"
    settings.whatsapp_phone_number_id = "12345"
    webhooks._WEBHOOK_RATE_LIMIT_PER_MINUTE = 3
    webhooks._rate_hits["whatsapp"].clear()
    webhooks._raw_hits["whatsapp"].clear()
    store.set_platform_enabled("whatsapp", True)

    def post(payload, sign=True):
        raw = _json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        if sign:
            headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(
                secret.encode(), raw, hashlib.sha256).hexdigest()
        return client.post("/webhook/whatsapp", content=raw,
                           headers=headers).status_code

    def text_payload(i):
        return {"object": "whatsapp_business_account", "entry": [{
            "changes": [{"value": {
                "messaging_product": "whatsapp",
                "messages": [{
                    "from": f"r3sender{i}", "id": f"wamid.r3-{i}",
                    "timestamp": str(int(_time.time())),
                    "type": "text",
                    "text": {"body": "hello"}}]}}]}]}

    def status_payload(i):
        return {"object": "whatsapp_business_account", "entry": [{
            "changes": [{"value": {
                "messaging_product": "whatsapp",
                "statuses": [{
                    "id": f"wamid.r3-status-{i}",
                    "status": "delivered",
                    "timestamp": str(int(_time.time())),
                    "recipient_id": "919999999999"}]}}]}]}

    try:
        # Statuses: never counted, never dispatched, always acked —
        # even well past the dispatchable cap.
        assert [post(status_payload(i)) for i in range(10)] == [200] * 10
        assert dispatched == [], dispatched
        # Dispatchable text: cap of 3, then 429 (Meta redelivers).
        assert [post(text_payload(i)) for i in range(5)] == \
            [200, 200, 200, 429, 429]
        assert dispatched == [f"wamid.r3-{i}" for i in range(3)], dispatched
        # More statuses still acked after the text cap is hit.
        assert post(status_payload(99)) == 200
        # Unsigned while OFF: acked, not dispatched, and does not
        # consume the dispatchable budget.
        settings.whatsapp_app_secret = ""
        store.set_platform_enabled("whatsapp", False)
        webhooks._rate_hits["whatsapp"].clear()
        assert [post(text_payload(100 + i), sign=False)
                for i in range(5)] == [200] * 5
        assert len(dispatched) == 3, dispatched
    finally:
        webhooks._WEBHOOK_RATE_LIMIT_PER_MINUTE = orig_limit
        webhooks._rate_hits["whatsapp"].clear()
        webhooks._raw_hits["whatsapp"].clear()
        webhooks._dispatch = orig_dispatch
        settings.whatsapp_app_secret = orig_secret
        settings.whatsapp_token = orig_token
        settings.whatsapp_phone_number_id = orig_target
        store.set_platform_enabled("whatsapp", orig_enabled)


def test_error_hunt_2026_12_12_regressions():
    """Regressions from the 2026-12-12 error hunt (backend + PWA)."""
    from backend.app.gmail.otp import extract_otp
    from backend.app.tools.code_run import child_env

    # OTP: a longer digit run is not a code; a year before the real
    # code must not hide it.
    assert extract_otp("Your OTP is 123456789012") is None
    assert extract_otp("code expires 2026, OTP: 1234") == "1234"

    # run_python children must not inherit Linda's secrets.
    env = child_env()
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                 "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        assert name not in env, f"{name} leaked to code child env"

    client = _client()
    # Manual memory save redacts OTPs like the agent path does, and a
    # key containing "/" can be deleted again.
    r = client.post("/memory", json={"key": "audit/otp",
                                     "value": "my OTP is 482916 ok"})
    assert r.status_code == 200, r.text
    facts = {f["key"]: f["value"]
             for f in client.get("/memory").json()["memories"]}
    assert "482916" not in facts.get("audit/otp", ""), facts
    r = client.delete("/memory/audit/otp")
    assert r.status_code == 200, r.text

    # PWA wiring: send-in-flight guard, per-bubble retry text, and the
    # v35 service-worker shell.
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    assert "taskBusy" in js and "retryText" in js
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v39" in sw


# ---------------------------------------------------------------------------

# --- Batch A (2026-12-13): browser wedge / atomic .env / brain errors ---
def test_batchA_browser_wedge_timeout_and_stale_drop():
    """A wedged browser call times out (never hangs forever), calls
    queued before the wedge are dropped instead of replayed, and the
    browser thread serves new calls afterwards."""
    import threading as _threading
    import time as _time

    from backend.app.tools import browser_tool

    session = browser_tool.BrowserSession()
    results = {}

    def call(name, fn, timeout):
        try:
            results[name] = ("ok", session._run(fn, timeout=timeout))
        except Exception as e:  # noqa: BLE001
            results[name] = ("err", e)

    wedged = _threading.Thread(
        target=call, args=("wedged", lambda: _time.sleep(1.2), 0.3))
    wedged.start()
    _time.sleep(0.1)  # queued behind the wedge, before recovery
    stale = _threading.Thread(
        target=call, args=("stale", lambda: "must not run", 10))
    stale.start()
    wedged.join(10)
    stale.join(10)
    assert results["wedged"][0] == "err", results
    assert isinstance(results["wedged"][1],
                      browser_tool.BrowserTimeoutError), results
    assert results["stale"][0] == "err", results
    assert isinstance(results["stale"][1],
                      browser_tool.BrowserTimeoutError), results
    assert session._run(lambda: 42, timeout=5) == 42


def test_batchA_env_save_atomic():
    """Settings save is one atomic write: a crash at rename leaves
    .env byte-identical (no partial provider/key mix); a normal save
    preserves comments and unrelated keys."""
    from backend.app import config

    env_path = config.ENV_PATH
    backup = env_path.read_bytes() if env_path.exists() else None
    original = ("# keep me\nMODEL_PROVIDER=gemini\n"
                "WHATSAPP_TOKEN=tok-keep\nHOST=127.0.0.1\n")
    try:
        env_path.write_text(original, encoding="utf-8")
        config.settings.refresh()
        real_replace = os.replace

        def crash_replace(*_args):
            raise OSError("simulated crash at rename")

        os.replace = crash_replace
        try:
            try:
                config.save_settings(
                    {"provider": "groq", "groq_api_key": "gsk_fake"})
            except OSError:
                pass
            else:
                raise AssertionError("crash save should raise")
        finally:
            os.replace = real_replace
        assert env_path.read_text(encoding="utf-8") == original
        config.save_settings(
            {"provider": "groq", "groq_api_key": "gsk_fake"})
        text = env_path.read_text(encoding="utf-8")
        assert "# keep me" in text and "tok-keep" in text, text
        assert "127.0.0.1" in text, text
        assert config.settings.provider == "groq"
        assert config.settings.groq_api_key == "gsk_fake"
    finally:
        if backup is None:
            env_path.unlink(missing_ok=True)
        else:
            env_path.write_bytes(backup)
        config.settings.refresh()


def test_batchA_brain_error_in_200_and_redaction():
    """Provider errors inside an HTTP 200 body map to the real reason
    (402 credits, not 'empty reply'), 408 is a transient timeout, and
    echoed keys are redacted from provider text."""
    err = brain._provider_error(
        "openrouter",
        {"error": {"code": 402, "message": "Insufficient credits"}})
    assert err is not None and not err.transient, err
    assert "credits" in str(err), err
    err = brain._http_error("groq", 408)
    assert err.transient and err.timed_out, err
    leaked = brain._redact_secrets(
        "Incorrect API key provided: sk-or-FAKEKEY1234567890 "
        "and AIzaFAKEKEY1234567890")
    assert "FAKEKEY" not in leaked, leaked
    assert brain._provider_error("groq", {"choices": []}) is None



# --- Batch B+C (2026-12-13): memory/restore/upload guards + PWA wiring ---
def test_batchBC_memory_restore_upload_pwa():
    """Long memory keys round-trip (remember/recall/delete share one
    normalisation); a restore turns a running task into interrupted
    and collapses spaced duplicate fact keys into one; a binary
    renamed .txt is rejected; PWA long-chat batch rendering + SW v38
    are wired."""
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    assert "idx === lastIdx" in js and "batchRendering" in js
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v39" in sw

    long_key = "fix10-" + "k" * 100
    memory.remember(long_key, "long-key-value")
    assert memory.recall(long_key) == "long-key-value"
    assert memory.delete_memory(long_key) is True
    assert memory.recall(long_key) is None

    counts = memory.restore_data({
        "app": "linda", "version": memory.BACKUP_VERSION,
        "conversations": [],
        "memories": [{"key": "  fix10-city  ", "value": "first"},
                     {"key": "fix10-city", "value": "second"}],
        "tasks": [{"id": "fix10-running-task", "task": "was running",
                   "result": "", "status": "running"}],
    }, "merge")
    assert counts["memories"] == 1, counts
    assert memory.recall("fix10-city") == "second"
    assert memory.recall("  fix10-city  ") == "second"
    task = next(t for t in memory.recent_tasks(50)
                if t["id"] == "fix10-running-task")
    assert task["status"] == "interrupted", task
    memory.delete_memory("fix10-city")

    resp = _client().post("/chat/upload", files={
        "file": ("fake.txt", b"MZ\x00\x90binary", "text/plain")})
    assert resp.status_code == 400, resp.text


def test_fix5_upload_precheck_codefence_delete_title_search():
    """Upload precheck + code-fence first line + delete error check are
    wired in PWA (SW v38); a first message literally 'New chat' keeps
    its title; conversation search folds non-ASCII case."""
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    assert "ALLOWED_UPLOAD_EXTENSIONS" in js or "allowedUpload" in js \
        or ".yaml" in js.split("uploadFile")[1][:2000]
    assert "2 * 1024 * 1024" in js
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v39" in sw

    cid = memory.create_conversation()
    memory.log_message("user", "New chat", cid)
    memory.log_message("user", "Plan my Goa trip please", cid)
    titles = {c["id"]: c["title"] for c in memory.list_conversations()}
    assert titles[cid] == "New chat", titles[cid]

    cid2 = memory.create_conversation()
    memory.log_message("user", "café menu aur Straße plan", cid2)
    assert any(c["id"] == cid2
               for c in memory.search_conversations("CAFÉ"))
    assert any(c["id"] == cid2
               for c in memory.search_conversations("STRASSE"))



# --- Fix15 (2026-12-18): audit round regressions -----------------------
def test_fix15_audit_round_2026_12_18():
    """15-fix audit round: unsigned webhooks fail closed while
    auto-reply is live; cross-origin simple requests are refused;
    file:// credential names/symlinks blocked; OTP redaction covers
    verification/PIN/Hindi phrasing; URL query secrets masked; huge
    ids / deep JSON / lone surrogates are clean errors, not 500s;
    queued browser calls time out without killing the browser;
    Kaggle SystemExit becomes RuntimeError; auto-reply honours
    turn-off mid-reply and unmarks failed attempts; site-profiles
    seeding is wired; PWA touch/keyboard/polling/settings/toast
    fixes are wired (SW v38)."""
    import threading as _threading
    import time as _time

    from backend.app import config
    from backend.app.agent import extract_json, redact_otp_text
    from backend.app.messaging import autoreply, store
    from backend.app.tools import browser_tool, kaggle_tool
    from backend.app.tools.github_tool import mask_url_credentials

    # OTP redaction breadth + surrogate safety.
    assert "482916" not in redact_otp_text("482916 hai, bhar do")
    assert "482916" not in redact_otp_text("verification number is 482916")
    assert "4829" not in redact_otp_text("Your PIN is 4829")
    redact_otp_text("bad \ud800 surrogate").encode("utf-8")  # no crash
    # Deep nesting must not raise RecursionError out of extract_json
    # (it may recover an inner object or return None).
    extract_json('{"a": ' * 5000 + "1" + "}" * 5000)

    # URL query secrets masked, normal params untouched.
    masked = mask_url_credentials(
        "https://x.test/reset?tok" + "en=SECRETVALUE&next=/home")
    assert "SECRETVALUE" not in masked and "next=/home" in masked

    # file:// credential-ish names + symlink smuggling blocked.
    for bad in ("file:///home/user/passwords.txt",
                "file:///home/user/my-credentials.json",
                "file:///home/user/data/token.json.bak"):
        try:
            browser_tool._validate_url(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"file URL was allowed: {bad}")
    secret_file = TMP / "fix15-secret-target.txt"
    secret_file.write_text("nope")
    link = TMP / "fix15-innocent-page.html"
    try:
        link.unlink()
    except FileNotFoundError:
        pass
    # Name the target credential-ish via a second link hop is complex;
    # direct symlink to a .env-named file covers the resolve check.
    env_target = TMP / "fix15.env"
    env_target.write_text("KEY=1")
    link.symlink_to(env_target)
    try:
        browser_tool._validate_url(link.as_uri())
        raise AssertionError("symlink to .env was allowed")
    except ValueError:
        pass

    client = _client()
    # Huge conversation ids: clean 404, never a 500.
    huge = "9" * 30
    assert client.patch(f"/conversations/{huge}",
                        json={"title": "x"}).status_code == 404
    assert client.delete(f"/conversations/{huge}").status_code == 404
    assert client.get(
        f"/chat/history?conversation_id={huge}").status_code == 404
    # Backup with a huge chat id: clean 400.
    resp = client.post("/backup/restore", json={
        "backup": {"app": "linda", "version": memory.BACKUP_VERSION,
                   "conversations": [{"id": 10 ** 30, "messages": []}],
                   "memories": [], "tasks": []},
        "mode": "replace", "confirm_replace": True})
    assert resp.status_code == 400, resp.text

    # Cross-origin simple request refused; no-Origin client allowed.
    resp = client.post(
        "/chat/upload",
        files={"file": ("fix15.txt", b"hello", "text/plain")},
        headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403, resp.text
    resp = client.post(
        "/browser/stop", headers={"Sec-Fetch-Site": "cross-site"})
    assert resp.status_code == 403, resp.text

    # Unsigned webhook while auto-reply is live: refused (403), and
    # auto-reply turn-off mid-reply + failure unmarking.
    settings = config.settings
    orig = (settings.whatsapp_app_secret, settings.whatsapp_token,
            settings.whatsapp_phone_number_id,
            store.get_platform_enabled("whatsapp"))
    try:
        settings.whatsapp_app_secret = ""
        settings.whatsapp_token = "fix15-token"
        settings.whatsapp_phone_number_id = "fix15-target"
        store.set_platform_enabled("whatsapp", True)
        resp = client.post("/webhook/whatsapp", json={
            "object": "whatsapp_business_account", "entry": []})
        assert resp.status_code == 403, resp.text

        sent = []
        def chat_then_off(messages, temperature=0.7):
            store.set_platform_enabled("whatsapp", False)
            return "hello back"
        out = autoreply.handle_incoming(
            "whatsapp", "fix15-msg-1", "fix15-contact", "hi",
            _time.time(), chat_fn=chat_then_off,
            send_fn=lambda *a: sent.append(a) or "id1")
        assert out["reason"] == "turned_off_mid_reply", out
        assert not sent, sent

        store.set_platform_enabled("whatsapp", True)
        def brain_boom(messages, temperature=0.7):
            raise autoreply.brain.BrainError("down")
        out = autoreply.handle_incoming(
            "whatsapp", "fix15-msg-2", "fix15-contact", "hi",
            _time.time(), chat_fn=brain_boom,
            send_fn=lambda *a: "id2")
        assert out["reason"] == "brain_error", out
        # Unmarked: the same id can be handled again (redelivery).
        assert store.mark_message_seen("whatsapp", "fix15-msg-2") is True
    finally:
        (settings.whatsapp_app_secret, settings.whatsapp_token,
         settings.whatsapp_phone_number_id) = orig[:3]
        store.set_platform_enabled("whatsapp", orig[3])

    # Kaggle SystemExit -> RuntimeError (task thread survives).
    try:
        kaggle_tool._timed(lambda: (_ for _ in ()).throw(SystemExit(1)),
                           "test exit")
        raise AssertionError("SystemExit escaped _timed")
    except RuntimeError:
        pass

    # Queued browser call times out WITHOUT wedge recovery: the
    # healthy long call still completes and generation is unchanged.
    session = browser_tool.BrowserSession()
    gen_before = session._browser_generation
    results = {}
    def call(name, fn, timeout):
        try:
            results[name] = ("ok", session._run(fn, timeout=timeout))
        except Exception as e:  # noqa: BLE001
            results[name] = ("err", e)
    slow = _threading.Thread(
        target=call, args=("slow", lambda: _time.sleep(1.0) or "done", 10))
    slow.start()
    _time.sleep(0.1)
    queued = _threading.Thread(
        target=call, args=("queued", lambda: "must not run", 0.3))
    queued.start()
    slow.join(10)
    queued.join(10)
    assert results["slow"] == ("ok", "done"), results
    assert results["queued"][0] == "err", results
    assert session._browser_generation == gen_before, "browser was killed"
    assert session._run(lambda: 42, timeout=5) == 42

    # site-profiles seeding wired in config.
    cfg = (ROOT / "backend" / "app" / "config.py").read_text()
    assert "site-profiles.yaml" in cfg and "_profiles_dst" in cfg

    # PWA wiring: touch suppression, keyboard ordering/paste,
    # polling guards, settings guards, toast above overlay, SW v38.
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    assert "suppressClickUntil" in js
    assert 'e.key.toLowerCase() === "v"' in js
    assert "browserStateInFlight" in js and "healthInFlight" in js
    assert 'throw new Error("settings " + r.status)' in js
    assert "Math.max(1, Math.min(50," in js
    assert "approvalToastShown" in js
    css = (ROOT / "backend" / "static" / "style.css").read_text()
    assert "z-index: 90" in css
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v39" in sw


def test_backend_fixes_2026_12_24():
    """Regression pack: files_write keeps the existing file mode;
    explicit unknown conversation_id is a 404 (None still falls
    back); stored thought/finish/task-result are display-capped;
    messaging status/health include verify token + app secret
    (enabled-but-partial = fail); a failed auto-reply + redelivery
    does not duplicate the inbound turn in contact history;
    code_run is not delayed/emptied by a grandchild holding the
    pipes; github _run_capture drains a bounded tail; Kaggle
    downloads get a longer timeout; brain test-key verifies the
    selected model against the models list."""
    import stat as _stat
    import time as _time

    from backend.app import health
    from backend.app.config import settings
    from backend.app.messaging import autoreply, store
    from backend.app.tools import code_run, kaggle_tool, messaging_tool

    # 1. files_write preserves mode.
    if os.name == "posix":
        files_tool.files_write("modefix/run.sh", "echo one\n")
        target = TMP / "workspace" / "modefix" / "run.sh"
        os.chmod(target, 0o755)
        files_tool.files_write("modefix/run.sh", "echo two\n")
        assert _stat.S_IMODE(target.stat().st_mode) == 0o755, oct(
            target.stat().st_mode)
        os.chmod(target, 0o640)
        files_tool.files_write("modefix/run.sh", "echo three\n")
        assert _stat.S_IMODE(target.stat().st_mode) == 0o640
        assert files_tool.files_read("modefix/run.sh") == "echo three\n"

    # 2. Explicit unknown conversation_id -> 404; no id still works.
    client = _client()
    assert client.get(
        "/chat/history?conversation_id=987654321").status_code == 404
    resp = client.post("/chat", json={
        "message": "hello?", "conversation_id": 987654321})
    assert resp.status_code == 404, resp.text
    assert client.get("/chat/history").status_code == 200

    # 3. Stored thought / finish-step / task result caps.
    step = agent._redact_step({
        "thought": "t" * 5000, "action": "finish", "args": {},
        "result": "r" * 60000})
    assert len(step["thought"]) < 2200, len(step["thought"])
    assert "cut for display" in step["thought"]
    assert len(step["result"]) < 50200, len(step["result"])
    assert "cut for display" in step["result"]
    store_ts = agent.TaskStore()
    tid = store_ts.create("cap probe")
    store_ts.set_partial(tid, {"kind": "thought", "text": "p" * 5000})
    assert len(store_ts.get(tid)["partial"]["text"]) < 2200
    store_ts.finish(tid, result="a" * 60000)
    assert len(store_ts.get(tid)["result"]) < 50200

    # 4+6. Messaging readiness + autoreply redelivery dedupe.
    orig = (settings.whatsapp_token,
            settings.whatsapp_phone_number_id,
            settings.whatsapp_verify_token,
            settings.whatsapp_app_secret)
    orig_enabled = store.get_platform_enabled("whatsapp")
    try:
        settings.whatsapp_token = "fix-token"
        settings.whatsapp_phone_number_id = "12345"
        settings.whatsapp_verify_token = ""
        settings.whatsapp_app_secret = ""
        store.set_platform_enabled("whatsapp", True)
        status = messaging_tool.get_messaging_status()
        assert "WHATSAPP_VERIFY_TOKEN" in status, status
        assert "WHATSAPP_APP_SECRET" in status, status
        assert "incomplete" in status, status
        assert "I'm replying to incoming messages myself" not in status
        check = health.check_messaging("whatsapp")
        assert check["status"] == "fail", check
        assert "verify token" in check["detail"], check
        assert "app secret" in check["detail"], check
        # Enabled with NOTHING set is a fail too, not a skip.
        settings.whatsapp_token = ""
        settings.whatsapp_phone_number_id = ""
        assert health.check_messaging("whatsapp")["status"] == "fail"
        # Disabled stays a skip.
        store.set_platform_enabled("whatsapp", False)
        assert health.check_messaging("whatsapp")["status"] == "skip"

        # Failed reply (brain down) + redelivery: inbound recorded
        # exactly once, only after the successful retry.
        settings.whatsapp_token = "fix-token"
        settings.whatsapp_phone_number_id = "12345"
        store.set_platform_enabled("whatsapp", True)
        contact = "fix24-contact"

        def brain_down(messages, temperature=0.7):
            raise brain.BrainError("down")

        out = autoreply.handle_incoming(
            "whatsapp", "fix24-msg-1", contact, "namaste",
            _time.time(), chat_fn=brain_down,
            send_fn=lambda *a: "sent-1")
        assert out["reason"] == "brain_error", out
        assert store.get_history("whatsapp", contact) == []
        out = autoreply.handle_incoming(
            "whatsapp", "fix24-msg-1", contact, "namaste",
            _time.time(),
            chat_fn=lambda messages, temperature=0.7: "hello!",
            send_fn=lambda *a: "sent-1")
        assert out["action"] == "replied", out
        hist = store.get_history("whatsapp", contact)
        assert [h["role"] for h in hist] == ["user", "assistant"], hist
        assert [h["content"] for h in hist].count("namaste") == 1, hist

        # Same for a failed SEND + redelivery.
        contact2 = "fix24-contact-2"

        def send_down(*a):
            raise RuntimeError("meta down")

        out = autoreply.handle_incoming(
            "whatsapp", "fix24-msg-2", contact2, "hi there",
            _time.time(),
            chat_fn=lambda messages, temperature=0.7: "hello!",
            send_fn=send_down)
        assert out["reason"] == "send_failed", out
        assert store.get_history("whatsapp", contact2) == []
        out = autoreply.handle_incoming(
            "whatsapp", "fix24-msg-2", contact2, "hi there",
            _time.time(),
            chat_fn=lambda messages, temperature=0.7: "hello!",
            send_fn=lambda *a: "sent-2")
        assert out["action"] == "replied", out
        hist = store.get_history("whatsapp", contact2)
        assert [h["content"] for h in hist].count("hi there") == 1, hist
    finally:
        (settings.whatsapp_token, settings.whatsapp_phone_number_id,
         settings.whatsapp_verify_token,
         settings.whatsapp_app_secret) = orig
        store.set_platform_enabled("whatsapp", orig_enabled)

    # 7. Grandchild inheriting the pipes: parent output survives
    # and the result is prompt (was: ~10s join + empty output).
    if os.name == "posix":
        files_tool.files_write(
            "grandchild/parent.py",
            "import subprocess, sys\n"
            "print('parent-out', flush=True)\n"
            "print('parent-err', file=sys.stderr, flush=True)\n"
            "subprocess.Popen([sys.executable, '-c',\n"
            "                  'import time; time.sleep(4)'])\n")
        t0 = _time.time()
        out = code_run.run_python("grandchild/parent.py", timeout=30)
        assert _time.time() - t0 < 2.5, _time.time() - t0
        assert "parent-out" in out and "parent-err" in out, out

    # 8. github _run_capture: bounded tail, no unbounded buffering.
    rc, out = github_tool._run_capture(
        [sys.executable, "-c",
         "print('x' * 500000); print('TAIL-MARK')"],
        str(TMP / "workspace"), 30)
    assert rc == 0 and out.endswith("TAIL-MARK"), out[-100:]
    assert len(out) <= 4000, len(out)

    # 9. Kaggle downloads get a longer timeout than list/submit.
    assert kaggle_tool._KAGGLE_DOWNLOAD_TIMEOUT > \
        kaggle_tool._KAGGLE_CALL_TIMEOUT
    try:
        kaggle_tool._timed(lambda: _time.sleep(2), "test download",
                           timeout=0.2)
        raise AssertionError("explicit timeout ignored")
    except RuntimeError as e:
        assert "0.2s" in str(e), str(e)

    # 10. Brain test-key model verdicts.
    ok, msg = brain._model_list_verdict(
        "Groq", "llama-x", ["llama-x", "other"])
    assert ok and "available" in msg, msg
    ok, msg = brain._model_list_verdict(
        "Google", "gemini-x", ["models/gemini-x"])
    assert ok and "available" in msg, msg
    ok, msg = brain._model_list_verdict(
        "Groq", "retired-model", ["llama-x"])
    assert not ok and "not in" in msg, msg
    ok, msg = brain._model_list_verdict("Groq", "llama-x", [])
    assert ok and "couldn't verify" in msg, msg


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--only":
        # Single-check mode: run ONE check in this process and exit
        # 0 (pass), 1 (fail), 2 (skip), 3 (unknown name). Used by
        # check_isolated() — a check that mutates shared global state
        # (memory.DB_PATH) runs here, in a process with no background
        # agent threads, instead of inside the full suite.
        fn_name = sys.argv[2]
        fn = globals().get(fn_name)
        if not callable(fn):
            print(f"unknown check: {fn_name}")
            sys.exit(3)
        short = fn_name[5:] if fn_name.startswith("test_") else fn_name
        check(short, fn)
        sys.exit(0 if PASSED else (2 if SKIPPED else 1))
    print(f"Temp dir: {TMP}")
    check("memory", test_memory)
    check("memory_endpoints", test_memory_endpoints)
    check("agent_memory_context", test_agent_memory_context)
    check("pwa_memory_wiring", test_pwa_memory_wiring)
    check("flutter_memory_wiring", test_flutter_memory_wiring)
    check("approvals_auto", test_approvals_auto)
    check("approvals_ask_approve", test_approvals_ask_approve)
    check("approvals_ask_reject", test_approvals_ask_reject)
    check("files_tool", test_files)
    check("github_local", test_github_local)
    check("agent_loop_stub_brain", test_agent_loop_with_stub_brain)
    check("task_stop", test_task_stop)
    check("brain_gemini_unreachable", test_brain_gemini_unreachable)
    check("brain_retry_transient", test_brain_retry)
    check("brain_no_retry_permanent", test_brain_no_retry_on_permanent_error)
    check("gemini_reply_extraction", test_gemini_reply_extraction)
    check("gemini_empty_reply_retried", test_gemini_empty_reply_retried)
    check("gemini_empty_reply_gives_up", test_gemini_empty_reply_gives_up_cleanly)
    check("brain_gemini_default", test_brain_gemini_default)
    check("provider_key_hint", test_provider_key_hint)
    check("brain_openai_compatible_providers",
          test_brain_openai_compatible_providers)
    check("brain_anthropic", test_brain_anthropic)
    check("brain_provider_agent_loop", test_brain_provider_agent_loop)
    check("brain_stream_openai_compatible",
          test_brain_stream_openai_compatible)
    check("brain_stream_gemini", test_brain_stream_gemini)
    check("brain_stream_anthropic", test_brain_stream_anthropic)
    check("brain_stream_fallback", test_brain_stream_fallback)
    check("agent_partial_extraction", test_agent_partial_extraction)
    check("agent_streaming_task", test_agent_streaming_task)
    check("pwa_streaming_wiring", test_pwa_streaming_wiring)
    check("flutter_streaming_wiring", test_flutter_streaming_wiring)
    check("brain_provider_switch_persists",
          test_brain_provider_switch_persists)
    check("brain_wrong_key_fails_cleanly",
          test_brain_wrong_key_fails_cleanly)
    check("settings_test_provider", test_settings_test_provider)
    check("browser_live_view", test_browser_live_view)
    check("browser_tool_arg_aliases", test_browser_tool_arg_aliases)
    check("pwa_browser_live_wiring", test_pwa_browser_live_wiring)
    check("browser_control_state", test_browser_control_state)
    check("browser_user_input_forwarding", test_browser_user_input_forwarding)
    check("browser_panel_endpoints", test_browser_panel_endpoints)
    check("browser_tabs_navigation", test_browser_tabs_navigation)
    check("pwa_browser_panel_wiring", test_pwa_browser_panel_wiring)
    check("agent_loop_stop_flag", test_agent_loop_stop_flag)
    check("stop_feedback_message", test_stop_feedback_message)
    check("browser_stop_endpoint", test_browser_stop_endpoint)
    check("browser_panel_buttons_wiring", test_browser_panel_buttons_wiring)
    check("pwa_copy_button", test_pwa_copy_button)
    check("pwa_message_timestamps", test_pwa_message_timestamps)
    check("pwa_new_chat_shortcut", test_pwa_new_chat_shortcut)
    check("pwa_retry_button", test_pwa_retry_button)
    check("kaggle_no_creds", test_kaggle_no_creds)
    check("browser_headless", test_browser_headless)
    check("health_endpoint", test_health_endpoint)
    check("settings_masking", test_settings_masking)
    check("settings_view_key", test_settings_view_key)
    check("settings_write_and_validate", test_settings_write_and_validate)
    check("settings_test_gemini", test_settings_test_gemini)
    check("api_token_auth", test_api_token_auth)
    check("system_prompt_auto_language", test_system_prompt_auto_language)
    check("pwa_voice_wiring", test_pwa_voice_wiring)
    check("messaging_webhook_verification",
          test_messaging_webhook_verification)
    check("messaging_signature_and_parse",
          test_messaging_signature_and_parse)
    check("messaging_autoreply_engine", test_messaging_autoreply_engine)
    check("messaging_send_ignores_proxy_env",
          test_messaging_send_ignores_proxy_env)
    check("messaging_webhook_end_to_end", test_messaging_webhook_end_to_end)
    check("messaging_chat_control", test_messaging_chat_control)
    check("messaging_secure_credentials", test_messaging_secure_credentials)
    check("gmail_stub_search_and_parse", test_gmail_stub_search_and_parse)
    check("gmail_otp_extraction", test_gmail_otp_extraction)
    check("gmail_find_otp_window", test_gmail_find_otp_window)
    check("gmail_not_configured", test_gmail_not_configured)
    check("gmail_tools_and_prompt", test_gmail_tools_and_prompt)
    check("browser_persistent_profile", test_browser_persistent_profile)
    check("browser_fill_form", test_browser_fill_form)
    check("browser_fill_otp_stub", test_browser_fill_otp_stub)
    check("browser_fill_otp_user_code", test_browser_fill_otp_user_code)
    check("otp_code_redaction", test_otp_code_redaction)
    check("sms_otp_prompt", test_sms_otp_prompt)
    check("welcome_message_english", test_welcome_message_english)
    check("chat_ui_english_and_clean", test_chat_ui_english_and_clean)
    check("pwa_composer_resets", test_pwa_composer_resets)
    check("pwa_history_race", test_pwa_history_race)
    check("pwa_settings_save_keeps_edits",
          test_pwa_settings_save_keeps_edits)
    check("pwa_test_key_stale_result_dropped",
          test_pwa_test_key_stale_result_dropped)
    check("pwa_chat_http_error_not_offline",
          test_pwa_chat_http_error_not_offline)
    check("pwa_restore_rejects_nonarray_conversations",
          test_pwa_restore_rejects_nonarray_conversations)
    check("pwa_large_history_renders", test_pwa_large_history_renders)
    check("pwa_long_message_renders", test_pwa_long_message_renders)
    check("pwa_hidden_tab_pauses_polling",
          test_pwa_hidden_tab_pauses_polling)
    check("chat_history_store", test_chat_history_store)
    check("chat_history_endpoint", test_chat_history_endpoint)
    check("chat_history_redaction", test_chat_history_redaction)
    check("conversations_store", test_conversations_store)
    check_isolated("conversations_migration", test_conversations_migration)
    check("conversations_endpoint", test_conversations_endpoint)
    check("conversations_search", test_conversations_search)
    check("conversations_rename", test_conversations_rename)
    check("pwa_browser_screenshot_removed",
          test_pwa_browser_screenshot_removed)
    check("pwa_header_logo", test_pwa_header_logo)
    check("premium_header", test_premium_header)
    check("connections_endpoint", test_connections_endpoint)
    check("pwa_settings_view_key_connections",
          test_pwa_settings_view_key_connections_wiring)
    check("desktop_launcher", test_desktop_launcher)
    check("chat_history_ui_wiring", test_chat_history_ui_wiring)
    check("pwa_chat_history_renders", test_pwa_chat_history_renders)
    check("agent_tool_discipline", test_agent_tool_discipline)
    check("agent_plan_preview", test_agent_plan_preview)
    check("conversations_pin", test_conversations_pin)
    check_isolated("conversations_pin_migration",
                   test_conversations_pin_migration)
    check("conversations_truncate", test_conversations_truncate)
    check("chat_upload", test_chat_upload)
    check("health_uptime", test_health_uptime)
    check("pwa_dark_mode", test_pwa_dark_mode)
    check("pwa_voice_input", test_pwa_voice_input)
    check("no_pin_fresh_chat_confirm_remove", test_no_pin_fresh_chat_confirm_remove)
    check("pwa_edit_message", test_pwa_edit_message)
    check("pwa_code_block_copy", test_pwa_code_block_copy)
    check("pwa_draft_autosave", test_pwa_draft_autosave)
    check("pwa_offline_reconnect", test_pwa_offline_reconnect)
    check("pwa_file_upload", test_pwa_file_upload)
    check("pwa_install_splash", test_pwa_install_splash)
    check("pwa_health_panel", test_pwa_health_panel)
    check("backup_export_restore", test_backup_export_restore)
    check("task_history_endpoint", test_task_history_endpoint)
    check("browser_bookmarks_removed", test_browser_bookmarks_removed)
    check("browser_open_validation", test_browser_open_validation)
    check("health_key_set_and_header_pill",
          test_health_key_set_and_header_pill)
    check("health_model_row_fails_without_key",
          test_health_model_row_fails_without_key)
    check("browser_open_failure_message", test_browser_open_failure_message)
    check("sw_shell_refresh", test_sw_shell_refresh)
    check("pwa_still_working_indicator", test_pwa_still_working_indicator)
    check("pwa_backup", test_pwa_backup)
    check("service_worker_never_caches_api",
          test_service_worker_never_caches_api)
    check("chats_search_inside_modal", test_chats_search_inside_modal)
    check("pwa_task_notifications", test_pwa_task_notifications)
    check("pwa_font_size", test_pwa_font_size)
    check("pwa_welcome_tour", test_pwa_welcome_tour)
    check("pwa_task_history", test_pwa_task_history)
    check("pwa_fullscreen_browser_wiring",
          test_pwa_fullscreen_browser_wiring)
    check("deep_api_hardening", test_deep_api_hardening)
    check("deep_backup_webhook_robustness",
          test_deep_backup_and_webhook_robustness)
    check("deep_tool_safety", test_deep_tool_safety)
    check("deep_agent_robustness", test_deep_agent_robustness)
    check("deep_config_memory_caps", test_deep_config_and_memory_caps)
    check("round1_brain_unknown_provider",
          test_round1_brain_unknown_provider)
    check("round1_stream_timeout_no_triple_retry",
          test_round1_stream_timeout_no_triple_retry)
    check("round1_stream_transient_still_retries",
          test_round1_stream_transient_still_retries)
    check("round1_agent_history_trim", test_round1_agent_history_trim)
    check_isolated("round1_init_db_race", test_round1_init_db_race)
    check_isolated("round1_memory_missing_data_dir",
                   test_round1_memory_missing_data_dir)
    check("round1_kaggle_timeout", test_round1_kaggle_timeout)
    check("round1_meta_error_shape", test_round1_meta_error_shape)
    check("round1_webhook_dispatch_bound",
          test_round1_webhook_dispatch_bound)
    check("round1_gmail_service_timeout",
          test_round1_gmail_service_timeout)
    check("round1_atomic_writes_and_corrupt_token",
          test_round1_atomic_writes_and_corrupt_token)
    check("round1_browser_snapshot_links_failure",
          test_round1_browser_snapshot_links_failure)
    check("round1_config_env_heal", test_round1_config_env_heal)
    check("round2_backup_streaming_large",
          test_round2_backup_streaming_large_history)
    check_isolated("round2_backup_roundtrip_over_1000",
                   test_round2_backup_roundtrip_over_1000_chats)
    check_isolated("round2_restore_replace_missing_id",
                   test_round2_restore_replace_missing_id)
    check("round2_webhook_all_messages_saturation",
          test_round2_webhook_all_messages_and_saturation)
    check("round2_approval_decide_after_cancel",
          test_round2_approval_decide_after_cancel)
    check("round2_task_restart_interrupted",
          test_round2_task_restart_interrupted)
    check("round2_health_gmail_corrupt_token",
          test_round2_health_gmail_corrupt_token)
    check("round2_health_git_local_config",
          test_round2_health_git_local_config)
    check("round2_log_message_cap", test_round2_log_message_cap)
    check("round2_msg_seen_prune_index", test_round2_msg_seen_prune_index)
    check("deep_pwa_accessibility", test_deep_pwa_accessibility_wiring)
    check("pwa_accessibility_round1", test_pwa_accessibility_round1)
    check("pwa_modal_focus_trap", test_pwa_modal_focus_trap)
    check("round3_chunked_body_cap", test_round3_chunked_body_cap)
    check("round3_otp_secret_redaction",
          test_round3_otp_and_secret_redaction)
    check("round3_browser_type_no_echo", test_round3_browser_type_no_echo)
    check("round3_git_url_masking", test_round3_git_url_masking)
    check("round3_file_url_denylist", test_round3_file_url_denylist)
    check("round3_webhook_rate_limit", test_round3_webhook_rate_limit)
    check("error_hunt_2026_12_12",
          test_error_hunt_2026_12_12_regressions)
    check("batchA_browser_wedge_timeout",
          test_batchA_browser_wedge_timeout_and_stale_drop)
    check("batchA_env_save_atomic", test_batchA_env_save_atomic)
    check("batchA_brain_error_in_200",
          test_batchA_brain_error_in_200_and_redaction)
    check("batchBC_memory_restore_upload_pwa",
          test_batchBC_memory_restore_upload_pwa)
    check("fix5_upload_codefence_delete_title_search",
          test_fix5_upload_precheck_codefence_delete_title_search)
    check("fix15_audit_round_2026_12_18",
          test_fix15_audit_round_2026_12_18)
    check("backend_fixes_2026_12_24", test_backend_fixes_2026_12_24)

    print()
    print(f"PASSED: {len(PASSED)}  FAILED: {len(FAILED)}  SKIPPED: {len(SKIPPED)}")
    if FAILED:
        print("Failed:", ", ".join(FAILED))
        sys.exit(1)
    print("All smoke tests passed.")
