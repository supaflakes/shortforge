"""Module Musique : installation de la création de musique (moteur et versions).

La musique est créée sur l'ordinateur par **ACE-Step 1.5**
(https://github.com/ace-step/ACE-Step-1.5, licence MIT : les morceaux créés
peuvent servir librement, y compris dans des vidéos monétisées). Tout
s'installe à la demande, dans le dossier des modèles (« modeles/musique ») :

- le **moteur** : la bibliothèque de calcul PyTorch et le code d'ACE-Step.
  Trop gros pour être fournis avec l'application (environ 3,5 Go avec une
  carte NVIDIA), ils sont installés par pip dans un dossier à part
  (« moteur/lib »), utilisé seulement par le processus qui crée la musique
  (music_worker.py). La variante de PyTorch dépend de l'ordinateur : carte
  NVIDIA récente (CUDA 12.8) ou plus ancienne (CUDA 12.6), puce Apple, ou
  processeur seul. Le code d'ACE-Step vient de GitHub, à une version figée
  et testée (« moteur/ace-step »).
- les **versions** du modèle : des fichiers de poids téléchargés depuis
  Hugging Face (« checkpoints »). Une version, c'est un modèle qui crée le
  son (le « DiT »), un « compositeur » (un modèle de langage qui prépare la
  structure du morceau) et des pièces communes (VAE, lecture du texte). Une
  pièce commune à plusieurs versions n'est téléchargée qu'une fois. Les
  versions « détaillées » utilisent le DiT « SFT » d'ACE-Step : 50 étapes au
  lieu de 8, et un guidage qui suit mieux la description ; plus lentes,
  elles ne sont jamais « Conseillées ».

Les versions proposées dépendent de l'ordinateur (`detect_hardware`) : la
mémoire de la carte graphique (sur Mac, la moitié de la mémoire vive, que la
puce partage) décide de ce qui peut tourner. Sans carte adaptée, la version
Turbo tourne sur le processeur, lentement, si l'ordinateur a au moins 16 Go
de mémoire vive.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import acceleration, models
from .awake import keep_awake

ENGINE_ID = "moteur"

# Version d'ACE-Step 1.5 utilisée (testée avec l'application), et PyTorch.
ACESTEP_COMMIT = "ca1e85fe9430179831e6bc6be790c332190a3866"
ACESTEP_ARCHIVE = f"https://codeload.github.com/ace-step/ACE-Step-1.5/zip/{ACESTEP_COMMIT}"
ACESTEP_ARCHIVE_MB = 10
TORCH_VERSION = "2.7.1"
TORCH_INDEX = "https://download.pytorch.org/whl/"

# Bibliothèques du moteur : seulement ce qui sert à créer la musique (pas
# l'entraînement, ni l'interface d'ACE-Step). Versions alignées sur ACE-Step.
ENGINE_PACKAGES = (
    "transformers>=4.51.0,<4.58.0",
    "diffusers>=0.37.0",
    "accelerate>=1.12.0",
    "einops>=0.8.1",
    "vector-quantize-pytorch>=1.27.15",
    "soundfile>=0.13.1",
    "loguru>=0.7.3",
    "scipy>=1.10.1",
    "numba>=0.63.1",
    "safetensors",
    "toml",
    "pyyaml",
    "tqdm",
    "huggingface_hub",
    "diskcache",
    "pytorch-wavelets>=1.3.0",
    "pywavelets>=1.9.0",
    "numpy",
)

# Variantes de PyTorch : paquets propres à chacune, et taille approximative de
# tout le moteur à télécharger (Mo), pour la barre de progression.
TORCH_FLAVORS = {
    # Carte NVIDIA récente (GeForce RTX 20 et suivantes) : CUDA 12.8.
    "cu128": ((f"torch=={TORCH_VERSION}+cu128", f"torchaudio=={TORCH_VERSION}+cu128",
               "torchao>=0.16.0,<0.17.0"), {"win32": 3600, "linux": 4300}),
    # Carte NVIDIA plus ancienne (GeForce GTX 10 et 16) : CUDA 12.6.
    "cu126": ((f"torch=={TORCH_VERSION}+cu126", f"torchaudio=={TORCH_VERSION}+cu126",
               "torchao>=0.16.0,<0.17.0"), {"win32": 3000, "linux": 3900}),
    "cpu": ((f"torch=={TORCH_VERSION}+cpu", f"torchaudio=={TORCH_VERSION}+cpu",
             "torchao>=0.16.0,<0.17.0"), {"win32": 550, "linux": 500}),
    # Mac à puce Apple : PyTorch (puce graphique « MPS ») et MLX, la bibliothèque
    # de calcul d'Apple, qu'ACE-Step utilise pour aller plus vite.
    "mac": (("torch>=2.9.1,<2.11", "torchaudio>=2.9.1,<2.11", "mlx>=0.25.2", "mlx-lm>=0.20.0"),
            {"darwin": 450}),
}

HF_REPO = "ACE-Step/Ace-Step1.5"  # dépôt principal : DiT Turbo, VAE, lecture du texte, compositeur 1.7B

MIN_CARD_GB = 4  # carte graphique : mémoire nécessaire, au moins
MIN_CPU_RAM_GB = 15  # processeur seul : mémoire vive nécessaire (« 16 Go » annoncés)


class MusicError(Exception):
    """Message pour l'utilisateur."""


