"""
Portable launcher for MatchLink 2 (the entry point of MatchLink2.exe).

Starts the app on this computer only (127.0.0.1), on port 8002 or the next free
port, and opens it in the default browser. Close the window to stop it.
Settings, the research cache and Auto-Unzip output are kept next to the exe.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
import webbrowser

HOST = "127.0.0.1"
PREFERRED_PORT = 8002


def free_port(preferred: int = PREFERRED_PORT, tries: int = 20) -> int:
    for port in range(preferred, preferred + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, port))
            except OSError:
                continue
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def open_when_ready(url: str, port: int, timeout: float = 60.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with socket.create_connection((HOST, port), timeout=0.5):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.3)


def main() -> None:
    port = free_port()
    url = f"http://{HOST}:{port}/"
    print("=" * 60)
    print(" MatchLink 2 by G9 Outsourcing")
    print(f" Running at {url}")
    print(" Your browser opens by itself. Close this window to stop.")
    print("=" * 60, flush=True)

    import uvicorn

    from main import app  # imported here so the banner shows while it loads

    if "--no-browser" not in sys.argv:
        threading.Thread(target=open_when_ready, args=(url, port), daemon=True).start()
    uvicorn.run(app, host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
