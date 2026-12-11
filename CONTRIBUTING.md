# Contributing to Linda

Linda is a personal AI agent that can run at ₹0 — bring your own
API key (Gemini, Groq or OpenRouter free tiers; Claude/ChatGPT if
you pay for them), FastAPI backend, Playwright browser, Flutter phone
app. Contributions that keep it free, simple, and working on a normal
Windows laptop are welcome.

All project docs and UI text are in English. Chat replies mirror the
user's language at runtime — that is handled by the brain, not by
hard-coding strings.

## Set up locally

1. Install Python 3.12 (tick "Add Python to PATH") and Git.
2. Add your provider's API key in Settings after first start.
   (Ollama was removed on 3 Dec 2026; the brain is now BYOK.)
3. From the project root, run `setup.bat` (Windows) or `setup.sh`
   (Linux/macOS/WSL). This creates `.venv`, installs
   `requirements.txt`, installs Playwright Chromium, and copies
   `.env.example` to `.env` if needed.
4. Start with `run.bat` / `run.sh`, then open http://127.0.0.1:8000
   and check the Status panel — it shows exactly what is missing.

## Run the checks before you propose a change

With the venv active, from the project root:

```bash
# Python syntax / imports
python -m compileall -q backend run.py tests demos

# JavaScript syntax (PWA)
node --check backend/static/app.js
node --check backend/static/sw.js

# Smoke suite (no live services, no real API calls — must be all-pass)
python tests/smoke_test.py

# Flutter app (only if you touched mobile_app/)
cd mobile_app && flutter analyze
```

Do not open a pull request while any check is failing. If a check
fails on a clean checkout, say so in the issue — do not work around
it by deleting tests.

## Propose a change

- Open an issue first for anything larger than a typo: what is
  broken or missing, how to reproduce it, and what you plan to do.
- Keep each change small and complete — one fix or one small
  improvement per pull request.
- Describe what you changed and how you verified it (which checks
  you ran, what you clicked through in the app).
- If you add a new file, make sure it is not already covered by
  `.gitignore` and that it is needed at runtime or for docs.
- Do not bump the version for small fixes. Version bumps
  (`backend/app/config.py`, `backend/__init__.py`,
  `mobile_app/pubspec.yaml`, README)
  are only for real user-facing releases. Exception: the
  service-worker cache name in `backend/static/sw.js` is bumped with
  every shell change (so installed PWAs pick up the new files) even
  when the version stays the same.

## Never commit credentials or runtime data

Never commit any of these — they are in `.gitignore` for a reason:

- `.env` (use `.env.example` for new settings, with empty values)
- API keys, passwords, one-time codes (OTPs), or session cookies
- `credentials.json`, `client_secret.json`, `token.json`,
  `kaggle.json`, `access_token`, `*.pem`, `*.key`
- Anything under `data/` or `workspace/` (chat history, databases,
  browser profiles, downloaded files)

If a secret was ever committed by mistake, rotate it immediately
and say so in the issue — deleting the file in a later commit does
not remove it from history.

## Licence

By contributing you agree your work is released under the MIT
licence in [LICENSE](LICENSE).
