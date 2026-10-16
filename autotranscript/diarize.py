"""Séparation des voix : qui parle, et quand ?

Le calcul tourne dans un processus séparé. Cela évite un conflit entre deux
versions de la bibliothèque ONNX Runtime (l'une utilisée par Whisper,
l'autre par sherpa-onnx) et permet d'arrêter le calcul à tout moment.
"""

from __future__ import annotations

import multiprocessing
import queue
import threading
from pathlib import Path
from typing import Callable, Optional

import numpy as np

# Plus la valeur est grande, moins on trouve de personnes différentes
# (utilisé seulement quand le nombre de personnes est « automatique »).
CLUSTER_THRESHOLD = 0.6


class DiarizationError(Exception):
    pass


class DiarizationCancelled(Exception):
    pass


def _worker(audio_path: str, model_dir: str, num_speakers: int, messages) -> None:
    try:
        import sherpa_onnx

        samples = np.load(audio_path)
        config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(Path(model_dir) / "segmentation.onnx")
                ),
            ),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(Path(model_dir) / "embedding.onnx"),
            ),
            clustering=sherpa_onnx.FastClusteringConfig(
                num_clusters=num_speakers if num_speakers > 0 else -1,
                threshold=CLUSTER_THRESHOLD,
            ),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        if not config.validate():
            raise DiarizationError("Les fichiers du modèle de séparation des voix sont invalides.")
        engine = sherpa_onnx.OfflineSpeakerDiarization(config)

        def on_progress(done: int, total: int) -> int:
            messages.put(("progress", done / total if total else 0.0))
            return 0

        result = engine.process(samples, callback=on_progress).sort_by_start_time()
        messages.put(("result", [(s.start, s.end, s.speaker) for s in result]))
    except Exception as exc:
        messages.put(("error", str(exc) or type(exc).__name__))


def diarize(
    audio: np.ndarray,
    work_dir: Path,
    model_dir: Path,
    num_speakers: int = 0,
    on_progress: Optional[Callable[[float], None]] = None,
    cancel: Optional[threading.Event] = None,
) -> list[tuple[float, float, int]]:
    """Renvoie la liste des passages (début, fin, numéro de la personne).

    num_speakers = 0 signifie « nombre de personnes inconnu ».
    """
    audio_path = work_dir / "audio-16k.npy"
    np.save(audio_path, audio.astype(np.float32, copy=False))

    context = multiprocessing.get_context("spawn")
    messages = context.Queue()
    process = context.Process(
        target=_worker,
        args=(str(audio_path), str(model_dir), num_speakers, messages),
        daemon=True,
    )
    process.start()
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise DiarizationCancelled()
            try:
                kind, payload = messages.get(timeout=0.3)
            except queue.Empty:
                if process.is_alive():
                    continue
                try:  # dernier message éventuellement encore en route
                    kind, payload = messages.get(timeout=1)
                except queue.Empty:
                    raise DiarizationError(
                        f"Le calcul s'est arrêté de façon inattendue (code {process.exitcode})."
                    ) from None
            if kind == "progress":
                if on_progress:
                    on_progress(payload)
            elif kind == "result":
                return payload
            else:
                raise DiarizationError(payload)
    finally:
        if process.is_alive():
            process.terminate()
        process.join(timeout=5)
        audio_path.unlink(missing_ok=True)
