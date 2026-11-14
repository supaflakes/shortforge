"""Cadrage qui suit le visage, pour le format vertical (9:16).

La vidéo est examinée deux fois par seconde : un petit modèle de détection
(Ultra-Light-Fast-Generic-Face-Detector, licence MIT, resources/visages.onnx,
calculé par onnxruntime, déjà installé pour la transcription) donne la place
du visage le plus grand. Le cadre ne bouge pas à chaque image : comme un
cadreur, il reste fixe tant que le visage est à peu près au centre, puis
glisse pour le recentrer (ou saute, si la vidéo change de plan).

Le résultat est une suite de points (moment, cadrage de 0 à 1, comme le
curseur « Cadrage ») : la page s'en sert pour l'aperçu, FFmpeg pour la vidéo
créée (video.Edit.track).
"""

from __future__ import annotations

import statistics
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

import av
import numpy as np

MODEL_FILE = Path(__file__).resolve().parent / "resources" / "visages.onnx"
MODEL_SIZE = (320, 240)  # largeur, hauteur des images données au modèle
MIN_SCORE = 0.75  # confiance minimum pour retenir un visage
OVERLAP = 0.3  # deux détections qui se recouvrent plus que ça sont le même visage
SAMPLE_STEP = 0.5  # une image examinée toutes les … secondes
BUDGET = 90.0  # secondes de calcul au plus (très longue vidéo, très haute définition)
MAX_SECONDS = 1800.0  # au-delà, seul le début est suivi (le cadre reste ensuite en place)
DEAD_ZONE = 0.22  # le cadre reste fixe tant que le visage s'écarte de moins de … (part de sa largeur)
MOVE_SECONDS = 0.6  # durée d'un glissement du cadre
JUMP = 0.35  # écart (part de la largeur de la vidéo) au-delà duquel le cadre saute : changement de plan
JUMP_SECONDS = 0.04
SAME_FACE = 0.12  # un visage à moins de … (part de la largeur) du précédent est la même personne
SMALLER_FACE = 0.4  # … tant qu'il n'est pas beaucoup plus petit que le plus grand visage de l'image

_lock = threading.Lock()  # une seule analyse à la fois


@lru_cache(maxsize=1)
def _session():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3  # pas d'avertissements dans le journal
    options.intra_op_num_threads = 2
    return onnxruntime.InferenceSession(str(MODEL_FILE), options, providers=["CPUExecutionProvider"])


def _overlap(a, b) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inside = width * height
    return inside / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inside)