# --------------------------------------------------------------------------
# Versions du modèle et pièces à télécharger
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Component:
    """Un dossier de « checkpoints » : un dépôt Hugging Face entier, ou un
    sous-dossier du dépôt principal. `name` est le nom qu'attend ACE-Step."""

    name: str
    repo: str
    folder: str  # sous-dossier du dépôt ("" : le dépôt entier)
    size_mb: int


COMPONENTS = {c.name: c for c in (
    Component("vae", HF_REPO, "vae", 338),
    Component("Qwen3-Embedding-0.6B", HF_REPO, "Qwen3-Embedding-0.6B", 1207),
    Component("acestep-v15-turbo", HF_REPO, "acestep-v15-turbo", 4792),
    Component("acestep-5Hz-lm-0.6B", "ACE-Step/acestep-5Hz-lm-0.6B", "", 1370),
    Component("acestep-5Hz-lm-1.7B", HF_REPO, "acestep-5Hz-lm-1.7B", 3753),
    Component("acestep-5Hz-lm-4B", "ACE-Step/acestep-5Hz-lm-4B", "", 8430),
    Component("acestep-v15-xl-turbo", "ACE-Step/acestep-v15-xl-turbo", "", 19960),
    Component("acestep-v15-sft", "ACE-Step/acestep-v15-sft", "", 4792),
    Component("acestep-v15-xl-sft", "ACE-Step/acestep-v15-xl-sft", "", 19953),
)}
SHARED = ("vae", "Qwen3-Embedding-0.6B")  # pièces de toutes les versions


@dataclass(frozen=True)
class MusicVersion:
    id: str
    name: str
    description: str
    dit: str  # modèle qui crée le son
    lm: str  # compositeur
    min_gb: float  # mémoire de carte graphique nécessaire (Go)
    detailed: bool = False  # DiT « SFT » : réglages ci-dessous (ceux que conseille ACE-Step)

    @property
    def settings(self) -> dict:
        """Étapes de calcul, guidage et « shift » du DiT : ceux de l'interface
        d'ACE-Step (un « shift » de 3 bâtit d'abord la structure du morceau,
        puis les détails ; Turbo n'utilise pas le guidage)."""
        return {"steps": 50 if self.detailed else 8, "guidance": 7.0, "shift": 3.0}

    @property
    def components(self) -> tuple[str, ...]:
        return SHARED + (self.dit, self.lm)


VERSIONS = (
    MusicVersion("turbo", "ACE-Step Turbo",
                 "Rapide, avec un très bon son. Convient à la plupart des ordinateurs.",
                 "acestep-v15-turbo", "acestep-5Hz-lm-0.6B", MIN_CARD_GB),
    MusicVersion("detaillee", "ACE-Step Détaillée",
                 "Plus de détails, et la description mieux suivie : 50 étapes de calcul au lieu de 8, "
                 "donc beaucoup plus lente que Turbo.",
                 "acestep-v15-sft", "acestep-5Hz-lm-0.6B", 8, detailed=True),
    MusicVersion("xl", "ACE-Step XL",
                 "Un modèle deux fois plus gros : un son plus riche et plus précis.",
                 "acestep-v15-xl-turbo", "acestep-5Hz-lm-1.7B", 16),
    MusicVersion("xl-detaillee", "ACE-Step XL Détaillée",
                 "La version XL, en plus détaillé : 50 étapes de calcul au lieu de 8, "
                 "donc beaucoup plus lente que XL.",
                 "acestep-v15-xl-sft", "acestep-5Hz-lm-1.7B", 16, detailed=True),
    MusicVersion("xl-max", "ACE-Step XL Max",
                 "La meilleure qualité : un compositeur plus puissant, des morceaux mieux construits.",
                 "acestep-v15-xl-turbo", "acestep-5Hz-lm-4B", 24),
)


