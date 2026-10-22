"""Déroulement d'une transcription, étape par étape, en arrière-plan."""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
import traceback
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import models
from .audio import SAMPLE_RATE, AudioError, decode_audio
from .diarize import DiarizationCancelled, DiarizationError, diarize
from .engine import TranscriptionCancelled, WhisperEngine, detect_speech
from .transcript import Transcript, assign_speakers, fit_words_to_speech
from .video import Render, VideoInfo, probe

MAX_JOBS_KEPT = 10
# Les vidéos (plusieurs centaines de Mo) ne sont gardées que pour les dernières
# transcriptions, le temps d'y incruster les sous-titres.
MAX_VIDEOS_KEPT = 3


class JobCancelled(Exception):
    pass


@dataclass
class JobOptions:
    model_id: str
    language: str = ""  # vide = détection automatique
    diarize: bool = False
    num_speakers: int = 0  # 0 = automatique
    hotwords: str = ""  # mots du lexique, donnés à Whisper


class Job:
    def __init__(self, source_name: str, options: JobOptions) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.source_name = source_name
        self.options = options
        self.work_dir = Path(tempfile.mkdtemp(prefix="autotranscript-"))
        self.input_path = self.work_dir / ("entree" + Path(source_name).suffix.lower())
        self.status = "en_attente"  # en_attente, en_cours, termine, erreur, annule
        self.stage = "En attente…"
        self.steps: list[str] = []  # grandes étapes, affichées par la page
        self.step_index = -1  # étape en cours (position dans `steps`)
        self.progress = 0.0
        self.stage_progress = 0.0
        self.eta_seconds: Optional[float] = None
        self.error = ""
        self.transcript: Optional[Transcript] = None
        self.video: Optional[VideoInfo] = None  # None : fichier audio (ou vidéo supprimée)
        self.render: Optional[Render] = None  # export de la vidéo avec les sous-titres
        self.cancel_event = threading.Event()
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.finished_at: Optional[float] = None

    def step(self, label: str, low: float, high: float, show_eta: bool = False,
             name: Optional[str] = None) -> Callable[[float], None]:
        """Démarre une étape et renvoie la fonction qui met à jour son avancement.

        `name` : la grande étape correspondante dans `steps` (pour la page)."""
        self.stage = label
        if name in self.steps:
            self.step_index = self.steps.index(name)
        self.stage_progress = 0.0
        self.eta_seconds = None
        self.progress = low
        started = time.monotonic()

        def update(fraction: float) -> None:
            if self.cancel_event.is_set():
                raise JobCancelled()
            fraction = max(0.0, min(fraction, 1.0))
            self.stage_progress = fraction
            self.progress = low + (high - low) * fraction
            elapsed = time.monotonic() - started
            if show_eta and fraction > 0.03 and elapsed > 5:
                self.eta_seconds = elapsed * (1 - fraction) / fraction

        return update


