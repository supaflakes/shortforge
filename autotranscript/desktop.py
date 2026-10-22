"""Fenêtre de l'application : Auto Transcript s'ouvre comme un logiciel, sans navigateur.

L'interface (dossier static/) est affichée dans une fenêtre de l'ordinateur
grâce à pywebview : moteur Edge WebView2 sous Windows (déjà présent sur
Windows 10 et 11), WebKit sur Mac. Si la fenêtre ne peut pas s'ouvrir (Linux
sans les bibliothèques nécessaires, Windows sans WebView2…), l'application
s'ouvre dans le navigateur, comme avant.

La page enregistre les fichiers (texte, vidéo…) avec la fenêtre « Enregistrer
sous » de l'ordinateur, grâce aux fonctions de la classe Api.

Sous Windows, la fenêtre n'a pas de barre de titre : la page dessine ses
propres boutons (réduire, agrandir, fermer) et demande à la classe Api de
déplacer ou redimensionner la fenêtre (voir static/frame.js). Le Mac et Linux
gardent la barre de titre du système.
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
MIN_SIZE = (900, 640)
BACKGROUND = "#08090A"  # couleur de fond de l'interface, pour éviter un éclair blanc
FRAMELESS = sys.platform == "win32"  # fenêtre sans barre de titre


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
        self._maximized = False
        self._windows_frame: Optional[_WindowsFrame] = None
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

    # --- Fenêtre sans barre de titre : ordres envoyés par static/frame.js ---

    def window_info(self) -> dict:
        return {
            "frameless": FRAMELESS,
            "maximized": self._maximized,
            "min_width": MIN_SIZE[0],
            "min_height": MIN_SIZE[1],
        }

    def window_minimize(self) -> None:
        self._window.minimize()

    def window_close(self) -> None:
        self._window.destroy()

    def window_toggle_maximize(self) -> dict:
        """Agrandit la fenêtre, ou lui rend sa taille d'avant. Renvoie le
        nouvel état et la nouvelle largeur (en pixels de la page)."""
        if self._windows_frame is not None:
            self._maximized, width = self._windows_frame.toggle_maximize()
            return {"maximized": self._maximized, "width": width}
        if self._maximized:  # secours : agrandissement de Windows
            self._window.restore()
        else:
            self._window.maximize()
        self._maximized = not self._maximized
        return {"maximized": self._maximized, "width": None}

    def window_move(self, x: float, y: float) -> None:
        self._window.move(int(x), int(y))

    def window_resize(self, width: float, height: float, edge: str = "se") -> None:
        """Redimensionne depuis le bord `edge` (n, s, e, w, ne…) : le bord
        opposé reste en place."""
        from webview.window import FixPoint

        fix_point = (FixPoint.SOUTH if "n" in edge else FixPoint.NORTH) | (
            FixPoint.EAST if "w" in edge else FixPoint.WEST
        )
        width = max(int(width), MIN_SIZE[0])
        height = max(int(height), MIN_SIZE[1])
        self._window.resize(width, height, fix_point)


class _WindowsFrame:
    """Réglages Windows d'une fenêtre sans barre de titre.

    Agrandie par Windows, une telle fenêtre recouvrirait la barre des tâches :
    on l'étend donc nous-mêmes à la zone utile de l'écran. On lui ajoute aussi
    les coins arrondis de Windows 11 et la réduction par la barre des tâches.
    """

    GWL_STYLE = -16
    WS_MINIMIZEBOX = 0x00020000
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    DWMWA_WINDOW_CORNER_PREFERENCE = 33
    DWMWCP_DONOTROUND = 1
    DWMWCP_ROUND = 2
    MONITOR_DEFAULTTONEAREST = 2

    def __init__(self, hwnd: int) -> None:
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self._wintypes = wintypes
        self.hwnd = wintypes.HWND(hwnd)
        # Bibliothèques chargées à part : leurs réglages ne gênent pas pywebview.
        self.user32 = ctypes.WinDLL("user32")
        self.dwmapi = ctypes.WinDLL("dwmapi")
        self.user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        self.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        self.user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        self.user32.MonitorFromWindow.restype = wintypes.HMONITOR
        self.user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
        self.dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        self.saved: Optional[tuple[int, int, int, int]] = None  # position et taille avant l'agrandissement

    def setup(self) -> None:
        style = self.user32.GetWindowLongW(self.hwnd, self.GWL_STYLE)
        self.user32.SetWindowLongW(self.hwnd, self.GWL_STYLE, style | self.WS_MINIMIZEBOX)
        self._corners(self.DWMWCP_ROUND)

    def _corners(self, preference: int) -> None:
        value = self._ctypes.c_int(preference)
        self.dwmapi.DwmSetWindowAttribute(
            self.hwnd, self.DWMWA_WINDOW_CORNER_PREFERENCE, self._ctypes.byref(value), 4
        )  # sans effet avant Windows 11

    def _rect(self) -> tuple[int, int, int, int]:
        rect = self._wintypes.RECT()
        self.user32.GetWindowRect(self.hwnd, self._ctypes.byref(rect))
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top

    def _work_area(self) -> tuple[int, int, int, int]:
        wintypes = self._wintypes

        class MonitorInfo(self._ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        info = MonitorInfo()
        info.cbSize = self._ctypes.sizeof(MonitorInfo)
        monitor = self.user32.MonitorFromWindow(self.hwnd, self.MONITOR_DEFAULTTONEAREST)
        self.user32.GetMonitorInfoW(monitor, self._ctypes.byref(info))
        work = info.rcWork
        return work.left, work.top, work.right - work.left, work.bottom - work.top

    def _place(self, left: int, top: int, width: int, height: int) -> None:
        self.user32.SetWindowPos(self.hwnd, None, left, top, width, height, self.SWP_NOZORDER | self.SWP_NOACTIVATE)

    def _scale(self) -> float:
        try:
            return self.user32.GetDpiForWindow(self.hwnd) / 96 or 1.0
        except Exception:
            return 1.0

    def toggle_maximize(self) -> tuple[bool, int]:
        if self.saved is None:
            self.saved = self._rect()
            area = self._work_area()
            self._place(*area)
            self._corners(self.DWMWCP_DONOTROUND)
            return True, round(area[2] / self._scale())
        saved, self.saved = self.saved, None
        self._place(*saved)
        self._corners(self.DWMWCP_ROUND)
        return False, round(saved[2] / self._scale())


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


def _setup_windows_frame(window, api: Api) -> None:
    try:
        frame = _WindowsFrame(int(window.native.Handle.ToInt64()))
        frame.setup()
        api._windows_frame = frame
    except Exception:
        traceback.print_exc()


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
        TITLE, url, js_api=api, width=1280, height=900, min_size=MIN_SIZE,
        text_select=True, background_color=BACKGROUND,
        frameless=FRAMELESS, easy_drag=False,  # déplacement géré par la page
    )
    api._window = window
    if sys.platform == "win32" and ICON.exists():
        window.events.shown += lambda: _set_windows_icon(window)
    if sys.platform == "win32" and FRAMELESS:
        window.events.shown += lambda: _setup_windows_frame(window, api)

    outcome = {"ok": not test}

    # Mode test : l'interface est chargée (et, sans barre de titre, ses boutons
    # de fenêtre sont affichés).
    ready_check = "typeof window.pywebview === 'object' && !!document.getElementById('result-card')"
    if FRAMELESS:
        ready_check += " && !document.getElementById('win-controls').hidden"

    def check_interface() -> None:  # mode test : dans un fil d'exécution séparé
        try:
            if window.events.loaded.wait(60):
                for _ in range(40):  # la page charge ses scripts
                    title = window.evaluate_js("document.querySelector('.brand span').textContent")
                    ready = window.evaluate_js(ready_check)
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