def get_version(version_id: str) -> MusicVersion:
    for version in VERSIONS:
        if version.id == version_id:
            return version
    raise KeyError(version_id)


# --------------------------------------------------------------------------
# Ordinateur : carte graphique, puce Apple ou processeur
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Hardware:
    kind: str  # « nvidia », « apple », « cpu », ou "" : la musique ne peut pas être créée ici
    name: str  # nom de la carte graphique, « Puce Apple » ou « Processeur »
    memory_gb: float  # mémoire utilisable (voir le début du fichier)
    torch: str  # variante de PyTorch (TORCH_FLAVORS), "" si aucune
    reason: str = ""  # pourquoi la musique ne peut pas être créée ici

    def to_dict(self) -> dict:
        return {"kind": self.kind, "name": self.name, "memory_gb": self.memory_gb, "reason": self.reason}


def detect_hardware() -> Hardware:
    machine = platform.machine().lower()
    ram = acceleration.system_memory_gb()
    if sys.platform == "darwin":
        if machine != "arm64":
            return Hardware("", "Mac Intel", 0, "", "Il faut un Mac à puce Apple (M1 ou plus récent).")
        return Hardware("apple", "Puce Apple", round(ram / 2, 1), "mac")
    if machine not in ("x86_64", "amd64") or not (sys.platform == "win32" or sys.platform.startswith("linux")):
        return Hardware("", "Processeur", 0, "", "Cet ordinateur n'est pas pris en charge.")
    cards = [c for c in acceleration.nvidia_cards() if c.compute >= (5, 0) and c.memory_gb >= MIN_CARD_GB - 0.5]
    if cards:
        card = max(cards, key=lambda c: c.memory_gb)
        return Hardware("nvidia", card.name, card.memory_gb, "cu128" if card.compute >= (7, 5) else "cu126")
    if ram >= MIN_CPU_RAM_GB:
        return Hardware("cpu", "Processeur", ram, "cpu")
    return Hardware("", "Processeur", ram, "",
                    "Il faut une carte graphique NVIDIA (4 Go de mémoire ou plus), un Mac à puce Apple, "
                    "ou au moins 16 Go de mémoire vive.")


def blocker(hardware: Hardware) -> str:
    """Pourquoi la musique ne peut pas être installée ici ("" si elle le peut)."""
    if hardware.reason:
        return hardware.reason
    python = tuple(sys.version_info[:2])
    if python not in ((3, 11), (3, 12)):
        return (f"La musique a besoin de Python 3.11 ou 3.12 (ici : Python {python[0]}.{python[1]}). "
                "Installez Python 3.12, supprimez le dossier « .venv » de l'application, puis relancez-la.")
    if importlib.util.find_spec("pip") is None:
        return "L'outil d'installation pip est introuvable : réinstallez l'application."
    return ""


def fit(version: MusicVersion, hardware: Hardware) -> str:
    """Cette version sur cet ordinateur : « ok », « lent » (processeur seul),
    « trop_lourd » ou « impossible »."""
    if not hardware.kind:
        return "impossible"
    if hardware.kind == "cpu":
        return "lent" if version.id == "turbo" else "trop_lourd"
    return "ok" if hardware.memory_gb >= version.min_gb - 0.5 else "trop_lourd"


def recommended_version(hardware: Hardware) -> Optional[MusicVersion]:
    """La version conseillée : la meilleure qui tourne sur cet ordinateur (une
    version détaillée, bien plus lente, reste un choix de l'utilisateur)."""
    usable = [v for v in VERSIONS if not v.detailed and fit(v, hardware) in ("ok", "lent")]
    return usable[-1] if usable else None


