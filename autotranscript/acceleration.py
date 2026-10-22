"""Accélération de la transcription par la carte graphique ou la puce de l'ordinateur.

- **Windows avec une carte graphique NVIDIA** : faster-whisper (CTranslate2)
  sait utiliser la carte, à condition de trouver les bibliothèques NVIDIA
  cuBLAS et cuDNN, qui ne sont pas fournies avec l'application (plus de 1 Go).
  Elles se téléchargent depuis l'application (« Accélération NVIDIA », dans la
  fenêtre « Gérer les modèles… », voir models.py) et sont rangées dans le dossier des
  modèles. Avant le premier chargement de CTranslate2, ce dossier est ajouté
  aux emplacements où Windows cherche les DLL (`prepare_nvidia_libraries`).
- **Mac avec une puce Apple** : la transcription passe par MLX, la bibliothèque
  de calcul d'Apple, bien plus rapide que le processeur, si mlx-whisper est
  installé (le lanceur l'installe sur ces Mac). Moteur « mlx » (engine.py).

La variable d'environnement AUTOTRANSCRIPT_ENGINE (« ctranslate2 » ou
« mlx ») force un moteur, pour le dépannage.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import platform
import sys
import threading
from pathlib import Path

ENGINE_CTRANSLATE2 = "ctranslate2"  # faster-whisper : processeur, ou carte NVIDIA
ENGINE_MLX = "mlx"  # mlx-whisper : puce Apple


def apple_silicon() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def mlx_available() -> bool:
    """mlx-whisper est-il installé, sur un Mac à puce Apple ?"""
    return apple_silicon() and importlib.util.find_spec("mlx_whisper") is not None


def engine_name() -> str:
    """Moteur de transcription utilisé sur cet ordinateur."""
    forced = os.environ.get("AUTOTRANSCRIPT_ENGINE", "").strip().lower()
    if forced in (ENGINE_CTRANSLATE2, ENGINE_MLX):
        return forced
    return ENGINE_MLX if mlx_available() else ENGINE_CTRANSLATE2


# --------------------------------------------------------------------------
# Carte graphique NVIDIA
# --------------------------------------------------------------------------

_nvidia_lock = threading.Lock()
_nvidia_cache: dict[str, bool] = {}


def _probe_nvidia() -> bool:
    """Interroge la bibliothèque du pilote NVIDIA (nvcuda.dll sous Windows,
    libcuda sous Linux) : présente, et au moins une carte. Rien d'autre
    n'est nécessaire (pas CUDA, pas cuBLAS)."""
    if sys.platform == "win32":
        names = ["nvcuda.dll"]
    elif sys.platform.startswith("linux"):
        names = ["libcuda.so.1", "libcuda.so"]
    else:
        return False
    for name in names:
        try:
            driver = ctypes.CDLL(name)
        except OSError:
            continue  # pas de pilote NVIDIA
        try:
            if driver.cuInit(0) != 0:
                return False
            count = ctypes.c_int(0)
            if driver.cuDeviceGetCount(ctypes.byref(count)) != 0:
                return False
            return count.value > 0
        except Exception:
            return False
    return False


def nvidia_gpu_present() -> bool:
    """Une carte graphique NVIDIA (avec son pilote) est-elle présente ?
    Vérifié une seule fois."""
    with _nvidia_lock:
        if "present" not in _nvidia_cache:
            _nvidia_cache["present"] = _probe_nvidia()
        return _nvidia_cache["present"]


def nvidia_supported() -> bool:
    """L'« Accélération NVIDIA » téléchargeable depuis l'application est-elle
    utile ici ? Oui sous Windows avec une carte NVIDIA (sous Linux, les
    bibliothèques s'installent avec le système, voir le README)."""
    return sys.platform == "win32" and nvidia_gpu_present()


_prepared: set[str] = set()


def prepare_nvidia_libraries(folder: Path) -> bool:
    """Ajoute le dossier des bibliothèques NVIDIA (cublas64_12.dll,
    cudnn64_9.dll…) aux emplacements où Windows cherche les DLL : à faire
    avant le premier chargement de CTranslate2. Renvoie True si le dossier
    existe (et est donc pris en compte)."""
    if sys.platform != "win32" or not folder.is_dir():
        return False
    key = str(folder)
    if key in _prepared:
        return True
    try:
        os.add_dll_directory(key)  # DLL chargées par Python lui-même
    except (AttributeError, OSError):
        pass
    # CTranslate2 charge cuBLAS et cuDNN à la demande, par le chemin de
    # recherche classique de Windows : le dossier est aussi mis dans PATH.
    os.environ["PATH"] = key + os.pathsep + os.environ.get("PATH", "")
    _prepared.add(key)
    return True


def nvidia_libraries_ready(folder: Path) -> bool:
    """Les bibliothèques NVIDIA téléchargées sont-elles là ?"""
    return folder.is_dir() and any(folder.glob("cublas64_*.dll")) and any(folder.glob("cudnn64_*.dll"))
