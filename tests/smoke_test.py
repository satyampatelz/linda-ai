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
  * complex work: default max steps 30, a task that runs out of steps
    ends as stopped with a remaining note, resume continues it from
    the same step numbers (agent level + POST /tasks/{id}/resume),
    the system prompt teaches verify-before-finish, and the PWA +
    Flutter resume buttons are wired (stopped tasks only)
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
  * browser panel buttons (Open browser / Stop task / Take control):
    the agent loop honours a stop requested mid-task (stub brain that
    would keep calling tools), POST /browser/stop stops the running
    task without knowing its id (clean no-op when idle), and the
    three buttons are wired in the served PWA + Flutter panel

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


def skip(name, reason):
    raise _Skipped(reason)


def _as_stream(stub_chat):
    """Adapt a plain stub_chat(messages, ...) to the brain.chat_stream
    signature the agent loop calls: emit the reply via on_text (in two
    chunks, like a real stream), then return it."""
    def stub_stream(messages, on_text=None, temperature=0.2, timeout=180):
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


def test_flutter_resume_wiring():
    """The Flutter Tasks tab can resume a stopped task: ApiClient has
    resumeTask (POST /tasks/{id}/resume), and the task detail screen
    shows a Resume button only when the task is stopped."""
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "resumeTask" in api
    assert "/tasks/$taskId/resume" in api
    screen = (ROOT / "mobile_app" / "lib" / "screens"
              / "tasks_screen.dart").read_text()
    assert "resumeTask" in screen
    assert "task.status == 'stopped'" in screen
    assert "const Text('Resume')" in screen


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


def test_agent_verify_prompt():
    """Complex work: the agent must VERIFY its work before reporting
    success (read the file back / run it and check the output), and
    may retry a failed step differently — but never repeat a failing
    call with the same arguments."""
    from backend.app.agent import SYSTEM_PROMPT
    assert "VERIFY it before moving on" in SYSTEM_PROMPT
    assert "Never report success you have not checked" in SYSTEM_PROMPT
    assert ("Do not repeat a tool call that already failed with the "
            "same arguments") in SYSTEM_PROMPT
    assert "max 2 retries per step" not in SYSTEM_PROMPT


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
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"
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
            key = parse_qs(urlparse(self.path).query).get("key", [""])[0]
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


def test_max_steps_default_30():
    """Complex work: the default step budget is 30 (was 15) — a long
    task gets twice the room before it must stop and resume."""
    from backend.app.config import Settings, _bounded_int_env, settings
    assert Settings.max_steps == 30, Settings.max_steps
    if os.getenv("MAX_AGENT_STEPS") is None:
        assert settings.max_steps == 30, settings.max_steps
    # A hand-edited .env cannot push the agent outside the UI's 1-50 range.
    old = os.environ.get("MAX_AGENT_STEPS")
    try:
        for raw, want in (("0", 1), ("99", 50), ("junk", 30)):
            os.environ["MAX_AGENT_STEPS"] = raw
            assert _bounded_int_env("MAX_AGENT_STEPS", 30, 1, 50) == want
    finally:
        if old is None:
            os.environ.pop("MAX_AGENT_STEPS", None)
        else:
            os.environ["MAX_AGENT_STEPS"] = old
    html = (ROOT / "backend" / "static" / "index.html").read_text()
    assert 'id="setMaxSteps" type="number" min="1" max="50" step="1" value="30"' in html
    dart = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "maxAgentSteps:" in dart and "?? 30" in dart


def test_config_env_normalisation():
    """Hand-edited .env values fail safe: approval typos become auto,
    common boolean spellings work, and the port stays in range."""
    from backend.app.config import (_approval_mode_env, _bool_env,
                                    _bounded_int_env)
    names = ("APPROVAL_MODE", "BROWSER_HEADLESS", "PORT")
    old = {name: os.environ.get(name) for name in names}
    try:
        os.environ["APPROVAL_MODE"] = " ASK "
        assert _approval_mode_env() == "ask"
        os.environ["APPROVAL_MODE"] = "sometimes"
        assert _approval_mode_env() == "auto"
        for raw, want in (("yes", True), ("ON", True), ("0", False),
                          ("off", False), ("maybe", True)):
            os.environ["BROWSER_HEADLESS"] = raw
            assert _bool_env("BROWSER_HEADLESS", True) is want
        for raw, want in (("0", 1), ("70000", 65535), ("junk", 8000)):
            os.environ["PORT"] = raw
            assert _bounded_int_env("PORT", 8000, 1, 65535) == want
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_task_continue_after_step_limit():
    """A task that runs out of steps ends as 'stopped' (not done) with
    a 'remaining' note — and resume picks it up from the same step
    numbers instead of starting over."""
    from backend.app.config import settings
    old_max = settings.max_steps
    settings.max_steps = 3
    calls = {"n": 0}
    seen_messages = []

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        seen_messages.append(list(messages))
        if calls["n"] <= 3:
            return ('{"thought": "step %d", "action": "files_write", '
                    '"args": {"path": "continue/x.txt", "content": "x"}}'
                    % calls["n"])
        return ('{"thought": "all done now", "action": "finish", '
                '"answer": "Continued and finished."}')

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        task_id = agent.task_store.create("continue test task")
        agent.run_task(task_id, "continue test task")
        task = agent.task_store.get(task_id)
        assert task["status"] == "stopped", task
        assert task.get("remaining"), task
        assert "resume" in (task["result"] or "").lower(), task
        assert len(task["steps"]) == 3, task
        # Resume: the brain is fed the earlier steps in its messages...
        agent.resume_task(task_id)
        task = agent.task_store.get(task_id)
        assert task["status"] == "done", task
        assert task["result"] == "Continued and finished.", task
        assert len(task["steps"]) == 4, task
        assert [s["n"] for s in task["steps"]] == [1, 2, 3, 4], task
        # ...and the resumed run really saw the first run's work.
        resumed_msgs = seen_messages[3]
        assert any("Observation:" in str(m.get("content", ""))
                   for m in resumed_msgs), resumed_msgs
    finally:
        brain.chat_stream = original
        settings.max_steps = old_max


