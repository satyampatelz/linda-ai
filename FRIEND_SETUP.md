# Set up your own Linda — step by step (Windows)

Hi! This guide gets your own copy of **Linda** running on your Windows
laptop. Linda is a personal AI agent: you tell it what to do in chat,
and it does the work — writes code, pushes to GitHub, researches the
web, makes Excel reports, manages files, works in a browser inside
the chat, and more.

It runs at **₹0**: the brain is Google Gemini's free tier, and
everything else is free too. Your chat history and files stay on
**your** laptop.

**You need:** a Windows 10/11 laptop, an internet connection, and a
Google account (for the free Gemini key). About 15 minutes.

---

## Step 1 — Install Python and Git

1. **Python 3.12** — download from
   [python.org/downloads](https://www.python.org/downloads/).
   ⚠️ On the first install screen, tick **"Add Python to PATH"**
   before clicking Install. (This is the step everyone forgets —
   without it, setup fails with "python is not recognized".)
2. **Git** — download from
   [git-scm.com/downloads](https://git-scm.com/downloads) and install
   with the default options.

## Step 2 — Download Linda

1. Go to the repo: **https://github.com/satyampatelz/linda-ai**
2. Click the green **Code** button → **Download ZIP**.
3. Extract the ZIP somewhere simple, e.g. `C:\linda-ai`.

## Step 3 — Run setup (once)

Open the extracted folder and double-click **`setup.bat`**.

It creates a `.venv`, installs everything Linda needs (including the
Chromium browser it uses), and copies `.env.example` to `.env`. Wait
until it says it's done — a few minutes the first time.

## Step 4 — Start Linda

Double-click **`run.bat`**. Your browser opens to
**http://127.0.0.1:8000** — that's Linda's chat. 🎉

(If the browser doesn't open by itself, just type that address in
Chrome/Edge.)

## Step 5 — Add your free Gemini key

Linda's brain is Google Gemini (free tier — needs internet).

1. Go to [aistudio.google.com](https://aistudio.google.com) → sign in
   with your Google account → **Get API key** → create a key.
   No card needed.
2. In Linda, tap the **⚙️ Settings** button (top right).
3. Paste the key in **Gemini API key**, then **Save settings**.

## Step 6 — Check everything is green

Tap **Status** (top right). Everything should show green checks —
server online, Gemini key valid, browser ready. If something is red,
the panel tells you the fix right under it.

Then just chat. Try one of these:

- *"What can you do?"*
- *"Research the top 5 free AI tools for students and make an Excel report"*
- *"Create a GitHub project called hello-linda with a README"*

Linda replies in whatever language you use — English, Hindi, Hinglish.

---

## Optional — Linda on your phone

- **Same Wi-Fi (easiest):** in the `.env` file set `HOST=0.0.0.0`,
  restart with `run.bat`, then open `http://<laptop-IP>:8000` on your
  phone (find the IP with `ipconfig` on the laptop). Add it to your
  home screen — it installs like an app.
- **Real Android app:** build the APK from `mobile_app/` — full steps
  in [mobile_app/README.md](mobile_app/README.md).
- **24×7 cloud (works with the laptop off):** see
  [deploy/ORACLE_GUIDE.md](deploy/ORACLE_GUIDE.md).

## Troubleshooting

| Problem | Fix |
|---|---|
| `python is not recognized` | Python was installed without the PATH tick. Reinstall Python and tick **"Add Python to PATH"**, then run `setup.bat` again. |
| Browser didn't open after `run.bat` | Open http://127.0.0.1:8000 yourself. If it says the site can't be reached, wait a few seconds and refresh — the server takes a moment to start. |
| "Gemini API key not set" / key rejected | Open Settings and paste the full key again (no spaces). Make a fresh key at aistudio.google.com if needed. |
| Status shows a red check | Read the fix written under it in the Status panel — it names the exact thing to do. |
| Chat works but tasks fail mid-way | Check your internet — the brain needs it. Then try the task again; free-tier quota resets on its own. |

## Good to know

- **Your data is yours:** chat history lives in the `data/` folder on
  your laptop. Delete that folder and Linda starts fresh.
- **Never share your `.env` file** — it holds your API key. (It's
  already git-ignored, so it won't be pushed by accident.)
- **Updates:** download the new ZIP, copy your old `data/` and `.env`
  into the new folder, run `setup.bat` once, then `run.bat`.
- **More guides:** [DEMO_GUIDE.md](DEMO_GUIDE.md) (things to try),
  [MESSAGING_SETUP.md](MESSAGING_SETUP.md) (WhatsApp/Instagram
  auto-reply), [GMAIL_SETUP.md](GMAIL_SETUP.md) (Gmail + OTP),
  [desktop/DESKTOP_GUIDE.md](desktop/DESKTOP_GUIDE.md) (desktop icon).