# --------------------------------------------------------------------------
# Dossiers et état de l'installation
# --------------------------------------------------------------------------


def music_root() -> Path:
    return models.MODELS_DIR / "musique"


def engine_dir() -> Path:
    return music_root() / ENGINE_ID


def checkpoints_dir() -> Path:
    return music_root() / "checkpoints"


def lib_dir() -> Path:
    """Bibliothèques du moteur (PyTorch…)."""
    return engine_dir() / "lib"


def acestep_dir() -> Path:
    """Code d'ACE-Step (le dossier qui contient le paquet « acestep »)."""
    return engine_dir() / "ace-step"


def engine_packages(flavor: str) -> list[str]:
    return list(TORCH_FLAVORS[flavor][0]) + list(ENGINE_PACKAGES)


def _lib_signature(flavor: str) -> dict:
    """Ce qui doit correspondre pour que les bibliothèques installées servent :
    variante de PyTorch, version de Python et liste des paquets."""
    packages = "\n".join(engine_packages(flavor))
    return {"torch": flavor, "python": "{}.{}".format(*sys.version_info[:2]),
            "paquets": hashlib.sha256(packages.encode()).hexdigest()[:16]}


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def lib_ready(flavor: str) -> bool:
    return bool(flavor) and _read_json(lib_dir() / "installation.json") == _lib_signature(flavor)


def acestep_ready() -> bool:
    return _read_json(acestep_dir() / "installation.json").get("commit") == ACESTEP_COMMIT


def engine_ready(hardware: Hardware) -> bool:
    return lib_ready(hardware.torch) and acestep_ready()


def engine_installed() -> bool:
    """Un moteur est-il sur le disque (même à refaire) ?"""
    return engine_dir().is_dir()


def component_ready(name: str) -> bool:
    # Le dossier final n'est créé qu'une fois tous ses fichiers téléchargés.
    return (checkpoints_dir() / name).is_dir()


def version_ready(version: MusicVersion, hardware: Hardware) -> bool:
    return engine_ready(hardware) and all(component_ready(c) for c in version.components)


def engine_download_mb(hardware: Hardware) -> int:
    """Ce qu'il reste à télécharger pour le moteur (Mo, approximatif)."""
    if not hardware.torch:
        return 0
    size = 0
    if not lib_ready(hardware.torch):
        sizes = TORCH_FLAVORS[hardware.torch][1]
        size += sizes.get(sys.platform, max(sizes.values()))
    if not acestep_ready():
        size += ACESTEP_ARCHIVE_MB
    return size


def download_mb(version: MusicVersion, hardware: Hardware) -> int:
    """Ce qu'il reste à télécharger pour utiliser cette version (Mo)."""
    pieces = sum(COMPONENTS[c].size_mb for c in set(version.components) if not component_ready(c))
    return pieces + engine_download_mb(hardware)


# --------------------------------------------------------------------------
# Installation du moteur : pip, avec une barre de progression
# --------------------------------------------------------------------------

_PROGRESS = re.compile(r"^Progress (\d+) of (\d+)")
_DOWNLOADING = re.compile(r"^\s*Downloading \S+ \(([\d.]+) (kB|MB|GB)\)")
_UNITS = {"kB": 1e3, "MB": 1e6, "GB": 1e9}


def _pip_version() -> tuple[int, ...]:
    try:
        from pip import __version__
    except ImportError:
        return (0,)
    return tuple(int(part) for part in re.findall(r"\d+", __version__)[:2])


def python_exe() -> str:
    """Le Python de l'application, pour lancer pip et le processus de calcul.
    Sous Windows, l'application tourne avec pythonw.exe (sans fenêtre noire) :
    python.exe, juste à côté, est préféré pour les processus dont on lit la
    sortie (ils sont lancés sans fenêtre de toute façon)."""
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe" and (executable.parent / "python.exe").is_file():
        return str(executable.parent / "python.exe")
    return sys.executable


