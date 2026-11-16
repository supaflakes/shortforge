"""Fenêtre de l'application : ShortForge s'ouvre comme un logiciel, sans navigateur.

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

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from . import i18n
from .models import ROOT_DIR

TITLE = "ShortForge"
APP_ID = "AutoTranscript.Application"  # le même dans le raccourci créé par l'installateur (nom d'avant, gardé)
ICON = ROOT_DIR / "icone.ico"  # copiée là par l'installateur Windows
API_HEADER = "X-Auto-Transcript"
MIN_SIZE = (900, 640)
BACKGROUND = "#08090A"  # couleur de fond de l'interface, pour éviter un éclair blanc
FRAMELESS = sys.platform == "win32"  # fenêtre sans barre de titre
# Fenêtre « Ouvrir » : les fichiers audio et vidéo d'abord.
MEDIA_PATTERNS = ("*.mp4;*.mov;*.m4v;*.mkv;*.webm;*.avi;*.mts;*.mp3;*.wav;*.m4a;*.aac;"
                  "*.flac;*.ogg;*.opus;*.wma;*.aiff;*.aif")
MEDIA_FILTER = f"Fichiers audio et vidéo ({MEDIA_PATTERNS})"
# Textes des boîtes de dialogue de pywebview, en français.
LOCALIZATION = {
    "global.quitConfirmation": "Voulez-vous vraiment quitter ?",
    "global.ok": "OK",
    "global.quit": "Fermer",
    "global.cancel": "Annuler",
    "global.saveFile": "Enregistrer le fichier",
    "windows.fileFilter.allFiles": "Tous les fichiers",
    "windows.fileFilter.otherFiles": "Autres fichiers",
    "linux.openFile": "Ouvrir un fichier",
    "linux.openFiles": "Ouvrir des fichiers",
    "linux.openFolder": "Ouvrir un dossier",
    "cocoa.menu.about": "À propos",
    "cocoa.menu.services": "Services",
    "cocoa.menu.view": "Présentation",
    "cocoa.menu.edit": "Édition",
    "cocoa.menu.hide": "Masquer",
    "cocoa.menu.hideOthers": "Masquer les autres",
    "cocoa.menu.showAll": "Tout afficher",
    "cocoa.menu.quit": "Quitter",
    "cocoa.menu.fullscreen": "Plein écran",
    "cocoa.menu.cut": "Couper",
    "cocoa.menu.copy": "Copier",
    "cocoa.menu.paste": "Coller",
    "cocoa.menu.selectAll": "Tout sélectionner",
}
# Les mêmes en anglais (interface en anglais).
LOCALIZATION_EN = {
    "global.quitConfirmation": "Do you really want to quit?",
    "global.ok": "OK",
    "global.quit": "Close",
    "global.cancel": "Cancel",
    "global.saveFile": "Save file",
    "windows.fileFilter.allFiles": "All files",
    "windows.fileFilter.otherFiles": "Other files",
    "linux.openFile": "Open file",
    "linux.openFiles": "Open files",
    "linux.openFolder": "Open folder",
    "cocoa.menu.about": "About",
    "cocoa.menu.services": "Services",
    "cocoa.menu.view": "View",
    "cocoa.menu.edit": "Edit",
    "cocoa.menu.hide": "Hide",
    "cocoa.menu.hideOthers": "Hide Others",
    "cocoa.menu.showAll": "Show All",
    "cocoa.menu.quit": "Quit",
    "cocoa.menu.fullscreen": "Enter Fullscreen",
    "cocoa.menu.cut": "Cut",
    "cocoa.menu.copy": "Copy",
    "cocoa.menu.paste": "Paste",
    "cocoa.menu.selectAll": "Select All",
}


def localization() -> dict:
    """Textes des boîtes de dialogue, dans la langue de l'interface."""
    return dict(LOCALIZATION_EN if i18n.language() == "en" else LOCALIZATION)


def media_filter() -> str:
    return f"{i18n.tr('Fichiers audio et vidéo')} ({MEDIA_PATTERNS})"


def save_filter(extension: str) -> tuple[str, ...]:
    """Type de fichier proposé par la fenêtre « Enregistrer sous » : « Fichier
    MP4 (*.mp4) ». pywebview refuse un nom de type qui contient autre chose
    que des lettres, des chiffres et des espaces (pas de point)."""
    if not re.fullmatch(r"\.\w+", extension):
        return ()
    return (f"{i18n.tr('Fichier {extension}', extension=extension[1:].upper())} (*{extension})",)


def data_dirs() -> tuple[Path, Path]:
    """Dossier des données, et celui d'avant (l'application s'appelait alors
    « Auto Transcript »)."""
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return root / "ShortForge", root / "Auto Transcript"
    if sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
        return root / "ShortForge", root / "Auto Transcript"
    root = Path.home() / ".local" / "share"
    return root / "shortforge", root / "auto-transcript"


_data_dir_found: dict[tuple[Path, Path], Path] = {}  # dossier trouvé la première fois


