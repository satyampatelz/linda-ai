# Daily backlog — Linda (linda-ai)

Real, small improvements for the daily GitHub activity job. One item per
day: implement it, run the checks, push it, mark it done here with the
commit SHA and date. Keep every change small, tested, and honest — no
filler commits, no whitespace churn.

Rules for the daily job:
- Work only on TEXT files (the snapshot push cannot push binaries). If an
  item needs a binary (icon, video), skip it and pick the next text item.
- If an item adds a NEW text file, add its repo path to
  ~/workspace/linda-ai-push-paths (NUL-delimited) before pushing.
- Run before pushing: compileall (backend, run.py, tests, demos),
  node --check on backend/static/*.js, the smoke suite
  (TMPDIR=~/workspace/tmp ~/.venvs/satyam/bin/python tests/smoke_test.py),
  and flutter analyze if anything under mobile_app/ changed.
- Do NOT bump the version for daily small changes — commits are not
  releases. Only bump (config.py, backend/__init__.py, pubspec.yaml,
  sw.js cache, smoke assertions, README + DELIVERY_NOTES) when the
  change is a real user-facing release.
- Do NOT touch: .env, data/, credentials, or anything outside
  ~/workspace/satyam-ai/ (except the push manifest + sync record).
- If the checks fail, do NOT push. Leave the change uncommitted, note
  the failure here, and report it.
- NEVER backdate commits, NEVER make empty commits.

## Pending (top = next)

12. Dead-code sweep — grep for TODO/FIXME/XXX and unused imports in
    backend/; remove or fix each, one commit.
13. First-run checklist in README — 5-line checklist distilled from
    the first laptop run (Python PATH tick, setup.bat, run.bat,
    Gemini key in Settings, Status panel green — Ollama removed
    3 Dec, do not re-add).
14. Stop button feedback — when the user stops a task, the chat
    should say plainly what stopped and what (if anything) finished.

## Blocked (needs the user's go-ahead — do NOT pick these up alone)

- Friend setup guide (SETUP_FOR_FRIENDS.md) — user said build only
  when he says so (23 Nov 2026).
- New demo video (the current satyam-demo.mp4 is v0.8.1 branding,
  old name) — needs a fresh screen recording + decision on content.
- Any new feature the user has not asked for.

## Done

- 25 Nov 2026 — LICENSE (MIT, author Satyam Patel) + one-line license note in README. Commit e1b65b8dbb26b695740cf3c2f9480010ff5306b1. Checks: compileall OK, node --check OK, smoke 46/46. (First push attempt interrupted by a service restart before approval; verified head unchanged, retried, landed.)
- 25 Nov 2026 — Review fixes (from Linda-ai_Review_0_dp09.md, user-uploaded): README voice line corrected (Chrome speech service, needs Chrome + internet), requirements.txt header version dropped, `seen_message` renamed to `mark_message_seen` (store.py + autoreply.py), Gemini fallback model names verified REAL against Google docs (gemini-3.8-flash, gemini-3.5-flash-lite — reviewer was wrong; verification note added to .env.example). Commit 7d29c8c015f4cf9fa5c17405b81c6260f1b1e337. Checks: compileall OK, node --check OK, smoke 46/46. Review items NOT done here: APK build (user's laptop only — Gradle blocked in VM) and Oracle live test (needs user's Oracle account).
- 25 Nov 2026 — README badges (version, Python 3.12, License MIT, Platform Windows) under the title. Pushed via BROWSER route (GitHub web upload, no approval card — user chose this route to avoid connector Allow cards; GitHub connector has no lasting-Allow option, only Ask/Deny). Commit 6e39670bc1c39711ecaef7c838991e65438774a6. Checks: compileall OK, node --check OK, smoke 46/46. Badges verified visible on repo home.
- 26 Nov 2026 — DESKTOP_GUIDE troubleshooting (from first real laptop run 25 Nov): ERR_CONNECTION_REFUSED = run run.bat first; Ollama "Couldn't connect" = start Ollama + pull qwen2.5:3b; Status panel shows what is missing. Pushed via BROWSER route (GitHub web upload to desktop folder). Commit dca73d46ac3b4c0136f5ecaa6064e2f02dfc23e3. Checks: compileall OK, node --check OK, smoke 46/46. Head verified 6e39670 before push; new bullets verified visible on GitHub file view. (Re-run after 08:53 run was blocked by execution-risk check; user approved proceeding 14:18 IST.)
- 27 Nov 2026 — Status panel shows active brain: /health/detailed reports provider/model + Gemini key state (backend/app/health.py), Status panel renders "Active brain: ..." + Gemini key line at the top (backend/static/app.js). Implemented in main chat 27 Nov; pushed via BROWSER route in 2 commits — health.py c72b46426463870a1f4454617c8e47311def00aa, app.js fba0fd537ba8e16aa709a19803545154b64fa7e2. Checks: compileall OK, node --check OK, smoke 55/55. Head verified 57b857f before push; "Active brain" confirmed absent on remote before upload and visible after. (Evening re-run after 08:53 run was blocked by execution-risk check; user approved "fix karke chala do" 20:31 IST.)
- 28 Nov 2026 — .gitignore audit: verified data/, .env, __pycache__/, *.pyc, .venv/, workspace/ already ignored; added the gaps — .env.* (with !.env.example), credentials.json, *.pem/*.key, SQLite sidecars (*.db-journal/-wal/-shm, *.sqlite, *.sqlite3), Python/test artifacts (*.egg-info/, dist/, build/, .pytest_cache/, .mypy_cache/, .ruff_cache/, htmlcov/, .coverage), logs/, Playwright artifacts (playwright-report/, test-results/), editor backups (*.swp, *~). Pushed via BROWSER route (GitHub web upload to root). Commit 6efb24ef1fc249e0a395dbd8c261647e54df928a. Checks: compileall OK, node --check OK, smoke 59/59. Head verified 2e7eb1a (v0.11.0 push) before upload; remote .gitignore confirmed line-for-line identical to local base before replacing, new content verified visible after.
- 29 Nov 2026 — CONTRIBUTING.md (new file, repo root): local setup (Python 3.12 + Ollama + setup.bat/run.bat), the pre-PR checks (compileall, node --check, smoke suite, flutter analyze), how to propose a change (issue first, small complete PRs, no version bump for small fixes), and the never-commit list (.env, API keys/OTPs, credential files, data//workspace/). Added CONTRIBUTING.md to ~/workspace/linda-ai-push-paths. Pushed via BROWSER route (GitHub web upload to root). Commit d6d6dd95f79cbaf9d9b7fc4dab23bc38a04a81a3. Checks: compileall OK, node --check OK, smoke 59/59 (no mobile_app change, flutter analyze not needed). Head verified 6efb24e before upload; new file verified visible on GitHub (80 lines, 2.97 KB, matches local).
- 30 Nov 2026 — Chat history export (PWA): "Export chat" appbar button (backend/static/index.html, custom download SVG) downloads the open chat as a .md file (backend/static/app.js exportChat() reuses GET /chat/history with conversation_id, Blob text/markdown, filename linda-chat-YYYYMMDD-HHMM.md; empty chat shows a toast instead of downloading). Smoke test_chat_history_ui_wiring now asserts the button + export wiring. Pushed via BROWSER route in 2 commits — app 6499487ce4a45bbcca48921ad99bc9db678b25fe, smoke 2d44847a27704ec98655bf4616d43325d419141f. Checks: compileall OK, node --check OK, smoke 59/59 (no mobile_app change, flutter analyze not needed; no version bump). Head verified d6d6dd9 before push; both commit diffs verified on GitHub after.
- 1 Dec 2026 — Smoke test for the Gemini brain-router path (backlog #7): new test_brain_router_picks_gemini in tests/smoke_test.py — provider=gemini + key set picks Gemini (local stub server) even with Ollama down (closed port), provider=gemini without a key fails cleanly with no HTTP call, provider=ollama picks Ollama; describe() asserted for both. No live API calls. Pushed via BROWSER route (GitHub web upload to tests folder). Commit 5dbf9ffc5075d346dc2e55abb670666d4b4dfae1. Checks: compileall OK, node --check OK, smoke 60/60 (no mobile_app change, flutter analyze not needed; no version bump). Head verified 2d44847a before push; new test confirmed visible on GitHub file view.
- 2 Dec 2026 — ORACLE_GUIDE refresh (backlog #8): verified against current Oracle docs (Always Free A1 = 2 OCPU/12 GB since 15 Jun 2026, idle rule, signup flow) — guide's limits were already current; fixed the stale bits: signup now via oracle.com/cloud/free → signup.oraclecloud.com (email link valid 30 min), card verification-hold note, Canonical Ubuntu 24.04 aarch64, out-of-capacity tips (other availability domain, smaller 1 OCPU/6 GB A1), dropped stale linda-ai-v0.3.zip / linda-v0.3.apk names (now "latest zip/APK"), deploy.sh docker-group re-login note, idle rule corrected (95th percentile is CPU only; memory counts on A1), backup fixed to Docker volumes (linda_data/linda_workspace via compose exec tar + cp, was wrongly scp-ing ~/linda-ai/data), Flutter Settings label matched ("API token (cloud server only)"). Pushed via BROWSER route (GitHub web upload to deploy folder). Commit 3170d107ea707de14e78688721c0f31cdce9b8b9. Checks: compileall OK, node --check OK, smoke 60/60 (docs-only, no mobile_app change, flutter analyze not needed; no version bump). Head verified 5dbf9ffc before push; remote file confirmed identical to local base before replacing, new content verified visible after.
- 3 Dec 2026 — requirements.txt audit (backlog #9): checked every package against actual imports — pillow dropped (nothing imports PIL; icons are pre-generated, smoke test explicitly avoids PIL); six kept (kaggle 2.2.5 imports six in kaggle/models/upload_file.py but does not declare it — verified); openpyxl kept for demos/demo3_browser_excel.py, pyyaml kept for the smoke test's site-profiles.yaml parse; every remaining line now notes why it stays, and version floors refreshed to the smoke-tested versions (fastapi>=0.165, uvicorn>=0.54, httpx>=0.28, python-dotenv>=1.2, playwright>=1.65, kaggle>=2.2, six>=1.17, google-api-python-client>=2.202, google-auth-oauthlib>=1.5). Pushed via BROWSER route (GitHub web upload to root). Commit c11b897996659ed8a0c3298ffba84fce2e7e459e. Checks: compileall OK, node --check OK, smoke 60/60 (no mobile_app change, flutter analyze not needed; no version bump). Head verified 3170d107 before upload; remote requirements.txt confirmed identical to local base before replacing, new content verified visible after.
- 5 Dec 2026 — Mobile app README drift fix (backlog #11): Settings row now "Brain — Google Gemini (API key + model name)" (Ollama removed 3 Dec, README still said Ollama/Gemini); Chat row + code structure now mention the v0.11 browser panel (Open browser / Stop task / Take control); added App facts (package com.linda.agent, version from pubspec.yaml 0.11.0+16, needs Flutter ≥3.38 / Dart ^3.9); api.dart line adds /browser/…; android/app/build.gradle.kts now takes versionCode/versionName from pubspec (flutter.versionCode/flutter.versionName) instead of hardcoded 1 / "0.3.0". Pushed via BROWSER route in 2 commits — README 090e153c1144f86173bc869ae3a52e2864833f2e, gradle 7cb54d677a5ef6b8629b7bb357e5fd1ce909bc3c. Checks: compileall OK, node --check OK, smoke 64/64, flutter analyze clean (APK build itself laptop-only, Gradle blocked in VM; no version bump). Head verified 7964f8f7 before push; remote files confirmed still carrying old text before replacing, new content verified visible after.
- 4 Dec 2026 — Agent plan preview (backlog #10): prompt rule in backend/app/agent.py — for a task needing 3+ steps, the agent puts a short numbered plan (1. ... 2. ... 3. ...) in the thought of its FIRST reply, so the user sees the plan before work starts (UI shows steps live); 1-2 step tasks and direct questions skip it. New smoke test test_agent_plan_preview asserts the rule. Pushed via BROWSER route in 2 commits — agent cd8fd0b0683dadbfc1d77aca74fc4b9f7597b6eb, tests 7964f8f7df97f299a2db70774fba62da879095c4. Checks: compileall OK, node --check OK, smoke 64/64 (no mobile_app change, flutter analyze not needed; no version bump). Head verified 44b74be before push (moved since c11b897 by 3 Dec main-chat pushes — Ollama removal + browser panel buttons; local base matched remote); "Plan preview" confirmed absent on remote before upload and visible after.
