"""Lanceur d'Auto Transcript.

Au premier démarrage, il prépare un environnement Python dans le dossier
« .venv » et y installe les bibliothèques nécessaires (quelques minutes).
Les fois suivantes, il démarre directement l'application.
"""

import hashlib
import os
import platform
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV_DIR / "installation-ok.txt"


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def fail(message: str) -> None:
    print()
    print("  ERREUR : " + message)
    print()
    sys.exit(1)


def main() -> None:
    if sys.version_info < (3, 10):
        fail(
            f"Python {sys.version_info.major}.{sys.version_info.minor} est trop ancien. "
            "Installez Python 3.12 depuis https://www.python.org/downloads/"
        )

    python = venv_python()
    if not python.exists():
        print("Première utilisation : préparation de l'application…")
        try:
            venv.create(VENV_DIR, with_pip=True)
        except Exception as exc:
            fail(
                f"Impossible de préparer l'environnement Python ({exc}). "
                "Sur Linux, installez d'abord le paquet « python3-venv »."
            )

    wanted = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    installed = STAMP.read_text().strip() if STAMP.exists() else ""
    if installed != wanted:
        print("Installation des bibliothèques nécessaires (quelques minutes, une seule fois)…")
        print()
        subprocess.call([str(python), "-m", "pip", "install", "--upgrade", "pip"])
        code = subprocess.call(
            [str(python), "-m", "pip", "install", "-r", str(REQUIREMENTS)]
        )
        if code != 0:
            fail(
                "L'installation a échoué. Vérifiez votre connexion Internet et relancez. "
                "Si le problème continue, installez Python 3.12 depuis "
                "https://www.python.org/downloads/ (les versions trop récentes ne sont "
                "pas toujours prises en charge), supprimez le dossier « .venv » "
                "puis relancez."
            )
        if sys.platform == "darwin" and platform.machine() == "arm64":
            # Mac à puce Apple : la transcription passe par la puce (MLX), bien
            # plus rapide. mlx-whisper est installé seul (sans PyTorch, inutile
            # ici) ; ses autres bibliothèques sont dans requirements.txt.
            print("Mac à puce Apple : installation de mlx-whisper (transcription par la puce)…")
            if subprocess.call([str(python), "-m", "pip", "install", "--no-deps", "mlx-whisper>=0.4.3,<0.5"]) != 0:
                print("  mlx-whisper n'a pas pu être installé : la transcription se fera par le processeur.")
        STAMP.write_text(wanted)

    print("Démarrage d'Auto Transcript…")
    sys.exit(subprocess.call([str(python), "-m", "autotranscript", *sys.argv[1:]], cwd=ROOT))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