def data_dir() -> Path:
    """Dossier des données de l'application (journal, historique, lexique,
    mémoire de la fenêtre). Celui d'Auto Transcript est repris tel quel.
    Le dossier est cherché (et créé) une seule fois : il est ensuite gardé en mémoire."""
    dirs = data_dirs()
    known = _data_dir_found.get(dirs)
    if known is not None:
        return known
    base, old = dirs
    if not base.exists() and old.is_dir():
        try:
            old.rename(base)
        except OSError:
            return old  # dossier occupé (ancienne version encore ouverte ?) : on garde l'ancien
    base.mkdir(parents=True, exist_ok=True)
    _data_dir_found[dirs] = base
    return base


def write_atomic(path: Path, text: str) -> None:
    """Écrit un fichier de données sans risque de le laisser à moitié écrit :
    le texte va d'abord dans un fichier « .tmp », bien posé sur le disque
    (fsync), qui remplace ensuite l'ancien fichier d'un seul coup."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        with open(temporary, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def log_to_file_if_no_console() -> Optional[Path]:
    """Sans fenêtre noire (pythonw sous Windows), les messages vont dans un
    fichier « journal.txt », utile en cas de problème."""
    if sys.stdout is not None and sys.stderr is not None:
        return None
    path = data_dir() / "journal.txt"
    if path.exists() and path.stat().st_size > 2_000_000:
        # Trop gros : il devient « journal-ancien.txt » (au lieu d'être vidé),
        # pour garder la trace de la séance précédente, utile après un plantage.
        try:
            os.replace(path, path.with_name("journal-ancien.txt"))
        except OSError:
            pass
    log = open(path, "a", encoding="utf-8", buffering=1)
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
        self._last_open_dir = ""
        self._maximized = False
        self._windows_frame: Optional[_WindowsFrame] = None
        self._tray = None  # icône de notification Windows, créée au besoin
        # Connexion directe au serveur local, sans passer par un éventuel proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # --- Fichiers à transcrire : choisis avec la fenêtre « Ouvrir » de l'ordinateur ---

    def choose_files(self, multiple: bool = True) -> list[dict]:
        """Demande un ou plusieurs fichiers audio ou vidéo et renvoie, pour
        chacun, son chemin (le serveur le lit directement là où il est), son
        nom et sa taille. Liste vide si rien n'est choisi."""
        import webview

        directory = self._last_open_dir or str(_default_folder(".mp4"))
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN, directory=directory, allow_multiple=bool(multiple),
            file_types=(media_filter(), f"{i18n.tr('Tous les fichiers')} (*.*)"),
        )
        if not result:
            return []
        chosen = []
        for value in ([result] if isinstance(result, str) else result):
            path = Path(value)
            if path.is_file():
                chosen.append({"path": str(path), "name": path.name, "size": path.stat().st_size})
        if chosen:
            self._last_open_dir = str(Path(chosen[0]["path"]).parent)
        return chosen

    def choose_file(self) -> Optional[dict]:
        """Un seul fichier (voir choose_files), ou None."""
        chosen = self.choose_files(multiple=False)
        return chosen[0] if chosen else None

    # --- Prévenir quand un calcul est terminé ---

    def notify(self, title: str, message: str) -> bool:
        """Notification du système, et la fenêtre attire l'attention (barre des
        tâches qui clignote sous Windows, icône qui saute sur Mac)."""
        title = str(title)[:80]
        message = str(message)[:240]
        try:
            if sys.platform == "win32":
                return self._notify_windows(title, message)
            if sys.platform == "darwin":
                return _notify_mac(title, message)
            return _notify_linux(title, message)
        except Exception:
            traceback.print_exc()
            return False

    def _notify_windows(self, title: str, message: str) -> bool:
        from System import Action  # bibliothèques .NET, chargées par pywebview
        from System.Drawing import Icon, SystemIcons
        from System.Windows.Forms import NotifyIcon, ToolTipIcon

        form = self._window.native

        def show() -> None:
            if self._tray is None:
                tray = NotifyIcon()
                tray.Icon = Icon(str(ICON)) if ICON.exists() else SystemIcons.Application
                tray.Text = TITLE
                self._tray = tray
            self._tray.Visible = True
            self._tray.ShowBalloonTip(8000, title, message, getattr(ToolTipIcon, "None"))

        def hide() -> None:
            if self._tray is not None:
                self._tray.Visible = False  # l'icône ne reste pas dans la barre des tâches

        form.Invoke(Action(show))

        def hide_later() -> None:
            try:
                form.Invoke(Action(hide))
            except Exception:  # fenêtre déjà fermée : rien à cacher
                pass

        timer = threading.Timer(20, hide_later)
        timer.daemon = True  # ne garde pas l'application ouverte après la fermeture de la fenêtre
        timer.start()
        try:
            _flash_window(int(form.Handle.ToInt64()))
        except Exception:
            traceback.print_exc()
        return True

    def _ask_path(self, name: str) -> Optional[Path]:
        import webview

        extension = Path(name).suffix
        file_types = save_filter(extension)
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
            headers={API_HEADER: "1", "Content-Type": "application/json",
                     "X-Auto-Transcript-Lang": i18n.language()},  # « Personne 1 » ou « Speaker 1 »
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
    preferred = {".mp4": ("Videos", "Vidéos", "Movies"), ".mov": ("Videos", "Vidéos", "Movies"),
                 ".jpg": ("Pictures", "Images"), ".png": ("Pictures", "Images")}.get(extension, ())
    for name in preferred + ("Downloads", "Téléchargements"):
        if (home / name).is_dir():
            return home / name
    return home


