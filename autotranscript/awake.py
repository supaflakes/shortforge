"""Empêche la mise en veille de l'ordinateur pendant un calcul long.

Une transcription, la création d'une vidéo ou le téléchargement d'un modèle
peuvent durer longtemps sans que l'utilisateur touche à l'ordinateur : sans
cela, l'ordinateur se mettrait en veille et le calcul s'arrêterait. L'écran,
lui, peut s'éteindre : seul l'ordinateur reste éveillé.

Utilisation :

    with keep_awake("transcription"):
        ...calcul long...

Sous Windows, le réglage vaut pour le fil d'exécution qui le demande (c'est
ainsi que fonctionne Windows) : il est donc pris et rendu dans ce même fil.
Sur Mac, un petit programme fourni par le système (« caffeinate ») tourne
pendant le calcul. Sur Linux, « systemd-inhibit » s'il existe. En cas de
problème, le calcul se fait quand même : rien ne doit l'empêcher.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import sys
from typing import Iterator, Optional

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _start_helper(reason: str) -> Optional[subprocess.Popen]:
    """Programme du système qui garde l'ordinateur éveillé tant qu'il tourne (Mac, Linux)."""
    if sys.platform == "darwin":
        command = ["caffeinate", "-i"]
    elif sys.platform.startswith("linux") and shutil.which("systemd-inhibit"):
        command = ["systemd-inhibit", "--what=sleep:idle", "--who=Auto Transcript", f"--why={reason}",
                   "--mode=block", "sleep", "86400"]
    else:
        return None
    try:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError:
        return None


def _windows_state(flags: int) -> bool:
    try:
        import ctypes

        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except Exception:
        return False


@contextlib.contextmanager
def keep_awake(reason: str = "calcul en cours") -> Iterator[None]:
    """Garde l'ordinateur éveillé le temps du bloc `with`."""
    helper = None
    windows = False
    if sys.platform == "win32":
        windows = _windows_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    else:
        helper = _start_helper(reason)
    try:
        yield
    finally:
        if windows:
            _windows_state(ES_CONTINUOUS)
        if helper is not None:
            try:
                helper.terminate()
                helper.wait(timeout=5)
            except Exception:
                pass