def test_task_resume_endpoint():
    """POST /tasks/{id}/resume: a stopped task runs again from where
    it stopped; unknown id 404s; a running or finished task gets a
    clean 400 instead of a second run."""
    from backend.app.config import settings
    old_max = settings.max_steps
    settings.max_steps = 2
    calls = {"n": 0}

    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        if calls["n"] <= 2:
            return ('{"thought": "t", "action": "files_write", '
                    '"args": {"path": "resume-ep/x.txt", "content": "x"}}')
        return '{"thought": "t", "action": "finish", "answer": "resumed done"}'

    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    client = _client()
    try:
        resp = client.post("/chat", json={"message": "resume endpoint task"})
        assert resp.status_code == 200, resp.text
        task_id = resp.json()["task_id"]
        # Wait until the task stops at the step limit.
        task = None
        for _ in range(50):
            task = client.get(f"/tasks/{task_id}").json()
            if task["status"] == "stopped":
                break
            time.sleep(0.2)
        assert task is not None and task["status"] == "stopped", task
        assert task.get("remaining"), task
        # Resume it — and a second resume while it runs is a 400.
        resp = client.post(f"/tasks/{task_id}/resume")
        assert resp.status_code == 200, resp.text
        assert client.post(f"/tasks/{task_id}/resume").status_code == 400
        # Wait for the resumed run to finish.
        task = None
        for _ in range(50):
            task = client.get(f"/tasks/{task_id}").json()
            if task["status"] in ("done", "error"):
                break
            time.sleep(0.2)
        assert task is not None and task["status"] == "done", task
        assert task["result"] == "resumed done", task
        # Unknown id 404s; resuming a finished task is a clean 400.
        assert client.post("/tasks/nope123/resume").status_code == 404
        assert client.post(f"/tasks/{task_id}/resume").status_code == 400
    finally:
        brain.chat_stream = original
        settings.max_steps = old_max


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
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"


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
            key = query.get("key", [""])[0]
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
    live card + lightbox in index.html, updateBrowserLive in app.js,
    styles in style.css, and the Flutter step card shows the shot."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="browserLive"', 'id="browserLiveImg"', 'id="shotLightbox"'):
        assert want in html, f"index.html missing {want}"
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
    records mouse/keyboard calls, no real browser needed."""

    def __init__(self):
        self.calls = []
        self.mouse = _FakeMouse(self.calls)
        self.keyboard = _FakeKeyboard(self.calls)
        self.url = "https://example.com/login"

    def title(self):
        return "Example Login"

    def wait_for_timeout(self, ms):
        pass

    def screenshot(self, path=None):
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\nfake")


def test_browser_control_state():
    """Take control / give back flips the flag, and live_state() has the
    panel's shape (open/url/title/user_controlled) with no browser open."""
    from backend.app.tools import browser_tool

    session = browser_tool.BrowserSession()
    assert session.is_user_controlled() is False
    state = session.live_state()
    assert set(state) == {"open", "url", "title", "user_controlled"}, state
    assert state["open"] is False and state["url"] == "" and state["title"] == ""
    assert state["user_controlled"] is False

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
        assert set(state) == {"open", "url", "title", "user_controlled"}, state
        assert state["user_controlled"] is False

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

        # Panel input is bounded to the 1280x800 viewport and sane
        # text/key/scroll sizes; invalid input never reaches the page.
        for bad in ({"type": "click", "x": 1281, "y": 20},
                    {"type": "click", "x": 10, "y": -1},
                    {"type": "type", "text": "x" * 2001},
                    {"type": "key", "key": "K" * 65},
                    {"type": "scroll", "dy": 5001}):
            resp = client.post("/browser/input", json=bad)
            assert resp.status_code == 400, (bad, resp.text)
    finally:
        browser_tool.browser_close()