def _flash_window(hwnd: int) -> None:
    """Fait clignoter le bouton de la fenêtre dans la barre des tâches (Windows),
    jusqu'à ce que la fenêtre revienne au premier plan."""
    import ctypes
    from ctypes import wintypes

    class FlashInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                    ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]

    flash_all, timer_no_foreground = 0x3, 0xC
    info = FlashInfo(ctypes.sizeof(FlashInfo), hwnd, flash_all | timer_no_foreground, 0, 0)
    ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))


def _applescript_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _notify_mac(title: str, message: str) -> bool:
    script = f"display notification {_applescript_text(message)} with title {_applescript_text(title)}"
    subprocess.Popen(["osascript", "-e", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    try:  # l'icône du Dock saute une fois
        from AppKit import NSApp, NSInformationalRequest
        from PyObjCTools import AppHelper

        AppHelper.callAfter(NSApp.requestUserAttention_, NSInformationalRequest)
    except Exception:
        pass
    return True


def _notify_linux(title: str, message: str) -> bool:
    if not shutil.which("notify-send"):
        return False
    subprocess.Popen(["notify-send", "--app-name", TITLE, title, message], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def closing_guard(window, busy: Callable[[], Optional[str]]) -> Callable[[], bool]:
    """Avant de fermer la fenêtre : si un calcul est en cours, pywebview demande
    confirmation (réglage `confirm_close`), avec notre message. La fonction
    renvoyée est branchée sur `window.events.closing`."""

    def on_closing() -> bool:
        try:
            reason = busy()
        except Exception:
            traceback.print_exc()
            reason = None
        window.confirm_close = bool(reason)
        if reason:
            window.localization.update(localization())  # la langue a pu changer depuis le démarrage
            window.localization["global.quitConfirmation"] = i18n.tr(
                "{reason}\nFermer quand même ? Le calcul sera perdu.", reason=reason
            )
        return True  # la fermeture continue (pywebview pose la question si besoin)

    return on_closing


def dropped_paths(event: dict) -> list[str]:
    """Chemins des fichiers d'un événement « drop » reçu par pywebview (Windows
    et Mac savent les donner ; sinon la liste est vide)."""
    files = (event.get("dataTransfer") or {}).get("files") or []
    paths = []
    for file in files:
        path = file.get("pywebviewFullPath") if isinstance(file, dict) else None
        if isinstance(path, str) and path:
            paths.append(path)
    return paths


def _watch_drops(window) -> None:
    """Fichier glissé sur la zone de dépôt : la page reçoit son chemin sur
    l'ordinateur, pour le lire directement là où il est."""
    try:
        zone = window.dom.get_element("#dropzone")
        if zone is None:
            return

        def on_drop(event) -> None:
            paths = dropped_paths(event if isinstance(event, dict) else {})
            payload = json.dumps(paths)  # plusieurs fichiers : plusieurs chemins
            window.evaluate_js(f"window.desktopFileDropped && window.desktopFileDropped({payload})")

        zone.events.drop += on_drop
    except Exception:
        traceback.print_exc()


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


def run(url: str, test: bool = False, busy: Optional[Callable[[], Optional[str]]] = None) -> Optional[bool]:
    """Ouvre la fenêtre de l'application et attend sa fermeture.

    Renvoie None si la fenêtre ne peut pas s'ouvrir sur cet ordinateur.
    `test` : ouvre la fenêtre, vérifie que l'interface s'affiche, puis la
    referme ; renvoie True si tout va bien.
    `busy` : dit ce qui est en cours de calcul (ou None) : avant de fermer la
    fenêtre pendant un calcul, l'application demande confirmation.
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
    if busy is not None:
        window.events.closing += closing_guard(window, busy)
    window.events.loaded += lambda: _watch_drops(window)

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
                    title = window.evaluate_js("document.title")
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
            localization=localization(),
            private_mode=False,  # garde les réglages d'une fois sur l'autre
            storage_path=str(data_dir() / "fenetre"),
            icon=str(ICON) if ICON.exists() else None,
        )
    except Exception as exc:
        print(f"La fenêtre de l'application n'a pas pu s'ouvrir ({exc}) : ouverture dans le navigateur.")
        return None
    return outcome["ok"]