class JobManager:
    def __init__(self, downloads: models.DownloadManager) -> None:
        self.downloads = downloads
        self.whisper = WhisperEngine()
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()  # une seule transcription à la fois

    def create(self, source_name: str, options: JobOptions) -> Job:
        job = Job(source_name, options)
        with self._lock:
            self._jobs[job.id] = job
            while len(self._jobs) > MAX_JOBS_KEPT:
                _, old = self._jobs.popitem(last=False)
                old.cancel_event.set()
                self._forget_video(old)
            for old in list(self._jobs.values())[:-MAX_VIDEOS_KEPT]:
                if old.status in ("termine", "erreur", "annule"):  # pas pendant la transcription
                    self._forget_video(old)
        return job

    @staticmethod
    def _forget_video(job: Job) -> None:
        if job.render is not None:
            job.render.cancel_event.set()
        job.video = None
        shutil.rmtree(job.work_dir, ignore_errors=True)

    def cleanup(self) -> None:
        """Supprime tous les fichiers de travail (à la fermeture de l'application)."""
        with self._lock:
            for job in self._jobs.values():
                job.cancel_event.set()
                self._forget_video(job)

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def is_model_in_use(self, model_id: str) -> bool:
        """Une transcription en attente ou en cours utilise-t-elle ce modèle ?"""
        with self._lock:
            return any(
                job.options.model_id == model_id and job.status in ("en_attente", "en_cours")
                for job in self._jobs.values()
            )

    def discard(self, job: Job) -> None:
        with self._lock:
            self._jobs.pop(job.id, None)
        shutil.rmtree(job.work_dir, ignore_errors=True)

    def start(self, job: Job) -> None:
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job: Job) -> None:
        with self._run_lock:
            if job.cancel_event.is_set():
                job.status = "annule"
                return
            job.status = "en_cours"
            job.started_at = time.time()
            try:
                job.transcript = self._pipeline(job)
                job.status = "termine"
                job.stage = "Terminé"
                job.progress = 1.0
            except (JobCancelled, TranscriptionCancelled, DiarizationCancelled,
                    models.DownloadCancelled):
                job.status = "annule"
                job.stage = "Annulé"
            except Exception as exc:
                job.status = "erreur"
                job.error = _friendly_error(exc)
                traceback.print_exc()
            finally:
                job.eta_seconds = None
                job.finished_at = time.time()
                if job.video is None or job.status != "termine":
                    job.video = None
                    shutil.rmtree(job.work_dir, ignore_errors=True)

    def _pipeline(self, job: Job) -> Transcript:
        options = job.options
        model = models.get_model(options.model_id)
        if not models.is_installed(model.id):
            raise RuntimeError(f"Le modèle {model.name} n'est pas téléchargé.")

        diarization_dir = None
        separate = options.diarize and options.num_speakers != 1
        needs_download = options.diarize and not models.is_installed(models.DIARIZATION_ID)
        job.steps = (
            (["Téléchargement"] if needs_download else [])
            + ["Lecture", "Modèle", "Transcription", "Pauses"]
            + (["Personnes"] if separate else [])
        )
        if options.diarize:
            if not needs_download:
                diarization_dir = models.model_dir(models.DIARIZATION_ID)
            else:
                update = job.step("Téléchargement du modèle de séparation des voix", 0.0, 0.03,
                                  name="Téléchargement")
                try:
                    diarization_dir = self.downloads.ensure(
                        models.DIARIZATION_ID, update, job.cancel_event
                    )
                except models.DownloadError as exc:
                    raise RuntimeError(
                        f"Impossible de télécharger le modèle de séparation des voix : {exc} "
                        "Vous pouvez aussi décocher « Distinguer les personnes »."
                    ) from exc

        # Part de la barre de progression occupée par chaque étape (début de l'étape).
        if options.diarize:
            weights = (0.03, 0.08, 0.12, 0.80, 0.85)
        else:
            weights = (0.0, 0.05, 0.08, 0.94, 0.99)
        update = job.step("Lecture du fichier", weights[0], weights[1], name="Lecture")
        job.video = probe(job.input_path)
        audio = decode_audio(str(job.input_path), update)
        duration = len(audio) / SAMPLE_RATE
        if job.video is None:
            job.input_path.unlink(missing_ok=True)  # libère de la place sur le disque
        elif job.video.duration <= 0:  # durée absente du fichier : celle du son
            job.video.duration = duration

        job.step(f"Chargement du modèle {model.name}", weights[1], weights[2], name="Modèle")
        try:
            whisper_model = self.whisper.load(model.id, models.model_dir(model.id))
        except MemoryError:
            raise
        except Exception as exc:
            traceback.print_exc()
            raise RuntimeError(
                f"Le modèle {model.name} n'a pas pu être chargé. Il est peut-être "
                "incomplet : supprimez-le puis téléchargez-le à nouveau."
            ) from exc

        update = job.step("Reconnaissance de la parole", weights[2], weights[3], show_eta=True,
                          name="Transcription")
        words, language = self.whisper.transcribe(
            whisper_model, audio, options.language, update, job.cancel_event, options.hotwords
        )

        transcript = Transcript(
            source_name=job.source_name,
            language=language,
            duration=duration,
            model_name=model.name,
            words=words,
        )

        update = job.step("Détection des pauses", weights[3], weights[4], name="Pauses")
        try:
            transcript.speech_regions = detect_speech(audio, update, job.cancel_event)
            fit_words_to_speech(words, transcript.speech_regions)
        except (JobCancelled, TranscriptionCancelled):
            raise
        except Exception:
            traceback.print_exc()  # pas grave : on garde les horaires de Whisper

        if diarization_dir is not None and words:
            if options.num_speakers == 1:
                assign_speakers(words, [])
                transcript.has_speakers = True
            else:
                update = job.step("Identification des personnes", weights[4], 0.99, show_eta=True,
                                  name="Personnes")
                try:
                    turns = diarize(
                        audio, job.work_dir, diarization_dir, options.num_speakers,
                        update, job.cancel_event,
                    )
                    assign_speakers(words, turns)
                    transcript.has_speakers = True
                except DiarizationError as exc:
                    traceback.print_exc()
                    transcript.warnings.append(
                        "Les personnes n'ont pas pu être distinguées "
                        f"({exc}). Le texte reste disponible."
                    )

        if not words:
            transcript.warnings.append("Aucune parole n'a été détectée dans ce fichier.")
        return transcript


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, (AudioError, RuntimeError)):
        return str(exc)
    if isinstance(exc, MemoryError):
        return "Pas assez de mémoire. Essayez un modèle plus petit."
    return f"Une erreur inattendue s'est produite : {exc}"
