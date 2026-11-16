"""Lecture du son d'un fichier audio ou vidéo.

On utilise PyAV, qui embarque FFmpeg : l'utilisateur n'a rien à installer
en plus. Le son est converti en mono 16 kHz, le format attendu par Whisper
et par le modèle de séparation des voix.
"""

from __future__ import annotations

import wave
from typing import Callable, Optional

import av
import numpy as np

SAMPLE_RATE = 16000


class AudioError(Exception):
    """Erreur lisible par l'utilisateur lors de la lecture du fichier."""


def decode_audio(
    path: str,
    on_progress: Optional[Callable[[float], None]] = None,
) -> np.ndarray:
    """Renvoie le son du fichier en mono 16 kHz (tableau float32 entre -1 et 1)."""
    try:
        container = av.open(path)
    except Exception as exc:  # fichier illisible, format inconnu…
        raise AudioError(
            "Impossible de lire ce fichier. Vérifiez qu'il s'agit bien d'un "
            "fichier audio ou vidéo."
        ) from exc

    with container:
        if not container.streams.audio:
            raise AudioError("Ce fichier ne contient pas de piste audio.")

        stream = container.streams.audio[0]
        total = container.duration / av.time_base if container.duration else None
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        chunks: list[np.ndarray] = []
        last_report = -1.0

        # Paquet par paquet : un morceau abîmé est ignoré et la lecture continue
        # (une erreur dans `container.decode()` arrêterait tout).
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.FFmpegError:
                continue  # morceau abîmé : on l'ignore et on continue

            for frame in frames:
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1))

                if on_progress and total and frame.time is not None:
                    done = min(frame.time / total, 1.0)
                    if done - last_report >= 0.01:
                        last_report = done
                        on_progress(done)

        for out in resampler.resample(None):  # vide le tampon du convertisseur
            chunks.append(out.to_ndarray().reshape(-1))

    if not chunks:
        raise AudioError("La piste audio de ce fichier est vide.")

    # Peu de mémoire à la fois (une heure de son pèse plus de 200 Mo) : les
    # morceaux sont libérés dès qu'ils sont réunis, et la conversion se fait sur place.
    samples = np.concatenate(chunks)
    chunks.clear()
    audio = samples.astype(np.float32)
    del samples
    audio *= np.float32(1 / 32768.0)
    if on_progress:
        on_progress(1.0)
    return audio


def export_wav(source: str, dest: str, rate: int = 48000, max_seconds: Optional[float] = None) -> float:
    """Copie le son d'un fichier audio ou vidéo en WAV stéréo 16 bits (`rate`
    Hz), au plus `max_seconds` secondes. Renvoie la durée copiée, en secondes."""
    try:
        container = av.open(source)
    except Exception as exc:
        raise AudioError(
            "Impossible de lire ce fichier. Vérifiez qu'il s'agit bien d'un "
            "fichier audio ou vidéo."
        ) from exc

    limit = int(max_seconds * rate) if max_seconds else None
    written = 0  # échantillons par canal
    peak = 0
    with container:
        if not container.streams.audio:
            raise AudioError("Ce fichier ne contient pas de piste audio.")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=rate)
        with wave.open(dest, "wb") as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(rate)

            def write(frames) -> None:
                nonlocal written, peak
                for frame in frames:
                    data = frame.to_ndarray().reshape(-1)  # gauche, droite, gauche…
                    if limit is not None:
                        data = data[:max(0, limit - written) * 2]
                    if data.size:
                        out.writeframes(data.astype("<i2").tobytes())
                        peak = max(peak, int(np.abs(data.astype(np.int32)).max()))
                        written += data.size // 2

            for packet in container.demux(stream):
                if limit is not None and written >= limit:
                    break
                try:
                    frames = packet.decode()
                except av.FFmpegError:
                    continue  # morceau abîmé : on l'ignore et on continue
                for frame in frames:
                    write(resampler.resample(frame))
            write(resampler.resample(None))

    if not written:
        raise AudioError("La piste audio de ce fichier est vide.")
    if peak < 33:  # en dessous de -60 dB : rien d'audible
        raise AudioError("Ce fichier est silencieux.")
    return written / rate


def peaks(audio: np.ndarray, columns: int = 1200) -> list[int]:
    """Forme d'onde résumée : le volume le plus fort de chaque tranche du son,
    de 0 à 100 (100 = le passage le plus fort du fichier), pour la frise de la page."""
    total = len(audio)
    if total == 0:
        return []
    columns = max(1, min(columns, total))
    size = -(-total // columns)  # taille d'une tranche, arrondie au-dessus
    maxima = [float(np.abs(audio[i * size:(i + 1) * size]).max(initial=0.0)) for i in range(columns)]
    loudest = max(maxima) or 1.0
    return [int(round(min(value / loudest, 1.0) * 100)) for value in maxima]
