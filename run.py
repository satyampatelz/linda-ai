"""Linda launcher — starts the server using HOST/PORT from .env.

Usage (venv active, from the project root):
    python run.py

Or just double-click run.bat (Windows) / run run.sh (Linux/macOS/WSL).

Default: http://127.0.0.1:8000 (laptop only).
For phone access on the same Wi-Fi, set HOST=0.0.0.0 in .env and restart —
then open http://<laptop-LAN-IP>:8000 on the phone. See README.md.

The brain is Google Gemini's free-tier API — add a free key in
Settings (aistudio.google.com, no card). If no key is set, the server
still starts (with a warning) — the Status panel in the app will show
exactly what to fix.
"""
import uvicorn

from backend.app.config import settings


if __name__ == "__main__":
    print("Linda is running.")
    print(f"  Laptop: http://127.0.0.1:{settings.port}")
    if settings.host == "0.0.0.0":
        print(f"  Phone (same Wi-Fi): http://<laptop-LAN-IP>:{settings.port}")
    print(f"  Brain: Gemini ({settings.gemini_model}) | Approval: {settings.approval_mode}")
    if not settings.gemini_api_key:
        print()
        print("  ! WARNING: No Gemini API key set — chat won't work until")
        print("    you add one. Open Settings in the app and paste a free")
        print("    key from aistudio.google.com (no card needed).")
        print("    The server is still running; the Status panel shows everything.")
    print("Press Ctrl+C to stop.")
    uvicorn.run(
        "backend.app.main:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )
