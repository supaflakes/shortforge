"""Nettoyage des fichiers laissés par les anciennes versions de l'application.

Les versions 1.1 et 1.2 installaient un script dans DaVinci Resolve (menu
Workspace > Scripts > Auto Transcript) et un dossier d'échange de sous-titres.
L'export vers DaVinci Resolve a été remplacé par l'incrustation directe des
sous-titres dans la vidéo : on retire ces fichiers devenus inutiles.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

SCRIPT_NAME = "Auto Transcript.lua"


def _davinci_paths() -> tuple[Path, Path]:
    """(script dans DaVinci Resolve, dossier d'échange) selon le système."""
    home = Path.home()
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        scripts = appdata / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Utility"
        return scripts / SCRIPT_NAME, appdata / "Auto Transcript" / "davinci"
    if sys.platform == "darwin":
        support = home / "Library" / "Application Support"
        scripts = support / "Blackmagic Design" / "DaVinci Resolve" / "Fusion" / "Scripts" / "Utility"
        return scripts / SCRIPT_NAME, support / "Auto Transcript" / "davinci"
    scripts = home / ".local" / "share" / "DaVinciResolve" / "Fusion" / "Scripts" / "Utility"
    return scripts / SCRIPT_NAME, home / ".local" / "share" / "auto-transcript" / "davinci"


def remove_davinci_leftovers() -> None:
    script, exchange = _davinci_paths()
    try:
        if script.is_file() and "Auto Transcript" in script.read_text(encoding="utf-8", errors="ignore")[:200]:
            script.unlink()
    except OSError:
        pass
    shutil.rmtree(exchange, ignore_errors=True)
