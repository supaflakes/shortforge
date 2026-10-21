"""Démarre l'application : python -m autotranscript"""

from __future__ import annotations

import argparse
import os
import socket
import threading
import time
import webbrowser


def _free_port(preferred: int) -> int:
    for port in [preferred, *range(preferred + 1, preferred + 50)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto Transcript")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    args = parser.parse_args()

    import uvicorn

    from .server import app

    if os.name == "nt":  # titre de la fenêtre noire sous Windows
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleTitleW("Auto Transcript")
        except Exception:
            pass

    from . import davinci

    script = davinci.install_script()  # menu Workspace > Scripts de DaVinci Resolve
    if script["installed"]:
        print(f"  Script DaVinci Resolve à jour : {script['path']}")

    port = _free_port(args.port)
    url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )

    def announce() -> None:
        while not server.started:
            time.sleep(0.1)
        print()
        print("  Auto Transcript est prêt !")
        print(f"  Adresse : {url}")
        print("  (si la page ne s'ouvre pas toute seule, copiez cette adresse dans votre navigateur)")
        print()
        print("  Pour arrêter l'application, fermez cette fenêtre.")
        print()
        if not args.no_browser:
            webbrowser.open(url)

    threading.Thread(target=announce, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
