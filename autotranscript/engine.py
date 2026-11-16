"""Transcription avec Whisper.

Deux moteurs, choisis selon l'ordinateur (acceleration.py) :
  - faster-whisper (CTranslate2) : le processeur, ou la carte graphique NVIDIA
    si les bibliothèques NVIDIA sont là (« Accélération NVIDIA ») ;
  - mlx-whisper : la puce Apple des Mac récents, bien plus rapide que le processeur.

Les deux renvoient la même chose : les mots avec leurs horaires et la
confiance de Whisper, et la langue détectée.
"""

from __future__ import annotations

import gc
import importlib
import os
import threading
import traceback
import types
from bisect import bisect_right
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import acceleration, models
from .audio import SAMPLE_RATE
from .transcript import Word, clean_words


class TranscriptionCancelled(Exception):
    pass


# Ce qui fait le calcul, tel qu'affiché dans la page.
DEVICE_LABELS = {"cpu": "processeur", "cuda": "carte graphique NVIDIA", "mlx": "puce Apple (MLX)"}


def _cpu_threads() -> int:
    return max(1, min(os.cpu_count() or 4, 8))


def _cuda_available() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


# Messages d'erreur qui montrent que la carte graphique NVIDIA a lâché pendant
# le calcul (mémoire de la carte pleine, bibliothèque NVIDIA en échec…).
_GPU_FAILURES = ("cuda", "cublas", "cudnn", "out of memory")


def gpu_failure(exc: BaseException) -> bool:
    """L'erreur vient-elle de la carte graphique NVIDIA ? Le calcul peut alors
    être refait par le processeur."""
    text = f"{type(exc).__name__} {exc}".lower()
    return isinstance(exc, (RuntimeError, OSError)) and any(word in text for word in _GPU_FAILURES)


def _spread(start: float, end: float, text: str, segment: int) -> list[tuple]:
    """Pas d'horaire par mot : on répartit la durée du passage."""
    tokens = text.split()
    step = (end - start) / len(tokens)
    return [(start + k * step, start + (k + 1) * step, token, segment) for k, token in enumerate(tokens)]


class WhisperEngine:
    """faster-whisper. Garde le dernier modèle en mémoire pour ne pas le
    recharger à chaque fois."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model_id: Optional[str] = None
        self._model = None
        self.device = "cpu"
        # Pourquoi la carte graphique n'est pas utilisée (vide : rien à dire).
        # Calculé à la première demande seulement : la recherche de la carte
        # NVIDIA peut prendre du temps et ne doit pas retarder le démarrage.
        self._device_note: Optional[str] = None
        # Les bibliothèques NVIDIA étaient-elles là au dernier chargement ? Si
        # elles arrivent entre-temps (téléchargées depuis l'accueil), le modèle
        # est rechargé pour passer sur la carte graphique sans redémarrer.
        self._loaded_with_libraries = False

    @property
    def device_note(self) -> str:
        if self._device_note is None:
            self._update_note()
        return self._device_note or ""

    @device_note.setter
    def device_note(self, value: str) -> None:
        self._device_note = value

    def _update_note(self) -> None:
        libraries = models.nvidia_libraries_dir()
        if acceleration.nvidia_supported() and not acceleration.nvidia_libraries_ready(libraries):
            self.device_note = ("Carte graphique NVIDIA détectée : installez « Accélération NVIDIA » "
                                "(accueil, « Gérer les modèles… ») pour qu'elle fasse la transcription.")
        else:
            self.device_note = ""

    def load(self, model_id: str, path: Path, cpu: bool = False):
        """Charge le modèle (sur la carte NVIDIA si possible). `cpu` : sur le
        processeur, quoi qu'il arrive (la carte a lâché pendant un calcul)."""
        with self._lock:
            libraries = models.nvidia_libraries_dir()
            ready = acceleration.nvidia_libraries_ready(libraries)
            if (self._model_id == model_id and self._model is not None and ready == self._loaded_with_libraries
                    and (not cpu or self.device == "cpu")):
                return self._model
            self._model = None
            self._model_id = None
            gc.collect()

            # Bibliothèques NVIDIA téléchargées : à faire connaître à Windows
            # avant le premier chargement de CTranslate2.
            acceleration.prepare_nvidia_libraries(libraries)
            self._loaded_with_libraries = ready
            from faster_whisper import WhisperModel

            self._update_note()
            model = None
            if not cpu and _cuda_available():
                # Carte graphique NVIDIA : beaucoup plus rapide, mais il faut
                # les bibliothèques cuBLAS et cuDNN. On vérifie avec un essai.
                try:
                    model = WhisperModel(str(path), device="cuda", compute_type="float16")
                    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="en")
                    list(segments)
                    self.device = "cuda"
                    self.device_note = ""
                except Exception as exc:
                    traceback.print_exc()
                    model = None
                    if not self.device_note:
                        self.device_note = (f"La carte graphique NVIDIA n'a pas pu être utilisée ({exc}) : "
                                            "transcription par le processeur.")
            if model is None:
                model = WhisperModel(
                    str(path), device="cpu", compute_type="int8", cpu_threads=_cpu_threads()
                )
                self.device = "cpu"

            self._model = model
            self._model_id = model_id
            return model

    def unload(self, model_id: str) -> None:
        """Libère le modèle s'il est en mémoire (avant de le supprimer du disque)."""
        with self._lock:
            if self._model_id == model_id:
                self._model = None
                self._model_id = None
                gc.collect()

    def transcribe(
        self,
        model,
        audio: np.ndarray,
        language: Optional[str],
        on_progress: Callable[[float], None],
        cancel: threading.Event,
        hotwords: Optional[str] = None,
        translate: bool = False,
    ) -> tuple[list[Word], str]:
        """Renvoie les mots (avec leurs horaires) et la langue parlée.

        `hotwords` : noms et mots rares (le lexique de l'utilisateur), que
        Whisper écrit alors plus souvent correctement.
        `translate` : le texte est traduit en anglais par Whisper.
        """
        segments, info = model.transcribe(
            audio,
            language=language or None,
            task="translate" if translate else "transcribe",
            word_timestamps=True,
            vad_filter=True,  # ignore les silences : plus rapide et moins d'erreurs
            beam_size=5,
            hotwords=hotwords or None,
        )
        duration = info.duration or 1.0
        raw = []
        for index, segment in enumerate(segments):
            if cancel.is_set():
                raise TranscriptionCancelled()
            if segment.words:
                for word in segment.words:
                    raw.append((word.start, word.end, word.word, index, word.probability))
            elif segment.text.strip():
                raw.extend(_spread(segment.start, segment.end, segment.text, index))
            on_progress(min(segment.end / duration, 1.0))
        on_progress(1.0)
        return clean_words(raw), info.language


# --------------------------------------------------------------------------
# Puce Apple : mlx-whisper
# --------------------------------------------------------------------------


def speech_chunks(audio: np.ndarray) -> list[tuple[int, int]]:
    """Passages où quelqu'un parle (début, fin, en échantillons), avec le même
    détecteur et les mêmes réglages que faster-whisper (vad_filter)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    return [(int(c["start"]), int(c["end"])) for c in get_speech_timestamps(audio, VadOptions())]


def keep_speech(audio: np.ndarray, chunks: list[tuple[int, int]]) -> tuple[np.ndarray, list[tuple[float, float, float]]]:
    """Met bout à bout les passages de parole. Renvoie le son obtenu et, pour
    chaque passage, (début d'origine, fin d'origine, début dans le son mis
    bout à bout), en secondes : de quoi retrouver les vrais horaires."""
    parts = []
    mapping: list[tuple[float, float, float]] = []
    offset = 0
    for start, end in chunks:
        parts.append(audio[start:end])
        mapping.append((start / SAMPLE_RATE, end / SAMPLE_RATE, offset / SAMPLE_RATE))
        offset += end - start
    return (np.concatenate(parts) if parts else audio[:0]), mapping


def original_time(t: float, mapping: list[tuple[float, float, float]]) -> float:
    """Horaire dans le fichier d'origine d'un instant du son mis bout à bout."""
    if not mapping:
        return t
    starts = [m[2] for m in mapping]
    start, end, offset = mapping[max(0, bisect_right(starts, t) - 1)]
    return min(max(start + (t - offset), start), end)


def _progress_bar(on_progress: Callable[[float], None], cancel: threading.Event):
    """Remplace la barre tqdm de mlx-whisper : l'avancement va à la page, et
    une demande d'arrêt interrompt le calcul."""

    class Bar:
        def __init__(self, total=None, **kwargs) -> None:
            self.total = total or 1
            self.done = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> bool:
            return False

        def update(self, n: int = 1) -> None:
            self.done += n
            on_progress(min(self.done / self.total, 1.0))
            if cancel.is_set():
                raise TranscriptionCancelled()

        def close(self) -> None:
            pass

    return Bar