def detect(rgb: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    """Visages d'une image (tableau hauteur × largeur × 3, déjà à la taille du
    modèle) : (gauche, haut, droite, bas, confiance), en parts de l'image, le
    plus sûr d'abord."""
    data = ((rgb.astype(np.float32) - 127.0) / 128.0).transpose(2, 0, 1)[None]
    session = _session()
    scores, boxes = session.run(None, {session.get_inputs()[0].name: data})
    scores, boxes = scores[0][:, 1], boxes[0]
    order = [k for k in np.argsort(-scores) if scores[k] >= MIN_SCORE]
    found: list[tuple[float, float, float, float, float]] = []
    for k in order:
        box = tuple(float(v) for v in boxes[k])
        if all(_overlap(box, other) < OVERLAP for other in found):
            found.append((*box, float(scores[k])))
    return found


def main_face(faces, previous: Optional[float] = None) -> Optional[float]:
    """Centre (de 0 à 1, de gauche à droite) du visage à suivre, ou None :
    le plus grand, ou celui qui était déjà suivi (`previous`, son centre à la
    mesure d'avant) s'il est toujours là et pas beaucoup plus petit."""
    if not faces:
        return None
    area = lambda f: (f[2] - f[0]) * (f[3] - f[1])
    center = lambda f: min(max((f[0] + f[2]) / 2, 0.0), 1.0)
    biggest = max(faces, key=area)
    if previous is not None:
        nearest = min(faces, key=lambda f: abs(center(f) - previous))
        if abs(center(nearest) - previous) <= SAME_FACE and area(nearest) >= SMALLER_FACE * area(biggest):
            return center(nearest)
    return center(biggest)


def sample_faces(path: Path, start: float, end: float, step: float = SAMPLE_STEP, budget: float = BUDGET,
                 cancelled: Optional[Callable[[], bool]] = None) -> list[tuple[float, Optional[float]]]:
    """Place du visage principal entre `start` et `end` : [(moment, centre de
    0 à 1 ou None)], une mesure tous les `step` secondes."""
    deadline = time.monotonic() + budget
    samples: list[tuple[float, Optional[float]]] = []
    with _lock, av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        if start > 0.5 and stream.time_base:
            container.seek(int(max(start - 0.5, 0) / stream.time_base), stream=stream)
        wanted = start
        previous: Optional[float] = None
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            moment = float(frame.pts * stream.time_base)
            if moment < wanted - 0.02:
                continue
            if moment > end or time.monotonic() > deadline or (cancelled and cancelled()):
                break
            image = frame.to_ndarray(width=MODEL_SIZE[0], height=MODEL_SIZE[1], format="rgb24")
            found = main_face(detect(image), previous)
            samples.append((round(moment, 3), found))
            previous = found if found is not None else previous
            wanted = moment + step
    return samples


def camera_path(samples, frame_share: float) -> list[tuple[float, float]]:
    """Trajet du cadre : [(moment, centre du cadre de 0 à 1)]. `samples` : les
    mesures de sample_faces ; `frame_share` : largeur du cadre, en part de la
    largeur de la vidéo. Liste vide si aucun visage n'a été vu."""
    known = [center for _, center in samples if center is not None]
    if not known:
        return []
    # Les moments sans visage gardent la dernière place connue.
    filled: list[tuple[float, float]] = []
    last = next(center for _, center in samples if center is not None)
    for moment, center in samples:
        last = center if center is not None else last
        filled.append((moment, last))
    # Une mesure isolée (fausse détection) est ignorée : médiane de trois mesures.
    centers = [c for _, c in filled]
    smooth = [statistics.median(centers[max(0, k - 1):k + 2]) for k in range(len(centers))]
    half = frame_share / 2
    keep_inside = lambda c: min(max(c, half), 1 - half) if frame_share < 1 else 0.5
    camera = keep_inside(statistics.median(smooth[:4]))
    path = [(filled[0][0], camera)]
    busy_until = filled[0][0]
    for (moment, _), center in zip(filled, smooth):
        target = keep_inside(center)
        if moment < busy_until or abs(target - camera) <= DEAD_ZONE * frame_share:
            continue
        length = JUMP_SECONDS if abs(target - camera) > JUMP else MOVE_SECONDS
        if path[-1][0] < moment:
            path.append((moment, camera))  # le cadre était resté en place jusque-là
        path.append((round(moment + length, 3), target))
        camera, busy_until = target, moment + length
    return [(moment, round(center, 4)) for moment, center in path]


def to_positions(path, frame_share: float) -> list[tuple[float, float]]:
    """Centre du cadre → réglage « Cadrage » (0 : cadre tout à gauche, 1 : tout à droite)."""
    room = 1 - frame_share
    if room <= 0:
        return []
    return [(moment, round(min(max((center - frame_share / 2) / room, 0.0), 1.0), 4)) for moment, center in path]


def follow(path: Path, start: float, end: float, frame_share: float,
           cancelled: Optional[Callable[[], bool]] = None) -> list[tuple[float, float]]:
    """Cadrage qui suit le visage entre `start` et `end` : [(moment, cadrage
    de 0 à 1)] ; liste vide si aucun visage n'est trouvé."""
    samples = sample_faces(path, start, min(end, start + MAX_SECONDS), cancelled=cancelled)
    return to_positions(camera_path(samples, frame_share), frame_share)
