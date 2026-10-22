"""Démarre l'application : python -m autotranscript

L'interface s'ouvre dans une fenêtre de l'ordinateur (voir desktop.py), ou à
défaut dans le navigateur. Fermer la fenêtre arrête l'application.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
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
    parser.add_argument("--browser", action="store_true", help="ouvrir dans le navigateur plutôt que dans une fenêtre")
    parser.add_argument("--no-browser", action="store_true", help="n'ouvrir ni fenêtre ni navigateur (serveur seul)")
    parser.add_argument("--test-window", action="store_true", help="ouvre la fenêtre, vérifie l'interface, puis quitte")
    args = parser.parse_args()

    from . import desktop

    desktop.log_to_file_if_no_console()
    try:
        _run(args, desktop)
    except Exception as exc:
        import traceback

        traceback.print_exc()
        desktop.show_error(f"Auto Transcript n'a pas pu démarrer :\n{exc}")
        sys.exit(1)


def _run(args, desktop) -> None:
    import uvicorn

    from .legacy import remove_davinci_leftovers
    from .server import app, jobs

    if os.name == "nt" and sys.stdout is not None:  # titre de la fenêtre noire sous Windows
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleTitleW("Auto Transcript")
        except Exception:
            pass

    remove_davinci_leftovers()

    port = _free_port(args.port)
    url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("le serveur local n'a pas pu démarrer.")
        time.sleep(0.05)

    if not args.browser and not args.no_browser:
        print("Auto Transcript est prêt : ouverture de la fenêtre…")
        result = desktop.run(url, test=args.test_window, busy=jobs.busy_with)
        if result is not None:  # la fenêtre a été fermée : on arrête tout
            _stop(server, thread)
            if args.test_window:
                sys.exit(0 if result else 1)
            return
        if args.test_window:
            print("La fenêtre n'a pas pu s'ouvrir.")
            _stop(server, thread)
            sys.exit(1)

    print()
    print("  Auto Transcript est prêt !")
    print(f"  Adresse : {url}")
    print("  (si la page ne s'ouvre pas toute seule, copiez cette adresse dans votre navigateur)")
    print()
    print("  Pour arrêter l'application, fermez cette fenêtre.")
    print()
    if not args.no_browser:
        webbrowser.open(url)
    try:
        while thread.is_alive():
            thread.join(0.5)
    except KeyboardInterrupt:
        _stop(server, thread)


def _stop(server, thread: threading.Thread) -> None:
    server.should_exit = True  # supprime aussi les fichiers de travail (vidéos)
    thread.join(timeout=15)


if __name__ == "__main__":
    main()
