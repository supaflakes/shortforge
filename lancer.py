"""Lanceur de ShortForge.

Au premier démarrage, il prépare un environnement Python dans le dossier
« .venv » et y installe les bibliothèques nécessaires (quelques minutes).
Les fois suivantes, il démarre directement l'application.
"""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV_DIR / "installation-ok.txt"
MLX_WHISPER = "mlx-whisper>=0.4.3,<0.5"


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def fail(message: str) -> None:
    print()
    print("  ERREUR : " + message)
    print()
    sys.exit(1)


def warn(message: str) -> None:
    print()
    print("  ATTENTION : " + message)
    print()


def run(command: list) -> int:
    """Lance une commande et renvoie son code (0 = tout s'est bien passé)."""
    try:
        return subprocess.call([str(part) for part in command])
    except OSError:
        return 1


def pip_works(python: Path) -> bool:
    """Vrai si le Python de « .venv » démarre et sait installer des bibliothèques."""
    if not python.exists():
        return False
    try:
        result = subprocess.run(
            [str(python), "-m", "pip", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def create_venv() -> None:
    try:
        venv.create(VENV_DIR, with_pip=True, clear=True)
    except Exception as exc:
        fail(
            f"Impossible de préparer l'environnement Python ({exc}). "
            "Sur Linux, installez d'abord le paquet « python3-venv »."
        )


def prepare_venv() -> Path:
    """Crée « .venv » s'il manque, ou le recrée s'il est abîmé (préparation interrompue)."""
    python = venv_python()
    if not python.exists():
        print("Première utilisation : préparation de l'application…")
        create_venv()
    elif not STAMP.exists() and not pip_works(python):
        # Vérifié seulement tant qu'aucune installation n'a réussi : pas de
        # temps perdu aux lancements suivants.
        print("La préparation précédente n'était pas terminée : elle est reprise depuis le début…")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        create_venv()
    return python


def install(python: Path) -> bool:
    """Installe les bibliothèques. Renvoie False si l'installation a échoué."""
    print("Installation des bibliothèques nécessaires (quelques minutes, une seule fois)…")
    print()
    # Mise à jour de l'outil d'installation : utile, mais pas indispensable.
    run([python, "-m", "pip", "install", "--upgrade", "pip"])
    if run([python, "-m", "pip", "install", "-r", REQUIREMENTS]) != 0:
        return False
    if sys.platform == "darwin" and platform.machine() == "arm64":
        # Mac à puce Apple : la transcription passe par la puce (MLX), bien
        # plus rapide. mlx-whisper est installé seul (sans PyTorch, inutile
        # ici) ; ses autres bibliothèques sont dans requirements.txt.
        print("Mac à puce Apple : installation de mlx-whisper (transcription par la puce)…")
        if run([python, "-m", "pip", "install", "--no-deps", MLX_WHISPER]) != 0:
            print("  mlx-whisper n'a pas pu être installé : la transcription se fera par le processeur.")
    return True


def main() -> None:
    if sys.version_info < (3, 10):
        fail(
            f"Python {sys.version_info.major}.{sys.version_info.minor} est trop ancien. "
            "Installez Python 3.12 depuis https://www.python.org/downloads/"
        )

    python = prepare_venv()

    wanted = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    installed = STAMP.read_text().strip() if STAMP.exists() else ""
    if installed != wanted:
        if install(python):
            STAMP.write_text(wanted)
        elif installed:
            # Une installation précédente a réussi : l'application peut démarrer
            # avec les bibliothèques déjà là. La mise à jour sera retentée au
            # prochain lancement (l'empreinte n'est pas changée).
            warn(
                "Les bibliothèques n'ont pas pu être mises à jour (pas de connexion "
                "Internet ?). ShortForge démarre avec celles déjà installées ; "
                "la mise à jour sera retentée au prochain lancement."
            )
        else:
            fail(
                "L'installation a échoué. Vérifiez votre connexion Internet et relancez. "
                "Si le problème continue, installez Python 3.12 depuis "
                "https://www.python.org/downloads/ (les versions trop récentes ne sont "
                "pas toujours prises en charge), supprimez le dossier « .venv » "
                "puis relancez."
            )

    print("Démarrage de ShortForge…")
    sys.exit(subprocess.call([str(python), "-m", "autotranscript", *sys.argv[1:]], cwd=ROOT))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
