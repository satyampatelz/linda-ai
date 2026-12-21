# Linda — Your Personal AI Agent

![Version](https://img.shields.io/badge/version-0.11.0-blue)
![Python 3.12](https://img.shields.io/badge/Python-3.12-yellow)
![License: MIT](https://img.shields.io/badge/License-MIT-green)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows-lightgrey)

**Linda** is your own autonomous AI agent — like Muse, but fully yours, at **₹0**. Tell it what to do in chat, and it does the work: writes code, pushes to GitHub, researches the web and makes Excel reports, does Kaggle work, manages files.


## What it can do

- **Chat + plan** — describe a task, Linda plans the steps, runs them, and shows a full step log
- **Stop or queue mid-task** — while Linda is working you can tap **Stop** to end the current task, or just send a new message: it queues and starts as soon as the current task ends (API clients can also use `"mode": "replace"` to stop the running task and run the new message next)
- **Longer work, resumable** — up to 30 steps by default (configurable 1–50); if a task stops or runs out of steps, **Resume** continues from the saved steps instead of starting over, and Linda verifies her work before reporting it done
- **Your choice of brain (BYOK)** — bring your own API key: **Gemini, Groq or OpenRouter (free tiers)** or **Claude / ChatGPT (paid, your own credits)**. Pick the provider in Settings, paste your key, done — keys are stored only on your own machine and never shared
- **Streaming replies** — the reply appears as it is generated, like a real chat app, not after a long wait
- **Long-term memory** — tell Linda facts about yourself (*"mera naam Satyam hai, yaad rakh lo"*) and she remembers them in every chat. View, add or delete them anytime in Settings → **"What Linda remembers about you"**
- **Code + GitHub** — writes code, commits, and pushes (with your git credentials; no passwords stored)
- **Browser** — works in Chromium shown live inside the chat: watch it click, type, and read in the browser panel. Bookmark pages you use often
- **Take control** — tap "Take control" on the browser panel to drive the browser yourself (CAPTCHAs, logins); Linda waits, then continues when you give it back
- **Kaggle** — lists competitions and datasets, downloads data, submits
- **Files + code** — reads/writes files, runs Python scripts, fixes errors and retries. Upload a text/code file from chat and Linda reads it
- **Voice** — talk to it and hear replies (mic + speaker, free; in the web app, voice input uses Chrome's speech service, so it needs Chrome + internet)
- **WhatsApp / Instagram auto-reply** — answers DMs on its own, in your style, via official Meta APIs. Control it from chat: *"start replying to my WhatsApp messages"*
- **Gmail + OTP** — reads Gmail (read-only), fills email OTPs automatically, fills forms
- **Chat comforts** — premium emerald-and-gold design matched to Linda's logo, dark mode, font size, pinned chats, edit your message, search inside a chat, task history, backup/restore, and a notification when a long task finishes
- **Desktop icon + chat history** — one click opens your chat; history survives restarts
- **Android app** — real Flutter app, same agent on laptop and phone

![Linda chat — live steps on the right (earlier interface screenshot)](design/linda-chat.png)

![Settings — "What Linda remembers about you" (earlier interface screenshot)](design/linda-settings.png)

## Quick start (Windows 11)

1. Install **Python 3.12** ([python.org](https://www.python.org/downloads/) — tick **"Add Python to PATH"**) and **Git** ([git-scm.com](https://git-scm.com/downloads)).
2. Extract this repo, then run:
   ```
   setup.bat
   run.bat
   ```
3. Open **http://127.0.0.1:8000**, go to **Settings**, pick your **brain provider** and paste your own API key:
   - **Gemini** (free, no card) — [aistudio.google.com](https://aistudio.google.com) — the default
   - **Groq** or **OpenRouter** — also free tiers
   - **Claude** or **ChatGPT** — paid, uses your own credits

   Click **Save settings**, then **Test key** to confirm it works. Linda's brain is an online API, so an internet connection is needed.
4. Start chatting. A short welcome tour shows the main buttons on first run.

Linux/macOS/WSL: use `setup.sh` / `run.sh`.

**First-run checklist** — after setup, confirm these five:

- [ ] Python installed with "Add Python to PATH" ticked
- [ ] `setup.bat` ran without errors
- [ ] `run.bat` started the server (browser opens to the chat)
- [ ] API key saved in Settings (any provider) and **Test key** passes
- [ ] Status panel shows green (server + brain ready)

## Phone

- **Same Wi-Fi:** set `HOST=0.0.0.0` in `.env`, open `http://<laptop-IP>:8000` on your phone, add to home screen.
- **24×7 cloud:** deploy to an Oracle Always Free VM — see [deploy/ORACLE_GUIDE.md](deploy/ORACLE_GUIDE.md).
- **Android app:** build the APK from `mobile_app/` — see [mobile_app/README.md](mobile_app/README.md).

## Docs

- [FRIEND_SETUP.md](FRIEND_SETUP.md) — step-by-step setup for a new user (start here if Linda is new to you)
- [DEMO_GUIDE.md](DEMO_GUIDE.md) — 3 demos to show friends
- [MESSAGING_SETUP.md](MESSAGING_SETUP.md) — WhatsApp/Instagram auto-reply setup
- [GMAIL_SETUP.md](GMAIL_SETUP.md) — Gmail + OTP setup
- [desktop/DESKTOP_GUIDE.md](desktop/DESKTOP_GUIDE.md) — desktop icon + cloud URL

## Cost

₹0 with a free-tier key (Gemini, Groq or OpenRouter). Playwright, FastAPI, Kaggle API — all free. Claude/ChatGPT are optional paid providers that use your own credits; nothing in Linda itself is paid.

## License

MIT — see [LICENSE](LICENSE).

## Version

The current code also includes, since v0.11.0: 5-provider BYOK brain (Gemini/Groq/OpenRouter free, Claude/ChatGPT paid), streaming replies, long-term memory ("What Linda remembers about you"), dark mode, backup/restore, pinned chats, message edit, file upload, browser bookmarks, task notifications, font size, welcome tour, in-chat search, a 30-step default with Resume for stopped tasks, verify-before-finish agent behaviour, and the premium emerald-and-gold PWA + Flutter design.

**v0.11.0** (28 Nov 2026) — In-chat browser panel with Take control: the browser lives inside the chat (no separate window), and you can drive it yourself for CAPTCHAs/logins while Linda waits.
**v0.10.3** (25 Nov 2026) — Agent discipline fix: the agent no longer runs files it hasn't written, never invents repo URLs, stops after two failed approaches instead of burning all 15 steps, and mirrors the user's language (Hinglish in, Hinglish out). Git never prompts for credentials anymore.
**v0.10.2** (24 Nov 2026) — Everything in English now.
**v0.10.1** (24 Nov 2026) — Language release: docs and app strings in English.
**v0.10.0** (24 Nov 2026) — Full rebrand: Satyam is now Linda.