def pip_command(flavor: str, target: Path, requirements: Path) -> list[str]:
    """Commande pip qui installe le moteur dans `target`. « --progress-bar
    raw » (pip 24.1 et suivants) écrit l'avancement de chaque fichier."""
    command = [
        python_exe(), "-m", "pip", "install",
        "--target", str(target),
        "--requirement", str(requirements),
        "--only-binary", ":all:",  # jamais de compilation : des paquets tout prêts
        "--no-compile",  # pas de fichiers .pyc (chemins plus courts sous Windows)
        "--no-cache-dir",  # pas de copie de PyTorch (plusieurs Go) dans le cache de pip
        "--disable-pip-version-check", "--no-input", "--no-warn-script-location",
        "--progress-bar", "raw" if _pip_version() >= (24, 1) else "off",
    ]
    if flavor != "mac":
        command += ["--extra-index-url", TORCH_INDEX + flavor]
    return command


class PipProgress:
    """Lit ce qu'écrit pip et compte les octets téléchargés : « Progress x of y »
    (avancement du fichier en cours, avec « --progress-bar raw ») ou, avec un
    pip ancien, « Downloading paquet.whl (3.8 MB) » (le fichier annoncé juste
    avant est alors fini)."""

    def __init__(self, raw: bool) -> None:
        self.raw = raw
        self.done = 0  # fichiers terminés
        self.current = 0  # fichier en cours
        self.announced = 0  # taille annoncée du fichier en cours (pip ancien)

    def feed(self, line: str) -> None:
        if self.raw:
            match = _PROGRESS.match(line)
            if match:
                current, total = int(match.group(1)), int(match.group(2))
                if total and current >= total:
                    self.done += total
                    self.current = 0
                else:
                    self.current = current
            return
        match = _DOWNLOADING.match(line)
        if match or line.startswith("Installing collected packages"):
            self.done += self.announced
            self.announced = int(float(match.group(1)) * _UNITS[match.group(2)]) if match else 0

    @property
    def bytes(self) -> int:
        return self.done + self.current


def _run_pip(command: list[str], on_bytes: Callable[[int], None], cancel: threading.Event,
             log: Path) -> None:
    """Lance pip, transmet l'avancement, et l'arrête si l'utilisateur annule."""
    progress = PipProgress(raw="raw" in command)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", env=env, creationflags=flags)
    watcher = threading.Thread(target=_stop_when_cancelled, args=(process, cancel), daemon=True)
    watcher.start()
    last = 0
    with open(log, "w", encoding="utf-8") as journal:
        for line in process.stdout:
            if not line.startswith("Progress "):
                journal.write(line)
            progress.feed(line)
            if progress.bytes != last:
                on_bytes(progress.bytes - last)
                last = progress.bytes
    code = process.wait()
    if cancel.is_set():
        raise models.DownloadCancelled()
    if code != 0:
        raise MusicError(_pip_failure(log))


def _stop_when_cancelled(process: subprocess.Popen, cancel: threading.Event) -> None:
    while process.poll() is None:
        if cancel.wait(0.3):
            process.kill()
            return


def _pip_failure(log: Path) -> str:
    """Message d'erreur de pip, en clair pour l'utilisateur."""
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if "No space left" in text or "Errno 28" in text:
        return "Plus assez d'espace sur le disque."
    if any(word in text for word in ("Could not fetch", "ConnectionError", "Max retries", "Network is unreachable",
                                     "Read timed out")):
        return "Impossible de télécharger le moteur de musique. Vérifiez votre connexion Internet et réessayez."
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("ERROR")]
    detail = lines[-1].removeprefix("ERROR:").strip() if lines else "erreur inconnue"
    return f"L'installation du moteur de musique a échoué ({detail[:300]})."


def _install_lib(flavor: str, tmp: Path, add_bytes: Callable[[int], None], cancel: threading.Event) -> None:
    """Installe les bibliothèques du moteur (dossier « lib »)."""
    work = tmp / "lib"
    shutil.rmtree(work, ignore_errors=True)  # pip ne sait pas reprendre : on recommence
    work.mkdir(parents=True)
    requirements = tmp / "paquets.txt"
    requirements.write_text("\n".join(engine_packages(flavor)) + "\n", encoding="utf-8")
    _run_pip(pip_command(flavor, work, requirements), add_bytes, cancel, tmp / "pip.log")
    (work / "installation.json").write_text(json.dumps(_lib_signature(flavor)), encoding="utf-8")
    shutil.rmtree(lib_dir(), ignore_errors=True)
    lib_dir().parent.mkdir(parents=True, exist_ok=True)
    os.replace(work, lib_dir())


def _install_acestep(tmp: Path, add_bytes: Callable[[int], None], cancel: threading.Event) -> None:
    """Télécharge le code d'ACE-Step (version figée) et en garde le dossier « acestep »."""
    archive = tmp / f"ace-step-{ACESTEP_COMMIT[:12]}.zip"
    models._download_file(ACESTEP_ARCHIVE, archive, add_bytes, cancel)
    work = tmp / "ace-step"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            parts = Path(member.filename).parts
            # « ACE-Step-1.5-<commit>/acestep/… » : seul le paquet « acestep » sert,
            # sans ses tests ni l'interface Gradio.
            if len(parts) < 3 or parts[1] != "acestep" or member.is_dir():
                continue
            relative = Path(*parts[1:])
            if relative.name.endswith("_test.py") or relative.parts[1:2] == ("ui",):
                continue
            if ".." in relative.parts:
                continue
            dest = work / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as data, open(dest, "wb") as out:
                shutil.copyfileobj(data, out)
    if not (work / "acestep" / "inference.py").is_file():
        raise MusicError("Le code d'ACE-Step téléchargé est incomplet : réessayez.")
    (work / "installation.json").write_text(json.dumps({"commit": ACESTEP_COMMIT}), encoding="utf-8")
    archive.unlink(missing_ok=True)
    shutil.rmtree(acestep_dir(), ignore_errors=True)
    acestep_dir().parent.mkdir(parents=True, exist_ok=True)
    os.replace(work, acestep_dir())


# --------------------------------------------------------------------------
# Téléchargement des pièces d'une version (Hugging Face)
# --------------------------------------------------------------------------


def _component_files(component: Component) -> list[tuple[str, Optional[int]]]:
    """Fichiers d'une pièce sur Hugging Face : (chemin dans le dépôt, taille)."""
    path = f"/{urllib.parse.quote(component.folder)}" if component.folder else ""
    with models._open(f"{models.HF_URL}/api/models/{component.repo}/tree/main{path}?recursive=true") as response:
        entries = json.load(response)
    files = []
    for entry in entries:
        name = entry.get("path", "")
        if entry.get("type") != "file" or Path(name).name in (".gitattributes", "README.md"):
            continue
        files.append((name, (entry.get("lfs") or {}).get("size") or entry.get("size")))
    if not any(name.endswith(".safetensors") for name, _ in files):
        raise MusicError(f"Le dépôt {component.repo} ne contient pas le modèle attendu.")
    return files


def _download_component(component: Component, add_bytes: Callable[[int], None],
                        cancel: threading.Event) -> None:
    final = checkpoints_dir() / component.name
    tmp = checkpoints_dir() / f"{component.name}.telechargement"
    tmp.mkdir(parents=True, exist_ok=True)
    for path, size in _component_files(component):
        relative = Path(path).relative_to(component.folder) if component.folder else Path(path)
        if ".." in relative.parts:
            continue
        dest = tmp / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{models.HF_URL}/{component.repo}/resolve/main/{urllib.parse.quote(path)}"
        models._download_file(url, dest, add_bytes, cancel, size=size)
    os.replace(tmp, final)


# --------------------------------------------------------------------------
# Gestionnaire : une installation à la fois
# --------------------------------------------------------------------------


class MusicBusy(Exception):
    pass


class MusicDownloads:
    """Installe une version (et le moteur s'il manque, ou s'il est à refaire),
    une seule à la fois ; la supprime ; décrit l'état de chaque version."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: Optional[models.DownloadState] = None
        self._hardware: Optional[Hardware] = None

    def hardware(self) -> Hardware:
        if self._hardware is None:
            self._hardware = detect_hardware()
        return self._hardware

    def state(self) -> Optional[models.DownloadState]:
        return self._state

    def busy(self) -> bool:
        state = self._state
        return state is not None and state.status == "en_cours"

    def start(self, version_id: str) -> models.DownloadState:
        version = get_version(version_id)
        hardware = self.hardware()
        reason = blocker(hardware)
        if reason:
            raise MusicError(reason)
        if fit(version, hardware) not in ("ok", "lent"):
            raise MusicError("Cette version est trop lourde pour cet ordinateur.")
        with self._lock:
            current = self._state
            if current is not None and current.status == "en_cours":
                if current.model_id == version_id:
                    return current
                raise MusicBusy("Une autre version de la musique est en cours de téléchargement.")
            state = models.DownloadState(model_id=version_id, total=download_mb(version, hardware) * 1_000_000)
            self._state = state
        threading.Thread(target=self._run, args=(version, hardware, state), daemon=True).start()
        return state

    def cancel(self, version_id: str) -> None:
        state = self._state
        if state is not None and state.model_id == version_id:
            state.cancel.set()

    def _run(self, version: MusicVersion, hardware: Hardware, state: models.DownloadState) -> None:
        with keep_awake("téléchargement de la musique"):
            try:
                self._install(version, hardware, state)
                state.status = "termine"
            except models.DownloadCancelled:
                state.status = "annule"
            except Exception as exc:  # réseau coupé, disque plein, pip…
                state.status = "erreur"
                state.error = str(exc) if isinstance(exc, MusicError) else models._friendly_error(exc)
            finally:
                state.done.set()

    def _install(self, version: MusicVersion, hardware: Hardware, state: models.DownloadState) -> None:
        def add_bytes(count: int) -> None:
            # La taille du moteur n'est qu'estimée : la barre ne dépasse pas 99 %.
            state.downloaded = min(state.downloaded + count, int(state.total * 0.99))

        tmp = music_root() / f"{ENGINE_ID}.telechargement"
        if not lib_ready(hardware.torch):
            tmp.mkdir(parents=True, exist_ok=True)
            _install_lib(hardware.torch, tmp, add_bytes, state.cancel)
        if not acestep_ready():
            tmp.mkdir(parents=True, exist_ok=True)
            _install_acestep(tmp, add_bytes, state.cancel)
        shutil.rmtree(tmp, ignore_errors=True)
        for name in dict.fromkeys(version.components):  # dans l'ordre, sans doublon
            if not component_ready(name):
                _download_component(COMPONENTS[name], add_bytes, state.cancel)

    def delete(self, version_id: str) -> None:
        """Supprime les pièces de cette version qui ne servent à aucune autre
        version installée."""
        version = get_version(version_id)
        self._stop_download()
        others = {c for v in VERSIONS if v.id != version.id and all(component_ready(n) for n in v.components)
                  for c in v.components}
        for name in set(version.components) - others:
            shutil.rmtree(checkpoints_dir() / name, ignore_errors=True)
            shutil.rmtree(checkpoints_dir() / f"{name}.telechargement", ignore_errors=True)
        # Plus aucune version : le moteur et les fichiers de travail aussi.
        if not any(component_ready(c) for v in VERSIONS for c in (v.dit, v.lm)):
            self.delete_engine()

    def delete_engine(self) -> None:
        self._stop_download()
        shutil.rmtree(engine_dir(), ignore_errors=True)
        shutil.rmtree(music_root() / f"{ENGINE_ID}.telechargement", ignore_errors=True)

    def _stop_download(self) -> None:
        state = self._state
        if state is not None and state.status == "en_cours":
            state.cancel.set()
            state.done.wait(10)
        self._state = None

    def describe(self) -> dict:
        """État de la musique sur cet ordinateur, pour l'interface."""
        hardware = self.hardware()
        recommended = recommended_version(hardware)
        state = self._state
        versions = []
        for version in VERSIONS:
            ready = version_ready(version, hardware)
            item = {
                "id": version.id,
                "name": version.name,
                "description": version.description,
                "fit": fit(version, hardware),
                "detailed": version.detailed,
                "recommended": recommended is not None and version.id == recommended.id,
                "installed": ready,
                "size_mb": sum(COMPONENTS[c].size_mb for c in set(version.components)),
                "download_mb": 0 if ready else download_mb(version, hardware),
                "status": "installe" if ready else "absent",
                "progress": 0.0,
                "error": "",
            }
            if state is not None and state.model_id == version.id and state.status in ("en_cours", "erreur"):
                item["status"] = state.status
                item["progress"] = min(state.downloaded / state.total, 1.0) if state.total else 0.0
                item["error"] = state.error
            versions.append(item)
        return {
            "hardware": hardware.to_dict(),
            "blocker": blocker(hardware),
            "engine": {"installed": engine_installed(), "ready": engine_ready(hardware),
                       "download_mb": engine_download_mb(hardware)},
            "versions": versions,
        }
