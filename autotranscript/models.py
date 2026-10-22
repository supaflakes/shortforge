"""Catalogue des modèles et téléchargement.

Les modèles sont téléchargés une seule fois puis rangés dans le dossier
« modeles » de l'application. Ensuite, tout fonctionne sans Internet.
"""

from __future__ import annotations

import json
import os
import shutil
import ssl
import tarfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .awake import keep_awake

ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.environ.get("AUTOTRANSCRIPT_MODELS_DIR", ROOT_DIR / "modeles"))

HF_URL = "https://huggingface.co"
SHERPA_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"

# Fichiers nécessaires à faster-whisper dans un dépôt Hugging Face.
WHISPER_FILES = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json")
WHISPER_PREFIXES = ("vocabulary.",)

DIARIZATION_ID = "separation-voix"


@dataclass(frozen=True)
class CatalogModel:
    id: str
    name: str
    description: str
    size_mb: int
    kind: str  # "whisper" ou "diarization"
    repo: str = ""  # dépôt Hugging Face (modèles Whisper)
    recommended: bool = False


CATALOG: tuple[CatalogModel, ...] = (
    CatalogModel(
        id="large-v3-turbo",
        name="Whisper Large V3 Turbo",
        description="Le meilleur compromis : très précis et rapide.",
        size_mb=1620,
        kind="whisper",
        repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        recommended=True,
    ),
    CatalogModel(
        id="large-v3",
        name="Whisper Large V3",
        description="Le plus précis, mais nettement plus lent.",
        size_mb=3090,
        kind="whisper",
        repo="Systran/faster-whisper-large-v3",
    ),
    CatalogModel(
        id="medium",
        name="Whisper Medium",
        description="Bonne précision, vitesse moyenne.",
        size_mb=1530,
        kind="whisper",
        repo="Systran/faster-whisper-medium",
    ),
    CatalogModel(
        id="small",
        name="Whisper Small",
        description="Rapide, précision correcte.",
        size_mb=485,
        kind="whisper",
        repo="Systran/faster-whisper-small",
    ),
    CatalogModel(
        id="base",
        name="Whisper Base",
        description="Très rapide et léger, pour faire des essais.",
        size_mb=145,
        kind="whisper",
        repo="Systran/faster-whisper-base",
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


def get_model(model_id: str) -> CatalogModel:
    for model in CATALOG:
        if model.id == model_id:
            return model
    raise KeyError(model_id)


def model_dir(model_id: str) -> Path:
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


def _list_whisper_files(repo: str) -> list[tuple[str, Optional[int]]]:
    """Liste les fichiers utiles d'un dépôt Hugging Face, avec leur taille."""
    with _open(f"{HF_URL}/api/models/{repo}/tree/main") as response:
        entries = json.load(response)
    files = []
    for entry in entries:
        path = entry.get("path", "")
        if entry.get("type") != "file":
            continue
        if path in WHISPER_FILES or path.startswith(WHISPER_PREFIXES):
            size = (entry.get("lfs") or {}).get("size") or entry.get("size")
            files.append((path, size))
    if not any(path == "model.bin" for path, _ in files):
        raise DownloadError(f"Le dépôt {repo} ne contient pas de modèle utilisable.")
    return files


def _download_file(
    url: str,
    dest: Path,
    on_bytes: Callable[[int], None],
    cancel: threading.Event,
) -> None:
    """Télécharge un fichier. Reprend là où il s'était arrêté si possible."""
    if dest.exists():
        on_bytes(dest.stat().st_size)  # déjà téléchargé lors d'un essai précédent
        return
    part = dest.with_name(dest.name + ".part")
    offset = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else None

    with _open(url, headers) as response:
        if offset and response.status != 206:
            offset = 0  # le serveur ne sait pas reprendre : on recommence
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
        tmp = MODELS_DIR / f"{model.id}.telechargement"
        try:
            tmp.mkdir(parents=True, exist_ok=True)

            def add_bytes(count: int) -> None:
                state.downloaded += count

            if model.kind == "whisper":
                files = _list_whisper_files(model.repo)
                if all(size for _, size in files):
                    state.total = sum(size for _, size in files)
                for path, _ in files:
                    url = f"{HF_URL}/{model.repo}/resolve/main/{urllib.parse.quote(path)}"
                    _download_file(url, tmp / path, add_bytes, state.cancel)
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
            shutil.rmtree(tmp, ignore_errors=True)
        except Exception as exc:  # réseau coupé, disque plein…
            state.status = "erreur"
            state.error = _friendly_error(exc)
        finally:
            state.done.set()

    def delete(self, model_id: str) -> None:
        """Supprime le modèle du disque (un téléchargement en cours est d'abord arrêté)."""
        get_model(model_id)  # vérifie que l'identifiant existe
        state = self.state(model_id)
        if state is not None and state.status == "en_cours":
            state.cancel.set()
            state.done.wait(10)  # le fichier en cours d'écriture est fermé avant la suppression
        shutil.rmtree(model_dir(model_id), ignore_errors=True)
        shutil.rmtree(MODELS_DIR / f"{model_id}.telechargement", ignore_errors=True)
        with self._lock:
            self._states.pop(model_id, None)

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
                "installed": installed,
                "status": "installe" if installed else "absent",
                "progress": 0.0,
                "error": "",
            }
            if state and not installed and state.status in ("en_cours", "erreur"):
                item["status"] = state.status
                item["progress"] = (
                    min(state.downloaded / state.total, 1.0) if state.total else 0.0
                )
                item["error"] = state.error
            items.append(item)
        return items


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