class MlxEngine:
    """mlx-whisper, sur un Mac à puce Apple. Le modèle reste en mémoire
    (mlx-whisper garde le dernier chargé)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Optional[str] = None
        self.device = "mlx"
        self.device_note = ""

    def load(self, model_id: str, path: Path, cpu: bool = False):
        with self._lock:
            import mlx.core as mx

            holder = importlib.import_module("mlx_whisper.transcribe").ModelHolder
            model = holder.get_model(str(path), mx.float16)
            self._path = str(path)
            return model

    def unload(self, model_id: str) -> None:
        with self._lock:
            try:
                holder = importlib.import_module("mlx_whisper.transcribe").ModelHolder
            except ImportError:
                return
            if holder.model_path == str(models.model_dir(model_id)):
                holder.model = None
                holder.model_path = None
                gc.collect()

    def transcribe(
        self,
        model,
        audio: np.ndarray,
        language: Optional[str],
        on_progress: Callable[[float], None],
        cancel: threading.Event,
        hotwords: Optional[str] = None,
        translate: bool = False,
    ) -> tuple[list[Word], str]:
        mlx_whisper = importlib.import_module("mlx_whisper")
        transcribe_module = importlib.import_module("mlx_whisper.transcribe")

        # Comme faster-whisper (vad_filter) : les silences sont retirés avant
        # la transcription, plus rapide et moins de phrases inventées.
        chunks = speech_chunks(audio)
        speech, mapping = keep_speech(audio, chunks)
        if not len(speech):
            on_progress(1.0)
            return [], language or ""

        original_tqdm = transcribe_module.tqdm
        transcribe_module.tqdm = types.SimpleNamespace(tqdm=_progress_bar(on_progress, cancel))
        try:
            result = mlx_whisper.transcribe(
                speech,
                path_or_hf_repo=self._path,
                language=language or None,
                task="translate" if translate else "transcribe",
                word_timestamps=True,
                initial_prompt=hotwords or None,  # le lexique, en guise de contexte
                fp16=True,
                verbose=None,
            )
        finally:
            transcribe_module.tqdm = original_tqdm

        raw = []
        for index, segment in enumerate(result.get("segments") or []):
            if cancel.is_set():
                raise TranscriptionCancelled()
            words = segment.get("words") or []
            if words:
                for word in words:
                    raw.append((original_time(float(word["start"]), mapping), original_time(float(word["end"]), mapping),
                                str(word["word"]), index, float(word.get("probability", 1.0))))
            elif str(segment.get("text", "")).strip():
                for start, end, token, seg in _spread(float(segment["start"]), float(segment["end"]),
                                                      str(segment["text"]), index):
                    raw.append((original_time(start, mapping), original_time(end, mapping), token, seg))
        on_progress(1.0)
        return clean_words(raw), str(result.get("language") or language or "")


def create_engine():
    """Le moteur de transcription de cet ordinateur (acceleration.py)."""
    if acceleration.engine_name() == acceleration.ENGINE_MLX:
        return MlxEngine()
    return WhisperEngine()


# --------------------------------------------------------------------------
# Pauses
# --------------------------------------------------------------------------


def detect_speech(
    audio: np.ndarray,
    on_progress: Callable[[float], None],
    cancel: threading.Event,
) -> list[tuple[float, float]]:
    """Repère les moments où quelqu'un parle (début, fin en secondes).

    Sert à retrouver les pauses que les horaires de Whisper masquent parfois.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # Petite marge autour de la parole : les pauses mesurées restent fidèles.
    options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=50)
    chunk = 60 * SAMPLE_RATE  # par minute, pour afficher l'avancement
    regions: list[tuple[float, float]] = []
    for offset in range(0, len(audio), chunk):
        if cancel.is_set():
            raise TranscriptionCancelled()
        for found in get_speech_timestamps(audio[offset:offset + chunk], options):
            start = (offset + found["start"]) / SAMPLE_RATE
            end = (offset + found["end"]) / SAMPLE_RATE
            if regions and start <= regions[-1][1] + 0.01:  # suite de la minute précédente
                regions[-1] = (regions[-1][0], max(end, regions[-1][1]))
            else:
                regions.append((start, end))
        on_progress(min((offset + chunk) / len(audio), 1.0))
    return regions
