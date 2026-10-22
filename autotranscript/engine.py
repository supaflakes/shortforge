"""Transcription avec Whisper (via la bibliothèque faster-whisper)."""

from __future__ import annotations

import gc
import os
import threading
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .audio import SAMPLE_RATE
from .transcript import Word, clean_words


class TranscriptionCancelled(Exception):
    pass


def _cpu_threads() -> int:
    return max(1, min(os.cpu_count() or 4, 8))


def _cuda_available() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


class WhisperEngine:
    """Garde le dernier modèle en mémoire pour ne pas le recharger à chaque fois."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model_id: Optional[str] = None
        self._model = None
        self.device = "cpu"

    def load(self, model_id: str, path: Path):
        with self._lock:
            if self._model_id == model_id and self._model is not None:
                return self._model
            self._model = None
            self._model_id = None
            gc.collect()

            from faster_whisper import WhisperModel

            model = None
            if _cuda_available():
                # Carte graphique NVIDIA : beaucoup plus rapide, mais il faut
                # que les pilotes CUDA soient complets. On vérifie avec un essai.
                try:
                    model = WhisperModel(str(path), device="cuda", compute_type="float16")
                    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="en")
                    list(segments)
                    self.device = "cuda"
                except Exception:
                    model = None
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
    ) -> tuple[list[Word], str]:
        """Renvoie les mots (avec leurs horaires) et la langue détectée.

        `hotwords` : noms et mots rares (le lexique de l'utilisateur), que
        Whisper écrit alors plus souvent correctement.
        """
        segments, info = model.transcribe(
            audio,
            language=language or None,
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
                # Pas d'horaire par mot : on répartit la durée du passage.
                tokens = segment.text.split()
                step = (segment.end - segment.start) / len(tokens)
                for k, token in enumerate(tokens):
                    start = segment.start + k * step
                    raw.append((start, start + step, token, index))
            on_progress(min(segment.end / duration, 1.0))
        on_progress(1.0)
        return clean_words(raw), info.language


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
