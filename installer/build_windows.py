"""Prépare le dossier de l'application pour Windows, avant de créer l'installateur.

Le dossier obtenu contient un Python « embarqué » (une version de Python
privée, qui n'interfère pas avec l'ordinateur) et toutes les bibliothèques
déjà installées : l'utilisateur n'a rien d'autre à installer.

Utilisé par GitHub Actions (voir .github/workflows/installateur-windows.yml).
Doit être lancé sous Windows 64 bits, avec Python 3.12.
"""

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PYTHON_VERSION = "3.12.10"
ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "ShortForge"
PYTHON_DIR = BUILD / "python"
SITE_PACKAGES = PYTHON_DIR / "Lib" / "site-packages"


def main() -> None:
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        sys.exit("Ce script doit être lancé sous Windows avec Python 3.12.")

    shutil.rmtree(BUILD, ignore_errors=True)
    PYTHON_DIR.mkdir(parents=True)

    # 1. Python embarqué (version officielle de python.org)
    url = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
    archive = ROOT / "build" / "python-embed.zip"
    print(f"Téléchargement de {url}")
    urllib.request.urlretrieve(url, archive)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(PYTHON_DIR)
    archive.unlink()

    # 2. Indique à ce Python où trouver les bibliothèques et l'application (dossier parent).
    (PYTHON_DIR / "python312._pth").write_text(
        "python312.zip\n.\nLib\\site-packages\n..\nimport site\n", encoding="ascii"
    )

    # 3. Bibliothèques, et pip : le module Musique s'en sert pour installer son
    #    moteur (PyTorch, ACE-Step) à la demande.
    subprocess.check_call(
        [
            sys.executable, "-m", "pip", "install",
            "--no-warn-script-location",
            "--target", str(SITE_PACKAGES),
            "-r", str(ROOT / "requirements.txt"),
            "pip",
        ]
    )

    # 4. Application
    shutil.copytree(
        ROOT / "autotranscript",
        BUILD / "autotranscript",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copy(ROOT / "README.md", BUILD / "LISEZMOI.md")
    shutil.copy(ROOT / "installer" / "icone.ico", BUILD / "icone.ico")

    # 5. Précompile le code pour un démarrage plus rapide.
    subprocess.check_call(
        [str(PYTHON_DIR / "python.exe"), "-m", "compileall", "-q", str(BUILD / "autotranscript")]
    )

    # 6. Vérifie que tout se charge avec le Python embarqué.
    subprocess.check_call(
        [
            str(PYTHON_DIR / "python.exe"), "-c",
            "import autotranscript.server, autotranscript.desktop, faster_whisper, sherpa_onnx, av, docx, webview, pip;"
            " print('Imports OK')",
        ]
    )
    print(f"Application prête dans : {BUILD}")


if __name__ == "__main__":
    main()
