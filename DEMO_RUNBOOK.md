# Linda — Demo Runbook (12 Dec 2026, morning demo)

Honest notes from a live rehearsal (11 Dec, real backend + PWA, stub brain — no real key on the test VM). All 14 rehearsed tasks passed. Do one live run with a real Gemini key before the demo for the Excel/CSV tasks and any external website.

## 1. Laptop update tonight (do this first)

1. Download the repo ZIP from https://github.com/satyampatelz/linda-ai (or `git pull` if the laptop copy is a clone).
2. Replace these folders in your laptop copy: `backend`, `tests` — plus the single file `run.py` (the launcher; no settings live in it). (Do not replace `data/` or `.env` — your keys and chat history live there.)
3. Restart Linda (stop the old process, run it again).
4. In the browser: **Ctrl+Shift+R** (hard refresh — the service worker now re-fetches the shell on every load, but a hard refresh guarantees the newest code).
5. Check the header pill: it should say **"● Ready"** (the pill itself never shows the provider name — the line under "Linda" shows it, e.g. "Gemini • Online"). If it says **"● No key"**, open Settings, paste a key, Save — the pill turns green.

## 2. Before people arrive (5-minute check)

- [ ] Linda opens, pill says Ready, provider shown under "Linda" (the model itself lives in the Status panel, not the header).
- [ ] One quick chat: "What is 2 plus 2?" → answer comes back.
- [ ] Gemini key works (Settings → Test). If you plan to demo Groq/OpenRouter, test that key too.
- [ ] Browser panel: open one real site (e.g. Wikipedia) and confirm the live panel shows it.
- [ ] Mic present? Only demo voice if a mic is plugged in / the laptop mic works.

## 3. Demo flow (in order, ~10 minutes)

1. **Chat** — simple question, show the streaming reply.
2. **Write a file** — "Write a note called demo-note.txt about…" → show it was written.
3. **Spreadsheet** — "Make an Excel file with Jan–May sales and a total row" → open the file and show the total.
4. **Data task** — paste a small CSV, ask for total/average/most expensive.
5. **Browser** — "Open Wikipedia and find…" → live panel, then **Take control** (click/scroll yourself) → **Give back to Linda**.
6. **Memory** — "Remember my favourite colour is blue" → new chat → "What is my favourite colour?"
7. **Settings / provider** — switch provider, Test key, show the result. Test checks the SAVED key: if you paste a new key, tap Save settings first, then Test key — testing before saving tests the old key.
8. **Dark mode** — one toggle, then back.

## 4. If a provider key is missing

Say this: "Linda needs an API key to think — mine is in Settings. Without a key it will tell you clearly instead of pretending." Then paste the key live (or switch to a provider whose key is already saved). Do NOT type a key into a demo screen share if you don't want the audience to see it — paste it before sharing, or blur the screen.

## 5. If a task stalls

- Wait for the **"Still working — the reply is taking a while…"** line (appears after 20 s). A slow reply can take up to ~4.5 minutes to time out cleanly on its own — do not panic.
- To stop it: press **Stop task**, wait for it to stop at the next step, then re-send the same message from the composer. (There is no Retry button on a stopped reply — Retry only appears when a reply fails with an error.)
- If a browser page fails to load, Linda now says plainly "the site didn't load" — check the address / connection and try again. Do not blame the demo.
- If anything looks frozen: hard refresh (Ctrl+Shift+R) and retry the same task once.

## 6. Video-based assignment tasks — be honest

Linda **cannot watch a video** (YouTube or a video file) and do assignment work from it. Video upload is rejected, and there is no transcription built in. What works:

1. Get the transcript first (YouTube → Show transcript → copy; or transcribe the audio separately).
2. Paste the transcript in chat, or attach it as a `.txt` file.
3. Then ask the assignment question from the transcript.

If you want it to *look* like a video task: open the video in Linda's browser panel so it's visible, but hand Linda the transcript as text alongside — and say so out loud.

## 7. What NOT to demo live

- Real WhatsApp / Instagram auto-reply (needs real Meta tokens; a misfire sends real messages).
- Real Gmail OTP auto-fill (needs a connected Gmail account).
- The APK (no APK built yet — Gradle can't build in this VM; build it on the laptop only).
- Oracle 24×7 deploy (not live — planned only).
- The Status/Health panel if git isn't configured on the laptop (it will show a red git check — harmless, but looks bad).

## 8. Fallbacks

- **No internet / provider down:** show backup export/restore, memory, dark mode, file tasks that don't need the brain — or the offline PWA shell (it loads from cache and shows "Offline — reconnecting…" plus a "● Offline" pill — but only if the PWA was opened at least once before in that browser, so the service worker is installed; a first-ever visit with no internet shows the browser's own offline page instead).
- **A task fails twice:** move on to the next demo beat. Say: "That one's being stubborn — let's come back to it," and do.
