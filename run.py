"""Linda launcher — starts the server using HOST/PORT from .env.

Usage (venv active, from the project root):
    python run.py

Or just double-click run.bat (Windows) / run run.sh (Linux/macOS/WSL).

Default: http://127.0.0.1:8000 (laptop only).
For phone access on the same Wi-Fi, set HOST=0.0.0.0 in .env and restart —
then open http://<laptop-LAN-IP>:8000 on the phone. See README.md.

The brain is an online API with your own key (BYOK) — pick a provider
in Settings: Gemini (default), Groq or OpenRouter free tiers, or
Claude/ChatGPT paid. Easiest free key: aistudio.google.com (no card).
If no key is set, the server still starts (with a warning) — the
Status panel in the app will show exactly what to fix.
"""
import uvicorn

from backend.app.config import PROVIDERS, settings


if __name__ == "__main__":
    print("Linda is running.")
    print(f"  Laptop: http://127.0.0.1:{settings.port}")
    if settings.host == "0.0.0.0":
        print(f"  Phone (same Wi-Fi): http://<laptop-LAN-IP>:{settings.port}")
    print(f"  Brain: {settings.provider_label()} ({settings.active_model()}) | Approval: {settings.approval_mode}")
    if not settings.active_key():
        print()
        print(f"  ! WARNING: No {settings.provider_label()} API key set — chat won't work until")
        print("    you add one. Open Settings in the app and paste a key")
        print(f"    from {PROVIDERS[settings.provider]['key_hint']}.")
        print("    The server is still running; the Status panel shows everything.")
    print("Press Ctrl+C to stop.")
    uvicorn.run(
        "backend.app.main:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )
