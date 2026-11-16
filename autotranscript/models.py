"""Catalogue des modèles et téléchargement.

Les modèles sont téléchargés une seule fois puis rangés dans le dossier
« modeles » de l'application. Ensuite, tout fonctionne sans Internet.

Le même catalogue sert aux deux moteurs de transcription (acceleration.py) :
les modèles Whisper au format CTranslate2 (faster-whisper, dossier
« modeles/<modèle> ») ou au format MLX pour les Mac à puce Apple (dossier
« modeles/<modèle>-mlx »). Le catalogue contient aussi la séparation des voix
et, sous Windows avec une carte NVIDIA, l'« Accélération NVIDIA » : les
bibliothèques cuBLAS et cuDNN, téléchargées depuis PyPI et extraites dans
« modeles/acceleration-nvidia ».
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import ssl
import tarfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import acceleration
from .awake import keep_awake

ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.environ.get("AUTOTRANSCRIPT_MODELS_DIR", ROOT_DIR / "modeles"))

HF_URL = "https://huggingface.co"
SHERPA_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
PYPI_URL = "https://pypi.org/pypi"

# Fichiers nécessaires à faster-whisper dans un dépôt Hugging Face.
WHISPER_FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json")
WHISPER_PREFIXES = ("vocabulary.",)
# Fichiers nécessaires à mlx-whisper (config.json et weights.safetensors ou weights.npz).
MLX_FILES = ("config.json",)
MLX_PREFIXES = ("weights.",)

DIARIZATION_ID = "separation-voix"
NVIDIA_ID = "acceleration-nvidia"


@dataclass(frozen=True)
class CatalogModel:
    id: str
    name: str
    description: str
    size_mb: int
    kind: str  # "whisper", "diarization" ou "cuda" (accélération NVIDIA)
    repo: str = ""  # dépôt Hugging Face (modèles Whisper, format CTranslate2)
    mlx_repo: str = ""  # dépôt Hugging Face du même modèle au format MLX (Mac à puce Apple)
    recommended: bool = False
    # Sait traduire en anglais. Whisper Large V3 Turbo n'a pas appris à
    # traduire : il recopie la langue parlée.
    translates: bool = True


CATALOG: tuple[CatalogModel, ...] = (
    CatalogModel(
        id="large-v3-turbo",
        name="Whisper Large V3 Turbo",
        description="Le meilleur compromis : très précis et rapide.",
        size_mb=1620,
        kind="whisper",
        repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        mlx_repo="mlx-community/whisper-large-v3-turbo",
        recommended=True,
        translates=False,
    ),
    CatalogModel(
        id="large-v3",
        name="Whisper Large V3",
        description="Le plus précis, mais nettement plus lent.",
        size_mb=3090,
        kind="whisper",
        repo="Systran/faster-whisper-large-v3",
        mlx_repo="mlx-community/whisper-large-v3-mlx",
    ),
    CatalogModel(
        id="medium",
        name="Whisper Medium",
        description="Bonne précision, vitesse moyenne.",
        size_mb=1530,
        kind="whisper",
        repo="Systran/faster-whisper-medium",
        mlx_repo="mlx-community/whisper-medium-mlx",
    ),
    CatalogModel(
        id="small",
        name="Whisper Small",
        description="Rapide, précision correcte.",
        size_mb=485,
        kind="whisper",
        repo="Systran/faster-whisper-small",
        mlx_repo="mlx-community/whisper-small-mlx",
    ),
    CatalogModel(
        id="base",
        name="Whisper Base",
        description="Très rapide et léger, pour faire des essais.",
        size_mb=145,
        kind="whisper",
        repo="Systran/faster-whisper-base",
        mlx_repo="mlx-community/whisper-base-mlx",
    ),
    CatalogModel(
        id=DIARIZATION_ID,
        name="Séparation des voix",
        description=(
            "Permet de distinguer les personnes qui parlent (Personne 1, "
            "Personne 2…). Téléchargé automatiquement si besoin."
        ),
        size_mb=47,
        kind="diarization",
    ),
    CatalogModel(
        id=NVIDIA_ID,
        name="Accélération NVIDIA",
        # Bibliothèques NVIDIA cuBLAS et cuDNN, téléchargées depuis PyPI
        # (environ 2 Go sur le disque une fois installées).
        description="Plusieurs fois plus rapide avec votre carte graphique NVIDIA.",
        size_mb=1180,
        kind="cuda",
    ),
)

# Fichiers du modèle de séparation des voix (hébergés sur GitHub).
DIARIZATION_FILES = (
    # (adresse, nom du fichier final, fichier à extraire de l'archive)
    (
        f"{SHERPA_RELEASES}/speaker-segmentation-models/"
        "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
        "segmentation.onnx",
        "model.onnx",
    ),
    (
        f"{SHERPA_RELEASES}/speaker-recongition-models/nemo_en_titanet_small.onnx",
        "embedding.onnx",
        None,
    ),
)

# Bibliothèques NVIDIA pour CTranslate2 (CUDA 12, cuDNN 9) : paquets PyPI
# officiels de NVIDIA, dont seules les DLL sont gardées. Les versions sont
# figées : elles sont testées ensemble.
NVIDIA_WHEELS = (
    ("nvidia-cublas-cu12", "12.6.4.1"),
    ("nvidia-cudnn-cu12", "9.27.0.42"),
)
NVIDIA_PLATFORM = "win_amd64"


def get_model(model_id: str) -> CatalogModel:
    for model in CATALOG:
        if model.id == model_id:
            return model
    raise KeyError(model_id)


def model_dir(model_id: str) -> Path:
    """Dossier d'un modèle : les modèles Whisper au format MLX (Mac à puce
    Apple) ont leur propre dossier, pour ne pas se mélanger avec le format
    CTranslate2."""
    try:
        model = get_model(model_id)
    except KeyError:
        return MODELS_DIR / model_id
    if model.kind == "whisper" and acceleration.engine_name() == acceleration.ENGINE_MLX:
        return MODELS_DIR / f"{model_id}-mlx"
    return MODELS_DIR / model_id


def is_installed(model_id: str) -> bool:
    # Le dossier final n'est créé qu'une fois le téléchargement terminé.
    return model_dir(model_id).is_dir()


class DownloadCancelled(Exception):
    pass


class DownloadError(Exception):
    pass


# --------------------------------------------------------------------------
# Accès au réseau
# --------------------------------------------------------------------------


def _ssl_context() -> ssl.SSLContext:
    cafile = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if not cafile:
        try:
            import certifi

            cafile = certifi.where()
        except ImportError:
            cafile = None
    return ssl.create_default_context(cafile=cafile)


def _open(url: str, headers: Optional[dict] = None):
    request = urllib.request.Request(
        url, headers={"User-Agent": "auto-transcript/1.0", **(headers or {})}
    )
    return urllib.request.urlopen(request, timeout=60, context=_ssl_context())


def _list_repo_files(repo: str, wanted: Callable[[str], bool], required: Callable[[str], bool]) -> list[tuple[str, Optional[int]]]:
    """Liste les fichiers utiles d'un dépôt Hugging Face, avec leur taille.
    `wanted` : garder ce fichier ; `required` : au moins un fichier doit y répondre."""
    with _open(f"{HF_URL}/api/models/{repo}/tree/main") as response:
        entries = json.load(response)
    files = []
    for entry in entries:
        path = entry.get("path", "")
        if entry.get("type") != "file":
            continue
        if wanted(path):
            size = (entry.get("lfs") or {}).get("size") or entry.get("size")
            files.append((path, size))
    if not any(required(path) for path, _ in files):
        raise DownloadError(f"Le dépôt {repo} ne contient pas de modèle utilisable.")
    return files


def _list_whisper_files(repo: str) -> list[tuple[str, Optional[int]]]:
    """Fichiers d'un modèle au format CTranslate2 (faster-whisper)."""
    return _list_repo_files(
        repo, lambda path: path in WHISPER_FILES or path.startswith(WHISPER_PREFIXES),
        lambda path: path == "model.bin",
    )


def _list_mlx_files(repo: str) -> list[tuple[str, Optional[int]]]:
    """Fichiers d'un modèle au format MLX (mlx-whisper)."""
    return _list_repo_files(
        repo, lambda path: path in MLX_FILES or path.startswith(MLX_PREFIXES),
        lambda path: path.startswith(MLX_PREFIXES),
    )


def _expected_size(response, offset: int) -> Optional[int]:
    """Taille complète du fichier annoncée par le serveur (None si inconnue)."""
    if offset:  # reprise : « Content-Range: bytes 100-999/1000 »
        total = (response.headers.get("Content-Range") or "").rpartition("/")[2]
        return int(total) if total.isdigit() else None
    length = response.headers.get("Content-Length") or ""
    return int(length) if length.isdigit() else None


def _download_file(
    url: str,
    dest: Path,
    on_bytes: Callable[[int], None],
    cancel: threading.Event,
    size: Optional[int] = None,
) -> None:
    """Télécharge un fichier. Reprend là où il s'était arrêté si possible.
    `size` : taille attendue, si elle est connue d'avance.

    Une connexion coupée en cours de route ne provoque pas toujours d'erreur
    (le serveur semble simplement avoir fini) : la taille du fichier reçu est
    donc comparée à la taille attendue. Un fichier incomplet est gardé de
    côté (« .part ») et le prochain essai reprend là où il s'est arrêté."""
    if dest.exists():
        if not size or dest.stat().st_size == size:
            on_bytes(dest.stat().st_size)  # déjà téléchargé lors d'un essai précédent
            return
        dest.unlink()  # fichier incomplet laissé par une ancienne version : on le refait
    part = dest.with_name(dest.name + ".part")
    offset = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else None

    try:
        response = _open(url, headers)
    except urllib.error.HTTPError as exc:
        if exc.code != 416 or not offset:
            raise
        # Rien à reprendre : le fichier partiel est déjà complet, ou il est abîmé.
        if size and offset == size:
            on_bytes(offset)
            os.replace(part, dest)
            return
        part.unlink()
        return _download_file(url, dest, on_bytes, cancel, size)

    with response:
        if offset and response.status != 206:
            offset = 0  # le serveur ne sait pas reprendre : on recommence
        expected = _expected_size(response, offset) or size
        on_bytes(offset)
        with open(part, "ab" if offset else "wb") as out:
            while True:
                if cancel.is_set():
                    raise DownloadCancelled()
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                on_bytes(len(chunk))
    if expected and part.stat().st_size != expected:
        raise DownloadError(
            "Le téléchargement a été interrompu (connexion coupée) : "
            "réessayez, il reprendra là où il s'est arrêté."
        )
    os.replace(part, dest)


def _extract_member(archive: Path, member_name: str, dest: Path) -> None:
    """Extrait un seul fichier d'une archive .tar.bz2."""
    with tarfile.open(archive, "r:bz2") as tar:
        for member in tar.getmembers():
            if member.isfile() and Path(member.name).name == member_name:
                source = tar.extractfile(member)
                with source, open(dest, "wb") as out:
                    shutil.copyfileobj(source, out)
                return
    raise DownloadError(f"Fichier {member_name} introuvable dans l'archive.")


# --------------------------------------------------------------------------
# Accélération NVIDIA : bibliothèques cuBLAS et cuDNN, depuis PyPI
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Wheel:
    """Un paquet PyPI (fichier .whl, une archive zip) : adresse, taille, empreinte."""

    name: str
    filename: str
    url: str
    size: int
    sha256: str


def _pypi_wheel(name: str, version: str) -> Wheel:
    """Le fichier Windows 64 bits d'un paquet PyPI, à une version précise."""
    with _open(f"{PYPI_URL}/{name}/{version}/json") as response:
        info = json.load(response)
    for entry in info.get("urls", []):
        filename = entry.get("filename", "")
        if filename.endswith(f"-{NVIDIA_PLATFORM}.whl"):
            return Wheel(name, filename, entry["url"], int(entry.get("size") or 0),
                         str((entry.get("digests") or {}).get("sha256", "")))
    raise DownloadError(f"Le paquet {name} {version} n'existe pas pour Windows.")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_dlls(wheel: Path, dest: Path) -> list[str]:
    """Extrait les DLL d'un paquet NVIDIA (dossiers nvidia/<lib>/bin) à plat
    dans `dest`, sans les variantes « .alt » ni les en-têtes et autres fichiers."""
    names = []
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            path = member.filename
            if member.is_dir() or not path.lower().endswith(".dll") or "/bin/" not in path:
                continue
            if path.lower().endswith(".alt.dll"):
                continue
            name = Path(path).name
            with archive.open(member) as source, open(dest / name, "wb") as out:
                shutil.copyfileobj(source, out, 1024 * 1024)
            names.append(name)
    if not names:
        raise DownloadError(f"Aucune bibliothèque trouvée dans {wheel.name}.")
    return names


def _download_nvidia(tmp: Path, add_bytes: Callable[[int], None], set_total: Callable[[int], None],
                     cancel: threading.Event) -> None:
    """Télécharge les paquets NVIDIA, vérifie leur empreinte, en extrait les
    DLL, puis les supprime. Un paquet déjà extrait (fichier « .ok ») est
    passé : un téléchargement interrompu reprend où il en était."""
    wheels = [_pypi_wheel(name, version) for name, version in NVIDIA_WHEELS]
    set_total(sum(w.size for w in wheels))
    for wheel in wheels:
        marker = tmp / f"{wheel.name}.ok"
        if marker.exists():
            add_bytes(wheel.size)
            continue
        archive = tmp / wheel.filename
        _download_file(wheel.url, archive, add_bytes, cancel)
        if wheel.sha256 and _sha256(archive) != wheel.sha256:
            archive.unlink(missing_ok=True)
            raise DownloadError(f"Le fichier {wheel.filename} est abîmé : réessayez.")
        if cancel.is_set():
            raise DownloadCancelled()
        names = _extract_dlls(archive, tmp)
        archive.unlink(missing_ok=True)
        marker.write_text("\n".join(names), encoding="utf-8")


# --------------------------------------------------------------------------
# Gestionnaire de téléchargements (un fil d'exécution par modèle)
# --------------------------------------------------------------------------


@dataclass
class DownloadState:
    model_id: str
    downloaded: int = 0
    total: int = 0
    status: str = "en_cours"  # en_cours, erreur, annule
    error: str = ""
    cancel: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    # Arrêt demandé par une transcription annulée (et non par l'utilisateur
    # dans « Gérer les modèles… ») : ce qui est déjà reçu est gardé pour la prochaine fois.
    keep_partial: bool = False


class DownloadManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, DownloadState] = {}

    def state(self, model_id: str) -> Optional[DownloadState]:
        with self._lock:
            return self._states.get(model_id)

    def start(self, model_id: str) -> DownloadState:
        model = get_model(model_id)
        with self._lock:
            current = self._states.get(model_id)
            if current and current.status == "en_cours":
                return current
            state = DownloadState(model_id=model_id, total=model.size_mb * 1_000_000)
            self._states[model_id] = state
        threading.Thread(target=self._run, args=(model, state), daemon=True).start()
        return state

    def cancel(self, model_id: str) -> None:
        state = self.state(model_id)
        if state:
            state.cancel.set()

    def ensure(
        self,
        model_id: str,
        on_progress: Optional[Callable[[float], None]] = None,
        cancel: Optional[threading.Event] = None,
    ) -> Path:
        """Télécharge le modèle s'il manque et attend la fin (utilisé par les tâches)."""
        if is_installed(model_id):
            return model_dir(model_id)
        state = self.start(model_id)
        while not state.done.wait(0.5):
            if cancel is not None and cancel.is_set():
                state.keep_partial = True
                state.cancel.set()
            if on_progress and state.total:
                on_progress(min(state.downloaded / state.total, 1.0))
        if state.status != "termine":
            if state.status == "annule":
                raise DownloadCancelled()
            raise DownloadError(state.error or "Le téléchargement a échoué.")
        return model_dir(model_id)

    def _run(self, model: CatalogModel, state: DownloadState) -> None:
        with keep_awake("téléchargement d'un modèle"):  # pas de mise en veille pendant le téléchargement
            self._download(model, state)

    def _download(self, model: CatalogModel, state: DownloadState) -> None:
        tmp = partial_dir(model.id)
        try:
            tmp.mkdir(parents=True, exist_ok=True)

            def add_bytes(count: int) -> None:
                state.downloaded += count

            def set_total(total: int) -> None:
                if total:
                    state.total = total

            if model.kind == "whisper":
                mlx = acceleration.engine_name() == acceleration.ENGINE_MLX
                repo = model.mlx_repo if mlx and model.mlx_repo else model.repo
                files = _list_mlx_files(repo) if mlx and model.mlx_repo else _list_whisper_files(repo)
                if all(size for _, size in files):
                    set_total(sum(size for _, size in files))
                for path, size in files:
                    url = f"{HF_URL}/{repo}/resolve/main/{urllib.parse.quote(path)}"
                    _download_file(url, tmp / path, add_bytes, state.cancel, size=size)
            elif model.kind == "cuda":
                _download_nvidia(tmp, add_bytes, set_total, state.cancel)
            else:
                for url, final_name, member in DIARIZATION_FILES:
                    if (tmp / final_name).exists():
                        continue
                    if member:
                        archive = tmp / Path(urllib.parse.urlparse(url).path).name
                        _download_file(url, archive, add_bytes, state.cancel)
                        _extract_member(archive, member, tmp / final_name)
                        archive.unlink()
                    else:
                        _download_file(url, tmp / final_name, add_bytes, state.cancel)

            os.replace(tmp, model_dir(model.id))
            state.status = "termine"
        except DownloadCancelled:
            state.status = "annule"
            if not state.keep_partial:  # annulé par l'utilisateur : rien n'est gardé
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception as exc:  # réseau coupé, disque plein…
            state.status = "erreur"
            state.error = _friendly_error(exc)
        finally:
            state.done.set()

    def delete(self, model_id: str) -> Optional[str]:
        """Supprime le modèle du disque (un téléchargement en cours est d'abord
        arrêté). Renvoie une remarque pour l'utilisateur si la suppression
        doit attendre le prochain démarrage (fichiers en cours d'utilisation)."""
        get_model(model_id)  # vérifie que l'identifiant existe
        state = self.state(model_id)
        if state is not None and state.status == "en_cours":
            state.cancel.set()
            state.done.wait(10)  # le fichier en cours d'écriture est fermé avant la suppression
        folder = model_dir(model_id)
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(partial_dir(model_id), ignore_errors=True)
        with self._lock:
            self._states.pop(model_id, None)
        if folder.exists():
            # Des fichiers sont utilisés par l'application (bibliothèques NVIDIA
            # chargées) : Windows refuse de les supprimer. Ce sera fait au prochain démarrage.
            _flag_path(model_id).touch()
            return "Ces fichiers sont utilisés par l'application : ils seront supprimés au prochain démarrage."
        return None

    def describe(self) -> list[dict]:
        """État de tous les modèles, pour l'interface."""
        items = []
        for model in CATALOG:
            state = self.state(model.id)
            installed = is_installed(model.id)
            item = {
                "id": model.id,
                "name": model.name,
                "description": model.description,
                "size_mb": model.size_mb,
                "kind": model.kind,
                "recommended": model.recommended,
                "translates": model.kind == "whisper" and model.translates,
                "available": _available(model),  # utile sur cet ordinateur (sinon, caché)
                "installed": installed,
                "status": "installe" if installed else "absent",
                "progress": 0.0,
                "error": "",
                # Téléchargement commencé puis interrompu : il reprendra là où il s'est arrêté.
                "partial": not installed and partial_dir(model.id).is_dir(),
            }
            if installed and _flag_path(model.id).exists():
                item["status"] = "a_supprimer"  # supprimé au prochain démarrage
            if state and not installed and state.status in ("en_cours", "erreur"):
                item["status"] = state.status
                item["progress"] = (
                    min(state.downloaded / state.total, 1.0) if state.total else 0.0
                )
                item["error"] = state.error
            items.append(item)
        return items


def _available(model: CatalogModel) -> bool:
    """Ce modèle a-t-il un sens sur cet ordinateur ? L'accélération NVIDIA
    n'est proposée que sous Windows avec une carte NVIDIA."""
    if model.kind == "cuda":
        return acceleration.nvidia_supported()
    return True


def partial_dir(model_id: str) -> Path:
    """Dossier d'un téléchargement en cours ou interrompu (repris au prochain essai)."""
    return MODELS_DIR / f"{model_id}.telechargement"


PARTIAL_MAX_AGE_DAYS = 7


def remove_abandoned_downloads(max_age_days: float = PARTIAL_MAX_AGE_DAYS) -> None:
    """Supprime les téléchargements interrompus laissés de côté depuis plus de
    `max_age_days` jours (ils peuvent peser plusieurs Go). Appelé au démarrage."""
    import time

    limit = time.time() - max_age_days * 86400
    try:
        folders = list(MODELS_DIR.glob("*.telechargement"))
    except OSError:
        return
    for folder in folders:
        try:
            if not folder.is_dir():
                continue
            newest = max([folder.stat().st_mtime, *(p.stat().st_mtime for p in folder.rglob("*"))])
            if newest < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def _flag_path(model_id: str) -> Path:
    return MODELS_DIR / f"{model_id}.a-supprimer"


def remove_flagged() -> None:
    """Supprime les modèles dont la suppression a été remise au prochain
    démarrage (fichiers alors en cours d'utilisation)."""
    for flag in MODELS_DIR.glob("*.a-supprimer"):
        model_id = flag.name[: -len(".a-supprimer")]
        shutil.rmtree(MODELS_DIR / model_id, ignore_errors=True)
        if not (MODELS_DIR / model_id).exists():
            flag.unlink(missing_ok=True)


def nvidia_libraries_dir() -> Path:
    """Dossier des bibliothèques NVIDIA téléchargées (existe seulement une
    fois l'« Accélération NVIDIA » installée)."""
    return MODELS_DIR / NVIDIA_ID


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, DownloadError):
        return str(exc)
    if isinstance(exc, OSError) and getattr(exc, "errno", None) == 28:
        return "Plus assez d'espace sur le disque."
    if isinstance(exc, urllib.error.HTTPError):
        return f"Le serveur a refusé le téléchargement (erreur {exc.code})."
    if isinstance(exc, urllib.error.URLError):
        return "Impossible de se connecter. Vérifiez votre connexion Internet."
    return f"Le téléchargement a échoué : {exc}"
