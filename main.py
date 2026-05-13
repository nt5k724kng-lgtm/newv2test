"""
main.py — Entry point. Prints CLI banner, starts Flask dashboard.
Run:  python main.py
"""

import sys
import time
import logging
import webbrowser
import threading
from pathlib import Path
from config import load_config

BANNER = r"""
================================================
   RLBOT  |  Rocket League Auto-Offer Engine
================================================
"""

VERSION = "1.0.0"


def print_status(port: int):
    print(f"""
================================================
   RLBOT  v{VERSION}
================================================
   Status    : ✓ Running
   Dashboard : http://localhost:{port}
   Config    : rlbot_config.json
================================================
Press Ctrl+C to stop.
""")


def main():
    print(BANNER)

    # Check config
    cfg = load_config()

    if not cfg.get("cookies"):
        print("⚠  No cookies configured yet.")
        print("   Open the dashboard → Settings → Paste your Eldorado.gg cookies.\n")
    else:
        print("   Cookies loaded ✓")

    port = cfg.get("dashboard_port", 3000)

    # Start the Flask server (blocking — runs in main thread)
    print_status(port)

    # Auto-open browser after short delay
    def _open():
        time.sleep(1.5)
        webbrowser.open(f"http://localhost:{port}")
    threading.Thread(target=_open, daemon=True).start()

    from server import run_server
    run_server(port=port)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Bot stopped. Goodbye.\n")
        sys.exit(0)
