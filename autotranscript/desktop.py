"""Fenêtre de l'application : Auto Transcript s'ouvre comme un logiciel, sans navigateur.

L'interface (dossier static/) est affichée dans une fenêtre de l'ordinateur
grâce à pywebview : moteur Edge WebView2 sous Windows (déjà présent sur
Windows 10 et 11), WebKit sur Mac. Si la fenêtre ne peut pas s'ouvrir (Linux
sans les bibliothèques nécessaires, Windows sans WebView2…), l'application
s'ouvre dans le navigateur, comme avant.

La page enregistre les fichiers (texte, vidéo…) avec la fenêtre « Enregistrer
sous » de l'ordinateur, grâce aux fonctions de la classe Api.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request
from pathlib import Path
from typing import Optional

from .models import ROOT_DIR

TITLE = "Auto Transcript"
APP_ID = "AutoTranscript.Application"  # le même dans le raccourci créé par l'installateur
ICON = ROOT_DIR / "icone.ico"  # copiée là par l'installateur Windows
API_HEADER = "X-Auto-Transcript"


def data_dir() -> Path:
    """Dossier des données de l'application (journal, mémoire de la fenêtre)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Auto Transcript"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Auto Transcript"
    else:
        base = Path.home() / ".local" / "share" / "auto-transcript"
    base.mkdir(parents=True, exist_ok=True)
    return base


def log_to_file_if_no_console() -> Optional[Path]:
    """Sans fenêtre noire (pythonw sous Windows), les messages vont dans un
    fichier « journal.txt », utile en cas de problème."""
    if sys.stdout is not None and sys.stderr is not None:
        return None
    path = data_dir() / "journal.txt"
    mode = "w" if path.exists() and path.stat().st_size > 2_000_000 else "a"
    log = open(path, mode, encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    return path


def show_error(message: str) -> None:
    """Message d'erreur visible même sans fenêtre noire."""
    print(message)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
        except Exception:
            pass


class Api:
    """Fonctions que la page peut appeler : window.pywebview.api.<nom>(…)."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url
        self._window = None
        self._last_dir = ""
        # Connexion directe au serveur local, sans passer par un éventuel proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _ask_path(self, name: str) -> Optional[Path]:
        import webview

        extension = Path(name).suffix
        file_types = (f"Fichier {extension} (*{extension})",) if extension else ()
        directory = self._last_dir or str(_default_folder(extension))
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE, directory=directory, save_filename=name, file_types=file_types
        )
        if not result:
            return None
        path = Path(result if isinstance(result, str) else result[0])
        if extension and not path.suffix:
            path = path.with_suffix(extension)
        self._last_dir = str(path.parent)
        return path

    def save_url(self, name: str, path: str, body: Optional[str] = None) -> Optional[str]:
        """Demande où enregistrer `name`, puis y copie la réponse du serveur
        local à l'adresse `path` (POST avec `body` si donné, sinon GET)."""
        target = self._ask_path(name)
        if target is None:
            return None
        data = body.encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self._base_url + path, data=data, method="POST" if data is not None else "GET",
            headers={API_HEADER: "1", "Content-Type": "application/json"},
        )
        temporary = target.with_name(target.name + ".part")
        try:
            with self._opener.open(request, timeout=60) as response, open(temporary, "wb") as out:
                shutil.copyfileobj(response, out, 1024 * 1024)
            os.replace(temporary, target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return str(target)

    def save_text(self, name: str, text: str) -> Optional[str]:
        target = self._ask_path(name)
        if target is None:
            return None
        target.write_text(text, encoding="utf-8")
        return str(target)

    def reveal(self, path: str) -> None:
        """Ouvre le dossier du fichier, avec le fichier sélectionné."""
        file = Path(path)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(file)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(file)])
        else:
            subprocess.Popen(["xdg-open", str(file.parent)])


def _default_folder(extension: str) -> Path:
    home = Path.home()
    for name in (("Videos", "Vidéos", "Movies") if extension in (".mp4", ".mov") else ()) + ("Downloads", "Téléchargements"):
        if (home / name).is_dir():
            return home / name
    return home


def _windows_setup() -> bool:
    """Prépare Windows : icône dans la barre des tâches, et vérifie que le
    moteur Edge WebView2 est installé (sinon : navigateur)."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    from webview.platforms import winforms

    if not winforms.is_chromium:
        print("Microsoft Edge WebView2 est introuvable : ouverture dans le navigateur.")
        return False
    return True


def _set_windows_icon(window) -> None:
    try:
        from System import Action  # bibliothèques .NET, chargées par pywebview
        from System.Drawing import Icon

        form = window.native
        form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ICON)))))
    except Exception:
        traceback.print_exc()


def run(url: str, test: bool = False) -> Optional[bool]:
    """Ouvre la fenêtre de l'application et attend sa fermeture.

    Renvoie None si la fenêtre ne peut pas s'ouvrir sur cet ordinateur.
    `test` : ouvre la fenêtre, vérifie que l'interface s'affiche, puis la
    referme ; renvoie True si tout va bien.
    """
    try:
        import webview

        if sys.platform.startswith("linux"):  # bibliothèques souvent absentes : pas d'alarme
            import logging

            logging.getLogger("pywebview").setLevel(logging.CRITICAL)
        if sys.platform == "win32" and not _windows_setup():
            return None
    except Exception:
        traceback.print_exc()
        return None

    api = Api(url)
    window = webview.create_window(
        TITLE, url, js_api=api, width=1280, height=900, min_size=(900, 640),
        text_select=True, background_color="#F5F5F8",
    )
    api._window = window
    if sys.platform == "win32" and ICON.exists():
        window.events.shown += lambda: _set_windows_icon(window)

    outcome = {"ok": not test}

    def check_interface() -> None:  # mode test : dans un fil d'exécution séparé
        try:
            if window.events.loaded.wait(60):
                for _ in range(40):  # la page charge ses scripts
                    title = window.evaluate_js("document.querySelector('.brand span').textContent")
                    ready = window.evaluate_js("typeof window.pywebview === 'object' && !!document.getElementById('studio')")
                    if title == TITLE and ready:
                        outcome["ok"] = True
                        break
                    threading.Event().wait(0.5)
            print(f"Test de la fenêtre : {'réussi' if outcome['ok'] else 'échec'}")
        finally:
            window.destroy()

    try:
        webview.start(
            check_interface if test else None,
            private_mode=False,  # garde les réglages d'une fois sur l'autre
            storage_path=str(data_dir() / "fenetre"),
            icon=str(ICON) if ICON.exists() else None,
        )
    except Exception as exc:
        print(f"La fenêtre de l'application n'a pas pu s'ouvrir ({exc}) : ouverture dans le navigateur.")
        return None
    return outcome["ok"]