def test_pwa_browser_panel_wiring():
    """The interactive panel is wired into the shipped PWA + Flutter
    app: URL bar, Take control button and typing row in index.html,
    state/control/input calls in app.js, control glow in style.css,
    and the Flutter panel with the same endpoints."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="browserLiveUrl"', 'id="browserLiveStatus"',
                 'id="browserControlBtn"', 'id="browserTypeRow"',
                 "Take control"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("/browser/state", "/browser/control", "/browser/input",
                 "Give back to Linda", "You have control"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".browser-live.controlled" in css, "style.css missing control glow"
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart")
    )
    for want in ("BrowserState", "browserControl", "browserInput",
                 "Take control", "Give back to Linda"):
        assert want in dart, f"Flutter missing {want}"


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
    /browser/stop call + lightbox open in app.js, the service-worker
    cache bumped to v24, and the same three buttons + browserStop()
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
    for want in (".btn-open", ".btn-stop-task"):
        assert want in css, f"style.css missing {want}"
    sw = (static / "sw.js").read_text()
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"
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
    rendering unhide it only for error replies; the click calls
    sendMessage(lastUserText) and is blocked while a task runs.
    History restore also seeds lastUserText so retry works after a
    reload."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("attachRetryButton", "lastUserText",
                 "sendMessage(lastUserText)", ".retry-btn",
                 'task.status === "error"'):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".retry-btn" in css, "style.css missing .retry-btn"


def test_pwa_resume_wiring():
    """A stopped agent reply carries a resume button (PWA) that
    continues the task from where it stopped: addBubble attaches it
    (hidden) on agent messages; finishTaskUI unhides it only for
    stopped replies and stores the task id on it; the click posts to
    /tasks/{id}/resume and re-points polling at the same bubble."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("attachResumeButton", ".resume-btn",
                 "/resume\", { method: \"POST\" }",
                 'task.status === "stopped"',
                 "resumeBtn.dataset.taskId"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".resume-btn" in css, "style.css missing .resume-btn"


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
    403 and no send; no app secret configured -> accepted (with a
    warning, like the real server behaves). Brain + send are stubbed —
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

        # No app secret configured -> accepted (warning only).
        settings.whatsapp_app_secret = ""
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["id"] = \
            "wamid.e2e2"
        raw2 = _json.dumps(payload).encode()
        resp = client.post("/webhook/whatsapp", content=raw2, headers={
            "Content-Type": "application/json",
        })
        assert resp.status_code == 200, resp.text
        assert len(sent) == 2, sent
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

        # Pending now lists only the optional app_secret (still missing).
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
            sender = q[5:].strip().lower()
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

    # resolve: bogus id falls back to most recent; valid id passes through.
    assert mem.resolve_conversation(999999) == b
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
    assert client.patch(f"/conversations/{cid}",
                        json={"title": "   "}).status_code == 400
    assert client.patch(f"/conversations/{cid}",
                        json={"title": "x" * 81}).status_code == 400
    assert client.get("/conversations/search",
                      params={"q": "x" * 201}).status_code == 400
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

    # PWA wiring.
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("renameConversation", "chat-rename-btn", '"PATCH"',
                 "Rename chat:"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".chat-rename-btn" in css, "style.css missing .chat-rename-btn"


def test_pwa_browser_screenshot_download():
    """The browser panel's "Save screenshot" button downloads the
    frame on screen as a PNG (PWA): the button sits in the panel
    controls, the click handler saves liveShotObjectUrl with a
    timestamped .png name (no extra server call), and the controls
    row wraps so four buttons fit a phone."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    assert 'id="browserShotBtn"' in html, "index.html missing browserShotBtn"
    assert "Save screenshot" in html, "index.html missing Save screenshot label"
    js = (static / "app.js").read_text()
    for want in ("browserShotBtn", "liveShotObjectUrl",
                 'a.download = "linda-browser-"', '".png"'):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".btn-shot" in css, "style.css missing .btn-shot"
    assert "flex-wrap: wrap" in css, "style.css controls row does not wrap"


def test_pwa_header_logo():
    """The header shows the real app icon, not a plain letter (PWA +
    Flutter): index.html uses an <img class="logo"> pointing at
    /icons/icon-192.png (the plain "L" div is gone), the .logo CSS
    fits an image (object-fit), Flutter's LindaLogo renders
    assets/icon.png, and the service-worker cache is v30 so installed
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
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"
    dart = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "Image.asset(" in dart and "'assets/icon.png'" in dart, \
        "Flutter LindaLogo does not use the app icon asset"
    pubspec = (ROOT / "mobile_app" / "pubspec.yaml").read_text()
    assert "assets/icon.png" in pubspec, "pubspec missing icon asset"


def test_premium_header():
    """Premium header + polish (approved mockup): the PWA header has a
    "Gemini • Online" subtitle under the name and a green "● Ready"
    pill while the server answers; the user bubble is a rich blue
    gradient with white text; the composer input is 28px round with a
    48px gradient send button; the browser panel is a larger 18px
    card. Flutter mirrors it: AppBar subtitle + Ready pill, matching
    light-emerald user/agent bubbles and readable dark user text."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="brandSub"', "Gemini • Online", 'id="statusPill"'):
        assert want in html, f"index.html missing premium header {want!r}"
    js = (static / "app.js").read_text()
    assert '● Ready' in js and 'brandSub' in js, \
        "app.js does not set the Ready pill / subtitle"
    css = (static / "style.css").read_text()
    for want in (".brand-sub", ".pill-on { color: #065f46; background: #d1fae5",
                 "--user-bubble: linear-gradient(135deg, #bfe8d2",
                 "--agent-bubble: linear-gradient(135deg, #f2fbf5",
                 ".msg.user .bubble {\n  background: var(--user-bubble);\n  color: var(--text);",
                 ".bubble b, .bubble strong { color: inherit; }",
                 "border-radius: 28px", "width: 48px; height: 48px"):
        assert want in css, f"style.css missing premium {want!r}"
    dart_main = (ROOT / "mobile_app" / "lib" / "main.dart").read_text()
    assert "• Online" in dart_main and "_providerLabel" in dart_main \
        and "● Ready" in dart_main, \
        "Flutter AppBar missing subtitle / Ready pill"
    theme = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "0xFFBFE8D2" in theme and "0xFFF2FBF5" in theme, \
        "Flutter bubbles are not the matching emerald pair"
    chat = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart").read_text()
    assert "isUser" in chat and "LindaTheme.textFor(context)" in chat, \
        "Flutter user bubble text is not readable theme text"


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
    for want in ('id="connectionsList"', "Connections"):
        assert want in html, f"index.html missing Connections {want!r}"
    js = (static / "app.js").read_text()
    for want in ("loadConnections", '"/connections"', "renderSecureCard"):
        assert want in js, f"app.js missing Connections wiring {want!r}"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "getConnections" in api and "ConnectionStatus" in api, \
        "Flutter api.dart missing getConnections"
    settings = (ROOT / "mobile_app" / "lib" / "screens" / "settings_screen.dart").read_text()
    assert "_section('Connections')" in settings and "_connectionRow" in settings, \
        "Flutter Settings missing the Connections section"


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
    # Export chat: appbar button downloads the transcript as plain
    # text ("You (HH:MM): ..." lines), reusing the same /chat/history
    # endpoint (PWA only).
    html = (static / "index.html").read_text()
    assert 'id="exportChatBtn"' in html, "index.html missing export button"
    for want in ("exportChat", "text/plain", ".txt"):
        assert want in js, f"app.js missing {want}"
    dart_api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    assert "getChatHistory" in dart_api, "api.dart missing getChatHistory"
    assert "ChatHistoryMessage" in dart_api
    dart_chat = (ROOT / "mobile_app" / "lib" / "screens"
                 / "chat_screen.dart").read_text()
    assert "_loadChatHistory" in dart_chat
    assert "getChatHistory" in dart_chat


def test_pwa_chat_history_renders():
    """Seeded chat messages render in the PWA below the welcome
    bubble (Playwright, live server) — this is what the desktop icon
    opens: the same chat, back again."""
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

    mem.log_message("user", "render-probe-user-msg")
    mem.log_message("agent", "render-probe-agent-reply")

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
                # History loads async (conversations -> history); wait
                # for the seeded message instead of a fixed sleep.
                page.locator("#messages").get_by_text(
                    "render-probe-user-msg").wait_for(timeout=15000)
                # The health modal auto-pops when a check fails (VM: fake key).
                if page.locator("#healthModal:not(.hidden)").count():
                    page.locator("#healthClose").click()
                    page.wait_for_timeout(300)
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
    """Pin a side chat over HTTP: POST /conversations/{id}/pin sets
    the flag, pinned chats sort first in the list and in search, the
    flag is a real bool per row, unpinning drops it back, and an
    unknown id -> 404. Pinning is memory-level too
    (set_conversation_pinned returns False for an unknown id)."""
    from backend.app import memory as mem

    client = _client()
    a = client.post("/conversations").json()["id"]
    b = client.post("/conversations").json()["id"]
    try:
        # Memory level: unknown id -> False.
        assert mem.set_conversation_pinned(999999, True) is False
        assert mem.set_conversation_pinned(a, True) is True

        # B was created last (most recently active) — pinning A puts
        # A first even though B is newer, and both rows carry a bool.
        convs = client.get("/conversations").json()["conversations"]
        ids = [c["id"] for c in convs]
        assert ids.index(a) < ids.index(b), ids
        by_id = {c["id"]: c for c in convs}
        assert by_id[a]["pinned"] is True, by_id[a]
        assert by_id[b]["pinned"] is False, by_id[b]

        # Search honours the same pinned-first order.
        convs = client.get("/conversations/search",
                           params={"q": ""}).json()["conversations"]
        ids = [c["id"] for c in convs]
        assert ids.index(a) < ids.index(b), ids

        # HTTP round-trip: pin B, unpin A, then only B is pinned.
        resp = client.post(f"/conversations/{b}/pin",
                           json={"pinned": True})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"pinned": True}, resp.text
        resp = client.post(f"/conversations/{a}/pin",
                           json={"pinned": False})
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"pinned": False}, resp.text
        convs = client.get("/conversations").json()["conversations"]
        ids = [c["id"] for c in convs]
        assert ids.index(b) < ids.index(a), ids
        by_id = {c["id"]: c for c in convs}
        assert by_id[b]["pinned"] is True and by_id[a]["pinned"] is False

        # Unknown id -> 404.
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
        assert client.post(f"/conversations/{cid}/truncate",
                           json={"keep": 201}).status_code == 400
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

        # A renamed binary / invalid UTF-8 / empty file is not a text upload.
        for name, payload in (("binary.txt", b"hello\x00world"),
                              ("broken.txt", b"\xff\xfehello"),
                              ("empty.txt", b"")):
            resp = client.post("/chat/upload", files={
                "file": (name, payload, "text/plain")})
            assert resp.status_code == 400, (name, resp.text)
            assert not (uploads / name).exists(), name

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
    for want in ("--bg-gradient", "--user-bubble", "--agent-bubble",
                 "#03130e", "#appbar", "#composer", ".modal-card",
                 ".chat-item"):
        assert want in css.split('[data-theme="dark"]', 1)[1], \
            f"dark theme missing override for {want}"


def test_pwa_accessibility_wiring():
    """PWA accessibility: live regions for chat/status/toast, labels on
    unlabelled inputs, and modal focus moves in on open and back to
    the opener on close (Chats included in Escape/backdrop handling)."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ('id="messages" role="log" aria-live="polite"',
                 'id="toast" class="toast hidden" role="status"',
                 'aria-label="Message Linda"',
                 'aria-label="Search chats"',
                 'aria-label="Fact name"',
                 'aria-label="Fact value"'):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("lastFocusedBeforeModal", "first.focus()",
                 "lastFocusedBeforeModal.focus()",
                 "closeModal(chatsModal)"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert "button:focus-visible" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "content-visibility: auto" in css
    theme = (ROOT / "mobile_app" / "lib" / "theme.dart").read_text()
    assert "blurRadius: 60" not in theme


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


def test_pwa_pinned_chats():
    """Pinned chats (PWA): a pin/unpin button on every row in the
    chats modal, pinned rows marked and sorted first, wired to
    POST /conversations/{id}/pin {"pinned": bool} with a toast on
    failure."""
    static = ROOT / "backend" / "static"
    js = (static / "app.js").read_text()
    for want in ("PIN_SVG", "chat-pin-btn", "togglePinConversation",
                 '/pin', '"pinned"', "pinned ? 1 : 0"):
        assert want in js, f"app.js missing {want}"
    assert "Couldn't pin the chat" in js, "no graceful pin failure"
    css = (static / "style.css").read_text()
    for want in (".chat-pin-btn", ".chat-item.pinned"):
        assert want in css, f"style.css missing {want}"
    # The endpoint itself honours the contract.
    client = _client()
    resp = client.post("/conversations/999999/pin", json={"pinned": True})
    assert resp.status_code in (200, 404), resp.text  # 404 = no such chat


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
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"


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
    # Nested field types are validated too — a hand-edited backup must
    # fail cleanly instead of crashing halfway through the restore.
    import copy
    for mutate in (
            lambda b: b["conversations"][0]["messages"].append(
                {"role": "user", "text": {"bad": "type"}}),
            lambda b: b["memories"].append(
                {"key": "bad-fact", "value": ["not", "text"]}),
            lambda b: b["tasks"].append(
                {"id": "bad-task", "status": ["done"]}),
            lambda b: b["conversations"].append(
                dict(b["conversations"][0]))):
        damaged = copy.deepcopy(backup)
        mutate(damaged)
        resp = client.post("/backup/restore", json={"backup": damaged})
        assert resp.status_code == 400, resp.text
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


def test_browser_bookmarks():
    """Browser bookmarks: save (same URL twice updates the title,
    never duplicates), list newest first, delete, 404 on unknown id,
    and a URL with spaces is rejected. The store lives in SQLite,
    not in a committed file."""
    client = _client()
    resp = client.post("/browser/bookmarks", json={
        "url": "https://example.com/kaggle", "title": "Kaggle"})
    assert resp.status_code == 200, resp.text
    bid = resp.json()["id"]
    assert resp.json()["title"] == "Kaggle", resp.text
    resp = client.post("/browser/bookmarks", json={
        "url": "https://example.com/kaggle", "title": "Kaggle again"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == bid, "same URL made a duplicate bookmark"
    assert resp.json()["title"] == "Kaggle again", resp.text
    resp = client.get("/browser/bookmarks")
    assert resp.status_code == 200, resp.text
    mine = [b for b in resp.json()["bookmarks"] if b["id"] == bid]
    assert len(mine) == 1, resp.json()["bookmarks"]
    assert client.post("/browser/bookmarks", json={
        "url": "not a url"}).status_code == 400
    resp = client.delete(f"/browser/bookmarks/{bid}")
    assert resp.status_code == 200, resp.text
    assert client.delete(f"/browser/bookmarks/{bid}").status_code == 404
    resp = client.get("/browser/bookmarks")
    assert bid not in [b["id"] for b in resp.json()["bookmarks"]]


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
    old handler cached GET /browser/bookmarks at first load, so after
    adding a bookmark and reloading, the list still showed empty."""
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"
    for want in ("isShell", "SHELL_FILES.indexOf(url.pathname)",
                 "event.respondWith(fetch(event.request))"):
        assert want in sw, f"sw.js missing {want}"
    assert "cache.put(event.request" not in sw, \
        "sw.js still caches arbitrary GET responses at runtime"
    assert 'url.pathname === "/health/detailed"' not in sw, \
        "sw.js still has the old per-path API allowlist"


def test_pwa_backup():
    """Backup & restore (PWA, Settings): an Export button downloads
    the backup as JSON (GET /backup/export), a Restore button reads a
    .json file and POSTs it to /backup/restore (merge, or replace with
    an explicit double confirm). The service-worker cache is v30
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
    assert "linda-shell-v34" in sw, "service worker cache not bumped to v34"


def test_pwa_in_chat_search():
    """In-chat search (PWA): a Search button in the app bar opens a
    find bar (input + match count + prev/next + close); matches are
    wrapped in <mark class="find-hit"> (current one stronger), Enter
    jumps to the next match, Shift+Enter back, Esc closes and unwraps.
    Flutter has the same: a Search chip, a find bar, RichText
    highlights and scroll-to-match."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ("findBtn", "findBar", "findInput", "findCount",
                 "findPrev", "findNext", "findClose"):
        assert want in html, f"index.html missing {want}"
    js = (static / "app.js").read_text()
    for want in ("runFind", "stepFind", "openFind", "closeFind",
                 "find-hit", "find-current", "mark",
                 "scrollIntoView"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    for want in (".find-bar", "mark.find-hit", ".find-current"):
        assert want in css, f"style.css missing {want}"
    dart = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart"
            ).read_text()
    for want in ("_runFind", "_stepFind", "_findMatches",
                 "_highlightSpans", "RichText", "ensureVisible"):
        assert want in dart, f"chat_screen.dart missing {want}"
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
    """Welcome tour (PWA + Flutter): four short steps (chat, browser
    panel, connections, settings) in a modal — shown once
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


def test_pwa_browser_bookmarks():
    """Browser bookmarks (PWA + Flutter): a Bookmark button in the
    browser panel saves the open page; the list below reopens it in
    the agent browser (POST /browser/open) or deletes it. Flutter has
    the same button + list in its browser panel."""
    static = ROOT / "backend" / "static"
    html = (static / "index.html").read_text()
    for want in ("browserBookmarkBtn", "bookmarksList"):
        assert want in html, f"index.html missing {want}"
    # The list must live OUTSIDE #browserLive (which is hidden until
    # Linda opens a browser) — otherwise saved pages are invisible
    # and unclickable most of the time.
    assert "Saved pages live OUTSIDE the browser panel" in html, \
        "bookmarksList is back inside the hidden browser panel"
    js = (static / "app.js").read_text()
    for want in ("loadBookmarks", "renderBookmarks", "openBookmark",
                 "deleteBookmark", "/browser/bookmarks", "/browser/open"):
        assert want in js, f"app.js missing {want}"
    css = (static / "style.css").read_text()
    assert ".bookmarks-list" in css, "style.css missing .bookmarks-list"
    assert ".btn-bookmark" in css, "style.css missing .btn-bookmark"
    api = (ROOT / "mobile_app" / "lib" / "api.dart").read_text()
    for want in ("class Bookmark", "getBookmarks", "saveBookmark",
                 "deleteBookmark", "openBrowserUrl"):
        assert want in api, f"api.dart missing {want}"
    dart = (ROOT / "mobile_app" / "lib" / "screens" / "chat_screen.dart"
            ).read_text()
    for want in ("_saveBookmark", "_openBookmark", "_deleteBookmark",
                 "Saved pages"):
        assert want in dart, f"chat_screen.dart missing {want}"



def test_bugfix_data_safety():
    """Regression: workspace root cannot be deleted; current-chat
    fallback ignores pin order; DB init creates its folder and is
    safe under concurrent migration; duplicate backup facts/tasks are
    rejected and repeated restored titles stay unique; binary stdout
    from run_python is reported instead of crashing."""
    from backend.app import memory as mem
    from backend.app.tools import code_run, files_tool

    try:
        files_tool.files_delete(".")
    except ValueError as e:
        assert "workspace folder itself" in str(e)
    else:
        raise AssertionError("files_delete deleted/refused not workspace root")
    assert (TMP / "workspace").is_dir()

    files_tool.files_write(
        "binary_stdout.py",
        "import sys; sys.stdout.buffer.write(b'\\xff\\xfe')\n")
    try:
        out = code_run.run_python("binary_stdout.py", timeout="bad")
        assert "Exit code: 0" in out, out
    finally:
        files_tool.files_delete("binary_stdout.py")

    old = mem.create_conversation("pinned old")
    recent = mem.create_conversation("recent")
    try:
        mem.set_conversation_pinned(old, True)
        mem.log_message("user", "newest activity", conversation_id=recent)
        assert mem.resolve_conversation(None) == recent
    finally:
        mem.delete_conversation(old)
        mem.delete_conversation(recent)

    original = mem.DB_PATH
    try:
        mem.DB_PATH = TMP / "missing-parent" / "fresh.db"
        mem.init_db()
        assert mem.DB_PATH.is_file()

        legacy = TMP / "legacy-concurrent.db"
        legacy.unlink(missing_ok=True)
        import sqlite3
        conn = sqlite3.connect(legacy)
        conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY, "
                     "title TEXT, created_at TEXT, updated_at TEXT)")
        conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, "
                     "role TEXT, text TEXT, created_at TEXT)")
        conn.commit(); conn.close()
        mem.DB_PATH = legacy
        errors = []
        def init_many():
            try:
                mem.init_db()
            except Exception as e:  # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=init_many) for _ in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()
        assert not errors, errors

        mem.DB_PATH = TMP / "backup-duplicates.db"
        mem.DB_PATH.unlink(missing_ok=True)
        base = {"app": "linda", "version": 1, "conversations": [],
                "memories": [], "tasks": []}
        for bad in (
                dict(base, memories=[{"key": "k", "value": "1"},
                                     {"key": "k", "value": "2"}]),
                dict(base, tasks=[{"id": "same"}, {"id": "same"}])):
            try:
                mem.restore_data(bad, "merge")
            except ValueError:
                pass
            else:
                raise AssertionError("duplicate backup records accepted")
        backup = dict(base, conversations=[
            {"id": i, "title": "A", "messages": []} for i in (1, 2, 3)])
        counts = mem.restore_data(backup, "merge")
        assert counts["conversations"] == 3, counts
        titles = sorted(c["title"] for c in mem.list_conversations())
        assert set(titles) == {"A", "A (restored)", "A (restored 2)"}, titles
    finally:
        mem.DB_PATH = original


def test_bugfix_agent_reliability():
    """Regression: attached OTP forms are masked; JSON with braces in
    strings parses; malformed action/args never dispatch a tool;
    task snapshots are isolated; duplicate terminal calls do not
    duplicate transcript messages; first approval decision wins."""
    from backend.app.agent import TaskStore, extract_json, redact_otp_text
    for text in ("OTP482916", "code482916", "verification 482916",
                 "verification code482916"):
        assert "482916" not in redact_otp_text(text), text
    assert redact_otp_text("order 1234 shipped") == "order 1234 shipped"
    parsed = extract_json(
        'Here: {"thought":"use} brace","action":"finish",'
        '"answer":"ok"} done')
    assert parsed["answer"] == "ok", parsed

    script = [
        '{"thought":"bad","action":["finish"],"answer":"no"}',
        '{"thought":"bad","action":"files_list","args":[]}',
        '{"thought":"done","action":"finish","answer":"ok"}',
    ]
    calls = {"n": 0}
    def stub_chat(messages, temperature=0.2, timeout=180):
        calls["n"] += 1
        return script[min(calls["n"] - 1, len(script) - 1)]
    original = brain.chat_stream
    brain.chat_stream = _as_stream(stub_chat)
    try:
        tid = agent.task_store.create("malformed model output")
        agent.run_task(tid, "malformed model output")
        task = agent.task_store.get(tid)
        assert task["status"] == "done" and task["result"] == "ok", task
        assert [s["action"] for s in task["steps"]] == ["finish"], task
    finally:
        brain.chat_stream = original

    store = TaskStore()
    cid = memory.create_conversation("terminal once")
    try:
        tid = store.create("once", conversation_id=cid)
        store.add_step(tid, {"n": 1, "action": "files_list",
                             "args": {"path": "."}, "result": "x"})
        snap = store.get(tid)
        snap["steps"][0]["args"]["path"] = "mutated"
        snap["steps"].append({"action": "fake"})
        fresh = store.get(tid)
        assert len(fresh["steps"]) == 1
        assert fresh["steps"][0]["args"]["path"] == "."
        store.finish(tid, result="first")
        store.finish(tid, result="second")
        store.stop(tid, "third")
        texts = [m["text"] for m in memory.recent_messages(cid)]
        assert texts == ["first"], texts
    finally:
        memory.delete_conversation(cid)

    from backend.app.approvals import ApprovalManager
    manager = ApprovalManager(mode="ask")
    result = {}
    thread = threading.Thread(
        target=lambda: result.setdefault(
            "allowed", manager.request("t1", "github_push", "push")))
    thread.start()
    pending = None
    for _ in range(100):
        pending = manager.pending_for_task("t1")
        if pending:
            break
        time.sleep(0.01)
    assert pending, "approval never became pending"
    assert manager.decide(pending["id"], True) is True
    assert manager.decide(pending["id"], False) is False
    assert manager.cancel_for_task("t1") == 0
    thread.join(timeout=2)
    assert result["allowed"] is True, result


def test_bugfix_messaging_reliability():
    """Regression: malformed webhook nesting is skipped, message
    dedupe is scoped by platform (with legacy migration), and
    non-string credential values are rejected instead of saved."""
    from backend.app.messaging import instagram, store as msg_store, whatsapp
    assert whatsapp.parse_webhook({"entry": ["bad"]}) == []
    assert whatsapp.parse_webhook({"entry": [{"changes": [
        {"value": {"messaging_product": "whatsapp",
                   "messages": ["bad"]}}]}]}) == []
    assert instagram.parse_webhook({"entry": [{"messaging": ["bad"]}]}) == []
    assert instagram.parse_webhook({"entry": [{"messaging": [{
        "sender": "bad", "message": {"mid": "1", "text": "hi"}}]}]}) == []

    original = msg_store.DB_PATH
    try:
        legacy = TMP / "msg-seen-legacy.db"
        legacy.unlink(missing_ok=True)
        import sqlite3
        conn = sqlite3.connect(legacy)
        conn.execute("CREATE TABLE msg_seen (message_id TEXT PRIMARY KEY, "
                     "platform TEXT NOT NULL, received_at TEXT NOT NULL)")
        conn.execute("INSERT INTO msg_seen VALUES('same','whatsapp','now')")
        conn.commit(); conn.close()
        msg_store.DB_PATH = legacy
        assert msg_store.mark_message_seen("whatsapp", "same") is False
        assert msg_store.mark_message_seen("instagram", "same") is True
        assert msg_store.mark_message_seen("instagram", "same") is False
    finally:
        msg_store.DB_PATH = original

    resp = _client().post("/messaging/credentials", json={
        "platform": "whatsapp", "values": {"token": ["abcdefghij"]}})
    assert resp.status_code == 400, resp.text



def test_bugfix_client_reliability_wiring():
    """Client race guards: PWA send-in-flight + stale poll/history
    protection and terminal poll errors; service worker ignores query
    strings for shell files; Flutter single-flight polling, terminal
    poll errors, draft/history guards, credential-card keys, secure
    storage fallback, non-JSON API errors, and Settings key/save fixes."""
    js = (ROOT / "backend" / "static" / "app.js").read_text()
    for want in ("sendInFlight", "historyLoadSeq", "settingsLoadSeq", "currentTaskId !== taskId",
                 "res.status === 404", "seq !== historyLoadSeq"):
        assert want in js, f"app.js missing {want}"
    sw = (ROOT / "backend" / "static" / "sw.js").read_text()
    assert "ignoreSearch: true" in sw
    dart = "".join(
        p.read_text() for p in (ROOT / "mobile_app" / "lib").rglob("*.dart"))
    for want in ("_pollInFlight", "_statePollInFlight",
                 "_frameFetchInFlight", "_suppressDraftSave",
                 "_historyLoadSeq", "ValueKey('credential-${p.platform}')",
                 "preserveKey: true", "refreshToken", "_speechGeneration",
                 "_listenStarting", "_stepsNotifier",
                 "_conversationsNotifier", "on FormatException",
                 "Corrupt/unavailable secure storage"):
        assert want in dart, f"Flutter missing {want}"



def test_bugfix_tool_boundaries():
    """Regression: Gmail OTP extraction ignores longer digit runs;
    Kaggle download paths cannot escape the workspace; provider-key
    health cache is invalidated when the key changes."""
    from backend.app.gmail.otp import extract_otp
    assert extract_otp("Your OTP is 123456789") is None
    assert extract_otp("123456789 is your OTP") is None
    assert extract_otp("OTP 2026, code 482916") == "482916"

    from backend.app.tools import kaggle_tool
    for fn, args in (
            (kaggle_tool.kaggle_download_competition, ("comp", "../outside")),
            (kaggle_tool.kaggle_download_dataset, ("owner/data", "../../outside"))):
        try:
            fn(*args)
        except ValueError as e:
            assert "inside the workspace" in str(e)
        else:
            raise AssertionError("Kaggle download escaped workspace")

    from backend.app import health
    from backend.app.config import settings
    calls = []
    original_test = brain.test_provider
    original_key = settings.gemini_api_key
    original_cache = dict(health._PROVIDER_KEY_CACHE)
    def fake_test(provider, timeout=5):
        calls.append(settings.gemini_api_key)
        return (settings.gemini_api_key.endswith("good"), "checked")
    brain.test_provider = fake_test
    try:
        health._PROVIDER_KEY_CACHE.update(
            {"at": 0.0, "provider": None, "fingerprint": None, "result": None})
        settings.gemini_api_key = "fake-key-bad"
        assert health.check_provider_key()["status"] == "fail"
        settings.gemini_api_key = "fake-key-good"
        assert health.check_provider_key()["status"] == "ok"
        assert calls == ["fake-key-bad", "fake-key-good"], calls
    finally:
        brain.test_provider = original_test
        settings.gemini_api_key = original_key
        health._PROVIDER_KEY_CACHE.clear()
        health._PROVIDER_KEY_CACHE.update(original_cache)



def test_bugfix_second_pass_boundaries():
    """Regression: OTPs do not persist through steps/results/memory/
    backup; uploads cannot follow symlinks; oversized ids and slash
    memory keys fail cleanly; restored running tasks become stopped;
    concurrent settings saves do not lose fields."""
    from backend.app.agent import TaskStore
    store = TaskStore()
    tid = store.create("otp boundary")
    store.add_step(tid, {
        "n": 1, "thought": "OTP 482916", "action": "find_otp",
        "args": {"code": "482916"}, "result": "OTP found: 482-916"})
    assert "482916" not in str(store.get(tid))
    assert "482-916" not in str(store.get(tid))
    store.finish(tid, result="482916 bhar diya")
    assert "482916" not in store.get(tid)["result"]

    client = _client()
    resp = client.post("/memory", json={
        "key": "otp-boundary", "value": "otp 482916"})
    assert resp.status_code == 200, resp.text
    assert "482916" not in resp.text
    client.delete("/memory/otp-boundary")
    assert client.post("/memory", json={
        "key": "a/b", "value": "x"}).status_code == 400
    huge = 10**30
    assert client.patch(f"/conversations/{huge}",
                        json={"title": "x"}).status_code == 404
    assert client.delete(f"/browser/bookmarks/{huge}").status_code == 404
    assert client.post("/chat", json={
        "message": "hi", "conversation_id": huge}).status_code == 400

    from backend.app.config import settings
    uploads = settings.workspace_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    link = uploads / "link-boundary.txt"
    outside = TMP / "outside-upload.txt"
    for path in (link, uploads / "link-boundary-1.txt", outside):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    link.symlink_to(outside)
    try:
        resp = client.post("/chat/upload", files={
            "file": ("link-boundary.txt", b"safe", "text/plain")})
        assert resp.status_code == 200, resp.text
        assert resp.json()["name"] == "link-boundary-1.txt", resp.text
        assert not outside.exists()
    finally:
        for path in (link, uploads / "link-boundary-1.txt", outside):
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    backup = {"app": "linda", "version": 1, "conversations": [],
              "memories": [], "tasks": [{
                  "id": "restored-running-boundary", "task": "otp 482916",
                  "result": "482916", "status": "running"}]}
    resp = client.post("/backup/restore", json={"backup": backup})
    assert resp.status_code == 200, resp.text
    rows = [t for t in client.get("/tasks/history").json()["tasks"]
            if t["id"] == "restored-running-boundary"]
    assert rows and rows[0]["status"] == "stopped", rows
    assert "482916" not in str(rows)

    from backend.app.config import save_settings
    def save_many(values):
        for _ in range(20):
            save_settings(values)
    threads = [
        threading.Thread(target=save_many,
                         args=({"approval_mode": "auto"},)),
        threading.Thread(target=save_many,
                         args=({"max_agent_steps": 22},)),
    ]
    for t in threads: t.start()
    for t in threads: t.join()
    assert settings.approval_mode == "auto", settings.approval_mode
    assert settings.max_steps == 22, settings.max_steps
    save_settings({"approval_mode": "auto", "max_agent_steps": 30})

    js = (ROOT / "backend" / "static" / "app.js").read_text()
    for want in ("tokenPromptPromise", "conversationsLoadSeq",
                 "browserFrameInFlight", "approvalInFlight",
                 "e.isComposing"):
        assert want in js, f"app.js missing {want}"


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print(f"Temp dir: {TMP}")
    check("memory", test_memory)
    check("memory_endpoints", test_memory_endpoints)
    check("agent_memory_context", test_agent_memory_context)
    check("pwa_memory_wiring", test_pwa_memory_wiring)
    check("flutter_memory_wiring", test_flutter_memory_wiring)
    check("flutter_resume_wiring", test_flutter_resume_wiring)
    check("approvals_auto", test_approvals_auto)
    check("approvals_ask_approve", test_approvals_ask_approve)
    check("approvals_ask_reject", test_approvals_ask_reject)
    check("files_tool", test_files)
    check("github_local", test_github_local)
    check("agent_loop_stub_brain", test_agent_loop_with_stub_brain)
    check("task_stop", test_task_stop)
    check("max_steps_default_30", test_max_steps_default_30)
    check("config_env_normalisation", test_config_env_normalisation)
    check("task_continue_after_step_limit",
          test_task_continue_after_step_limit)
    check("task_resume_endpoint", test_task_resume_endpoint)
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
    check("pwa_browser_panel_wiring", test_pwa_browser_panel_wiring)
    check("agent_loop_stop_flag", test_agent_loop_stop_flag)
    check("stop_feedback_message", test_stop_feedback_message)
    check("browser_stop_endpoint", test_browser_stop_endpoint)
    check("browser_panel_buttons_wiring", test_browser_panel_buttons_wiring)
    check("pwa_copy_button", test_pwa_copy_button)
    check("pwa_message_timestamps", test_pwa_message_timestamps)
    check("pwa_new_chat_shortcut", test_pwa_new_chat_shortcut)
    check("pwa_retry_button", test_pwa_retry_button)
    check("pwa_resume_wiring", test_pwa_resume_wiring)
    check("kaggle_no_creds", test_kaggle_no_creds)
    check("browser_headless", test_browser_headless)
    check("health_endpoint", test_health_endpoint)
    check("settings_masking", test_settings_masking)
    check("settings_write_and_validate", test_settings_write_and_validate)
    check("settings_test_gemini", test_settings_test_gemini)
    check("api_token_auth", test_api_token_auth)
    check("system_prompt_auto_language", test_system_prompt_auto_language)
    check("agent_verify_prompt", test_agent_verify_prompt)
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
    check("chat_history_store", test_chat_history_store)
    check("chat_history_endpoint", test_chat_history_endpoint)
    check("chat_history_redaction", test_chat_history_redaction)
    check("conversations_store", test_conversations_store)
    check("conversations_migration", test_conversations_migration)
    check("conversations_endpoint", test_conversations_endpoint)
    check("conversations_search", test_conversations_search)
    check("conversations_rename", test_conversations_rename)
    check("pwa_browser_screenshot_download",
          test_pwa_browser_screenshot_download)
    check("pwa_header_logo", test_pwa_header_logo)
    check("premium_header", test_premium_header)
    check("connections_endpoint", test_connections_endpoint)
    check("desktop_launcher", test_desktop_launcher)
    check("chat_history_ui_wiring", test_chat_history_ui_wiring)
    check("pwa_chat_history_renders", test_pwa_chat_history_renders)
    check("agent_tool_discipline", test_agent_tool_discipline)
    check("agent_plan_preview", test_agent_plan_preview)
    check("conversations_pin", test_conversations_pin)
    check("conversations_pin_migration", test_conversations_pin_migration)
    check("conversations_truncate", test_conversations_truncate)
    check("chat_upload", test_chat_upload)
    check("health_uptime", test_health_uptime)
    check("pwa_dark_mode", test_pwa_dark_mode)
    check("pwa_accessibility_wiring", test_pwa_accessibility_wiring)
    check("pwa_voice_input", test_pwa_voice_input)
    check("pwa_pinned_chats", test_pwa_pinned_chats)
    check("pwa_edit_message", test_pwa_edit_message)
    check("pwa_code_block_copy", test_pwa_code_block_copy)
    check("pwa_draft_autosave", test_pwa_draft_autosave)
    check("pwa_offline_reconnect", test_pwa_offline_reconnect)
    check("pwa_file_upload", test_pwa_file_upload)
    check("pwa_install_splash", test_pwa_install_splash)
    check("pwa_health_panel", test_pwa_health_panel)
    check("backup_export_restore", test_backup_export_restore)
    check("task_history_endpoint", test_task_history_endpoint)
    check("browser_bookmarks", test_browser_bookmarks)
    check("browser_open_validation", test_browser_open_validation)
    check("pwa_backup", test_pwa_backup)
    check("service_worker_never_caches_api",
          test_service_worker_never_caches_api)
    check("pwa_in_chat_search", test_pwa_in_chat_search)
    check("pwa_task_notifications", test_pwa_task_notifications)
    check("pwa_font_size", test_pwa_font_size)
    check("pwa_welcome_tour", test_pwa_welcome_tour)
    check("pwa_task_history", test_pwa_task_history)
    check("pwa_browser_bookmarks", test_pwa_browser_bookmarks)
    check("bugfix_data_safety", test_bugfix_data_safety)
    check("bugfix_agent_reliability", test_bugfix_agent_reliability)
    check("bugfix_messaging_reliability", test_bugfix_messaging_reliability)
    check("bugfix_client_reliability_wiring",
          test_bugfix_client_reliability_wiring)
    check("bugfix_tool_boundaries", test_bugfix_tool_boundaries)
    check("bugfix_second_pass_boundaries",
          test_bugfix_second_pass_boundaries)

    print()
    print(f"PASSED: {len(PASSED)}  FAILED: {len(FAILED)}  SKIPPED: {len(SKIPPED)}")
    if FAILED:
        print("Failed:", ", ".join(FAILED))
        sys.exit(1)
    print("All smoke tests passed.")
