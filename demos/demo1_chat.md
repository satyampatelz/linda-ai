# Demo 1 — Chat + Planning (2 minutes)

Show your friends this first: Linda is not just a chatbot, it plans work.

## Setup
1. Run `run.bat` (or `bash run.sh`), open `http://127.0.0.1:8000` in the browser.
2. Your provider's API key must be set in Settings (⚙️) — Gemini, Groq or OpenRouter free tiers are easiest (the brain needs internet). The Status panel shows if the key is valid.

## What to say
Paste this in chat:

> Tell me about yourself — what all can you do?

Then try this:

> Make a plan for a Python project for me: a to-do list app, FastAPI + HTML.
> After the plan, create the project files too.

## What your friends will see
- Linda thinks first (its steps show in the live steps panel).
- Then it creates the files itself — go to the `workspace/` folder and show it, the files will be there.
- Every step's result shows live in the UI, nothing is hidden.

## If something gets stuck
- "API key not set" → add your provider's key in Settings (⚙️), save, and tap Test key.
- Answer is slow → check your internet; the free tier can also rate-limit for a short while.
