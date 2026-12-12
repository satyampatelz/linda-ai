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
import socket
import sys

import uvicorn

from backend.app.config import PROVIDERS, settings


def _port_free(host: str, port: int) -> bool:
    """True if nothing is already listening on host:port.

    Resolves the host first so an IPv6 HOST (::1) or a hostname
    probes the right address family — the old AF_INET-only probe
    reported every IPv6 setup as "port already in use". An
    unresolvable HOST raises ValueError with a plain message instead
    of the same misleading port message."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError(
            f"HOST={host!r} in .env doesn't look like a valid "
            "address. Use 127.0.0.1 (laptop only) or 0.0.0.0 "
            "(phone on same Wi-Fi).")
    for family, socktype, proto, _canon, sockaddr in infos:
        probe = socket.socket(family, socktype, proto)
        try:
            probe.bind(sockaddr)
        except OSError:
            return False
        finally:
            probe.close()
    return True


if __name__ == "__main__":
    try:
        port_free = _port_free(settings.host, settings.port)
    except ValueError as e:
        print(f"Linda can't start: {e}")
        sys.exit(1)
    if not port_free:
        print(f"Linda can't start: port {settings.port} is already in use.")
        print("Linda is probably already running — open "
              f"http://127.0.0.1:{settings.port} in your browser.")
        print("To run a second copy, set a different PORT in .env.")
        sys.exit(1)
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
