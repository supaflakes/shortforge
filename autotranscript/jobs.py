"""Déroulement d'une transcription, étape par étape, en arrière-plan.

Un projet peut aussi être une vidéo ouverte sans transcription (module
Miniature, depuis l'accueil) : elle peut être transcrite plus tard, dans le
même projet (`JobManager.transcribe`)."""

from __future__ import annotations

import queue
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

from . import history, i18n, models, thumbnail
from .audio import SAMPLE_RATE, AudioError, decode_audio, peaks
from .awake import keep_awake
from .diarize import DiarizationCancelled, DiarizationError, diarize
from .engine import TranscriptionCancelled, create_engine, detect_speech, gpu_failure
from .exporters import Cue
from .subtitles import SubtitleStyle, cues_from_json
from .transcript import Transcript, assign_speakers, fit_words_to_speech
from .video import AudioInfo, Render, VideoInfo, probe, probe_audio

MAX_JOBS_KEPT = 10
# Les fichiers audio et vidéo (plusieurs centaines de Mo pour une vidéo) ne sont
# gardés que pour les dernières transcriptions : le temps de les réécouter et
# d'y incruster les sous-titres.
MAX_MEDIA_KEPT = 3



class JobCancelled(Exception):
    pass


# Écart de durée accepté quand la vidéo d'un projet est remplacée (une nouvelle
# version du même montage peut gagner ou perdre une image à l'export).
DURATION_TOLERANCE = 0.5


class VideoDurationMismatch(Exception):
    """La vidéo de remplacement n'a pas la même durée que l'ancienne."""

    def __init__(self, old: float, new: float) -> None:
        super().__init__(f"{old:.2f} s ≠ {new:.2f} s")
        self.old = old
        self.new = new


@dataclass
class JobOptions:
    model_id: str
    language: str = ""  # vide = détection automatique
    diarize: bool = False
    num_speakers: int = 0  # 0 = automatique
    hotwords: str = ""  # mots du lexique, donnés à Whisper
    translate: bool = False  # texte traduit en anglais par Whisper


class Job:
    def __init__(self, source_name: str, options: JobOptions, source_path: Optional[Path] = None) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.source_name = source_name
        self.options = options
        self.work_dir = Path(tempfile.mkdtemp(prefix="autotranscript-"))
        # Le fichier est lu directement là où il est (`source_path`, fenêtre de
        # l'application) ou copié dans le dossier de travail (envoi par la page).
        self.source_path = source_path
        self.input_path = source_path or self.work_dir / ("entree" + Path(source_name).suffix.lower())
        self.status = "en_attente"  # en_attente, en_cours, termine, erreur, annule
        self.stage = "En attente…"
        self.steps: list[str] = []  # grandes étapes, affichées par la page
        self.step_index = -1  # étape en cours (position dans `steps`)
        self.progress = 0.0
        self.stage_progress = 0.0
        self.eta_seconds: Optional[float] = None
        self.error = ""
        self.transcript: Optional[Transcript] = None
        # False : vidéo ouverte sans transcription (module Miniature) ; `transcript`
        # est alors vide, juste la durée de la vidéo.
        self.transcribed = True
        self.transcribe_error = ""  # échec de la dernière transcription d'une telle vidéo
        self.video: Optional[VideoInfo] = None  # None : fichier audio (ou vidéo supprimée)
        self.audio: Optional[AudioInfo] = None  # fichier audio gardé pour le lecteur de la page
        self.names: dict[int, str] = {}  # noms donnés aux personnes (Personne 1 → « Marie »)
        self.cues: Optional[list[Cue]] = None  # sous-titres corrigés à la main (None : aucun)
        self.style: Optional[dict] = None  # style des sous-titres choisi pour cette vidéo
        self.render: Optional[Render] = None  # export de la vidéo avec les sous-titres
        self.thumbnail: Optional[dict] = None  # réglages de la miniature (thumbnail.py)
        self.proposals: Optional[list] = None  # images proposées pour la miniature (calculées une fois)
        self.proposals_lock = threading.Lock()  # une seule recherche d'images proposées à la fois
        self.intro_file = ""  # miniature à poser au début de la vidéo (image du dossier de travail)
        self.thumbnail_file: Optional[tuple[Path, str]] = None  # miniature à enregistrer : (fichier, nom proposé)
        # Fait partie de la file d'attente affichée sur l'accueil (plusieurs fichiers à la suite).
        self.queued = False

        self.cancel_event = threading.Event()
        # Numéro de la dernière demande de transcription : une demande plus
        # ancienne restée dans la file (annulée puis redemandée) est ignorée.
        self.run_token = 0
        self.created_at = time.time()
        self.updated_at = self.created_at  # dernier enregistrement dans l'historique
        self.started_at: Optional[float] = None
        self.finished_at: Optional[float] = None

    @property
    def busy(self) -> bool:
        """Transcription ou création de la vidéo en cours : à ne pas interrompre."""
        rendering = self.render is not None and self.render.status in ("en_attente", "en_cours")
        return rendering or self.status in ("en_attente", "en_cours")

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
        self.whisper = create_engine()  # processeur, carte NVIDIA ou puce Apple (acceleration.py)
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()  # une seule transcription à la fois
        # Transcriptions à faire, dans l'ordre où elles ont été demandées :
        # (projet, numéro de la demande).
        self._waiting: "queue.Queue[tuple[Job, int]]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        # Formes d'onde des vidéos ouvertes sans transcription : en calcul, déjà essayées.
        self._waveforms_running: set[str] = set()
        self._waveforms_tried: set[str] = set()

    def create(self, source_name: str, options: JobOptions, source_path: Optional[Path] = None) -> Job:
        """Nouveau projet. Lent (dossiers créés et supprimés sur le disque) : la
        page l'appelle hors de la boucle du serveur."""
        job = Job(source_name, options, source_path)
        with self._lock:
            self._jobs[job.id] = job
            forgotten = self._forget_oldest()
            for old in list(self._jobs.values())[:-MAX_MEDIA_KEPT]:
                # Pas pendant la transcription ni la création de la vidéo, ni dans la file d'attente.
                if not old.busy and not old.queued:
                    forgotten.append(old)
        for old in forgotten:  # suppression des fichiers sans bloquer les autres demandes
            self._forget_media(old)
        return job

    def _forget_oldest(self) -> list[Job]:
        """Oublie les plus anciennes transcriptions au-delà de MAX_JOBS_KEPT (elles
        restent dans l'historique), sauf celles qui sont en plein calcul : une
        transcription ou une vidéo en cours n'est jamais arrêtée pour faire de la place.
        À appeler avec self._lock. Renvoie les projets oubliés : leurs fichiers
        sont à supprimer (`_forget_media`), de préférence une fois self._lock libéré."""
        forgotten = []
        for old in list(self._jobs.values()):
            if len(self._jobs) <= MAX_JOBS_KEPT:
                break
            if not old.busy and not old.queued:  # la file d'attente garde ses transcriptions
                del self._jobs[old.id]
                old.cancel_event.set()
                forgotten.append(old)
        return forgotten

    @staticmethod
    def _forget_media(job: Job) -> None:
        """Supprime le fichier audio ou vidéo et les fichiers de travail (le texte reste)."""
        if job.render is not None:
            job.render.cancel_event.set()
        shutil.rmtree(job.work_dir, ignore_errors=True)

    def cleanup(self) -> None:
        """Supprime tous les fichiers de travail (à la fermeture de l'application)."""
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            job.cancel_event.set()
            self._forget_media(job)

    def restore(self, job_id: str) -> Optional[Job]:
        """Rouvre une transcription de l'historique : le texte, les sous-titres
        corrigés et le style, la miniature, et le fichier audio ou vidéo s'il avait été lu
        là où il est et qu'il n'a pas bougé (sinon, texte seulement)."""
        data = history.load(job_id)
        if data is None:
            return None
        try:
            transcript = history.transcript_from_dict(data["transcript"])
            source = data.get("source_path")
            source_path = Path(source) if isinstance(source, str) and source and Path(source).is_file() else None
            job = Job(str(data.get("name") or transcript.source_name),
                      JobOptions(model_id=str(data.get("model_id", ""))), source_path)
            job.id = job_id
            job.transcript = transcript
            job.video = VideoInfo(**data["video"]) if data.get("video") else None
            job.audio = AudioInfo(**data["audio"]) if data.get("audio") else None
            job.names = {int(k): str(v) for k, v in (data.get("names") or {}).items()}
            cues = data.get("cues")
            if isinstance(cues, list):
                duration = max(job.video.duration if job.video else 0.0, transcript.duration)
                job.cues = cues_from_json(cues, duration)
            style = data.get("style")
            if isinstance(style, dict):
                job.style = SubtitleStyle.from_dict(style).to_dict()
            job.thumbnail = thumbnail.clean_design(data.get("thumbnail"))  # None : miniature à faire
            job.transcribed = bool(data.get("transcribed", True))
        except (KeyError, TypeError, ValueError):
            traceback.print_exc()
            return None
        job.status, job.stage, job.progress = "termine", "Terminé", 1.0
        job.created_at = float(data.get("created_at") or job.created_at)
        try:
            job.updated_at = float(data.get("updated_at") or job.created_at)
        except (TypeError, ValueError):
            job.updated_at = job.created_at
        job.started_at = data.get("started_at")
        job.finished_at = data.get("finished_at")
        with self._lock:
            existing = self._jobs.get(job_id)
            if existing is not None:
                shutil.rmtree(job.work_dir, ignore_errors=True)
                return existing
            self._jobs[job.id] = job
            forgotten = self._forget_oldest()
        for old in forgotten:
            self._forget_media(old)
        return job


    def open_video(self, job: Job) -> None:
        """Ouvre la vidéo d'un projet sans la transcrire (module Miniature) ;
        AudioError si le fichier n'a pas d'image."""
        info = probe(job.input_path)
        if info is None:
            raise AudioError("La miniature a besoin d'une vidéo : ce fichier n'a pas d'image.")
        job.video = info
        job.transcript = Transcript(source_name=job.source_name, language="", duration=info.duration,
                                    model_name="")
        job.transcribed = False
        job.status, job.stage, job.progress = "termine", "Terminé", 1.0
        job.started_at = job.finished_at = time.time()
        try:
            history.save(job)
        except Exception:
            traceback.print_exc()

    def replace_video(self, job: Job, path: Path, source_path: Optional[Path], force: bool = False) -> None:
        """Remplace la vidéo d'un projet par une autre version du même montage
        (volume ou couleurs corrigés…) : le texte, les sous-titres corrigés, le
        style et la miniature sont gardés.

        `path` : la nouvelle vidéo ; `source_path` : la même, si elle est lue là
        où elle est (sinon `path` est un fichier envoyé par la page, rangé dans le
        dossier de travail). VideoDurationMismatch si les durées diffèrent (sauf
        `force`), AudioError si ce n'est pas une vidéo."""
        info = probe(path)
        if info is None:
            raise AudioError("Ce fichier n'est pas une vidéo : choisissez la nouvelle version de la vidéo.")
        # Le son, lu une seule fois : sa durée (si le fichier ne la donne pas) et la forme d'onde.
        try:
            sound = decode_audio(str(path))
        except AudioError:
            sound = None  # vidéo sans son
        if info.duration <= 0 and sound is not None:
            info.duration = len(sound) / SAMPLE_RATE
        old = job.video.duration if job.video is not None else job.transcript.duration
        if not force and old > 0 and abs(info.duration - old) > DURATION_TOLERANCE:
            raise VideoDurationMismatch(old, info.duration)

        waveform = peaks(sound) if sound is not None else []
        del sound
        # L'ancienne vidéo, si c'était une copie envoyée par la page : supprimée.
        if job.source_path is None and job.input_path != path:
            job.input_path.unlink(missing_ok=True)
        if source_path is None:
            target = job.work_dir / ("entree" + path.suffix.lower())
            if path != target:
                path.replace(target)
            path = target
        job.source_path = source_path
        job.input_path = path
        job.video = info
        job.audio = None
        job.transcript.peaks = waveform
        job.proposals = None  # images proposées pour la miniature : à reprendre dans la nouvelle vidéo
        if job.render is not None:  # vidéo sous-titrée faite avec l'ancienne version : plus valable
            job.render.cancel_event.set()
            try:
                if job.work_dir in job.render.output_path.parents:  # pas une vidéo rangée près de l'original
                    job.render.output_path.unlink(missing_ok=True)
            except OSError:  # encore ouverte par FFmpeg (Windows) : supprimée avec le dossier de travail
                pass
            job.render = None
        with self._lock:
            self._waveforms_tried.discard(job.id)
        try:
            history.save(job)
        except OSError:  # disque plein, dossier en lecture seule… : le projet reste ouvert
            traceback.print_exc()

    def transcribe(self, job: Job, options: JobOptions) -> None:
        """Transcrit maintenant une vidéo ouverte sans transcription, dans le
        même projet (la miniature est gardée)."""
        job.options = options
        job.cancel_event = threading.Event()
        job.status, job.stage, job.progress, job.stage_progress = "en_attente", "En attente…", 0.0, 0.0
        job.steps, job.step_index, job.error, job.transcribe_error = [], -1, "", ""
        job.started_at = job.finished_at = None
        self.start(job)

    def waveform(self, job: Job) -> bool:
        """Forme d'onde d'une vidéo ouverte sans transcription : calculée à part, à la
        première demande de la page, pour que la vidéo s'ouvre tout de suite.
        Renvoie True tant que le calcul est en cours."""
        transcript = job.transcript
        if transcript is None or transcript.peaks or job.transcribed or not job.input_path.exists():
            return False
        with self._lock:
            if job.id in self._waveforms_running:
                return True
            if job.id in self._waveforms_tried:  # vidéo sans son
                return False
            self._waveforms_running.add(job.id)
        threading.Thread(target=self._compute_waveform, args=(job, transcript), name="forme-d-onde",
                         daemon=True).start()
        return True

    def _compute_waveform(self, job: Job, transcript: Transcript) -> None:
        try:
            transcript.peaks = peaks(decode_audio(str(job.input_path)))
        except AudioError:
            pass  # pas de piste audio : la frise reste sans forme d'onde
        except Exception:
            traceback.print_exc()
        with self._lock:
            self._waveforms_running.discard(job.id)
            self._waveforms_tried.add(job.id)
        if transcript.peaks and job.transcript is transcript:
            try:
                history.save(job)  # gardée pour la prochaine ouverture
            except Exception:
                traceback.print_exc()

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

    def busy_with(self) -> Optional[str]:
        """Ce qui est en cours de calcul, en une phrase (None si rien) : pour
        demander confirmation avant de fermer l'application."""
        with self._lock:
            pending = [job for job in self._jobs.values() if job.status in ("en_attente", "en_cours")]
            if len(pending) > 1:
                return i18n.tr("{n} transcriptions sont en cours ou en attente.", n=len(pending))
            if pending:
                return i18n.tr("La transcription de « {name} » est en cours.", name=pending[0].source_name)
            for job in self._jobs.values():
                if job.render is not None and job.render.status in ("en_attente", "en_cours"):
                    return i18n.tr("La vidéo sous-titrée de « {name} » est en cours de création.",
                                   name=job.source_name)
        return None

    def queue(self) -> list[Job]:
        """Les transcriptions de la file d'attente (accueil), dans l'ordre."""
        with self._lock:
            return [job for job in self._jobs.values() if job.queued]

    def clear_queue(self) -> None:
        """Retire de la file d'attente les transcriptions finies (elles restent
        dans l'historique)."""
        with self._lock:
            for job in self._jobs.values():
                if job.status not in ("en_attente", "en_cours"):
                    job.queued = False

    def cancel(self, job: Job) -> None:
        """Arrête une transcription ; une transcription qui attend son tour est
        annulée tout de suite (une vidéo ouverte sans transcription redevient
        alors le projet qu'elle était, voir `_back_to_project`)."""
        job.cancel_event.set()
        if job.status == "en_attente":
            if not job.transcribed and job.transcript is not None:
                self._back_to_project(job, job.transcript)
            else:
                job.status = "annule"
                job.stage = "Annulé"

    def discard(self, job: Job) -> None:
        """Oublie le projet et supprime ses fichiers (lent : hors de la boucle du serveur)."""
        with self._lock:
            self._jobs.pop(job.id, None)
        shutil.rmtree(job.work_dir, ignore_errors=True)

    def start(self, job: Job) -> None:
        """Met la transcription dans la file : elles sont faites une par une,
        dans l'ordre où elles ont été demandées."""
        with self._lock:
            job.run_token += 1
            token = job.run_token
        self._waiting.put((job, token))
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._work, daemon=True)
                self._worker.start()

    def _work(self) -> None:
        while True:
            job, token = self._waiting.get()
            try:
                self._run(job, token)
            except Exception:  # ne doit pas arriver : la file continue quand même
                traceback.print_exc()

    def _run(self, job: Job, token: Optional[int] = None) -> None:
        """`token` : numéro de la demande ; une demande remplacée par une plus
        récente (annulée puis redemandée) est ignorée, pour ne pas transcrire deux fois."""
        if token is not None and token != job.run_token:
            return
        # Vidéo ouverte sans transcription : en cas d'échec, le projet reste tel qu'il était.
        placeholder = None if job.transcribed else job.transcript
        with self._run_lock:
            if token is not None and token != job.run_token:
                return
            if job.cancel_event.is_set():
                if placeholder is not None:
                    self._back_to_project(job, placeholder)
                else:
                    job.status, job.stage = "annule", "Annulé"
                    shutil.rmtree(job.work_dir, ignore_errors=True)
                return
            job.status = "en_cours"
            job.started_at = time.time()
            try:
                with keep_awake("transcription en cours"):  # pas de mise en veille pendant le calcul
                    job.transcript = self._pipeline(job)
                job.transcribed = True
                job.status = "termine"
                job.stage = "Terminé"
                job.progress = 1.0
                job.finished_at = time.time()
                try:
                    history.save(job)  # pour rouvrir le texte plus tard, sans recalcul
                except Exception:  # disque plein, dossier en lecture seule… : le texte reste en mémoire
                    traceback.print_exc()

            except (JobCancelled, TranscriptionCancelled, DiarizationCancelled,

                    models.DownloadCancelled):
                if placeholder is not None:
                    self._back_to_project(job, placeholder)
                else:
                    job.status = "annule"
                    job.stage = "Annulé"
            except Exception as exc:
                if placeholder is not None:
                    self._back_to_project(job, placeholder, _friendly_error(exc))
                else:
                    job.error = _friendly_error(exc)
                    job.status = "erreur"
                traceback.print_exc()
            finally:
                job.eta_seconds = None
                job.finished_at = job.finished_at or time.time()
                if (job.video is None and job.audio is None) or job.status != "termine":
                    job.video = job.audio = None
                    shutil.rmtree(job.work_dir, ignore_errors=True)


    @staticmethod
    def _back_to_project(job: Job, placeholder: Transcript, error: str = "") -> None:
        """Transcription échouée ou annulée d'une vidéo ouverte sans transcription :
        le projet redevient tel qu'il était, sans passer par « erreur » ou « annulé »
        (la page, qui suit l'avancement, y verrait une transcription perdue)."""
        job.transcript, job.transcribe_error = placeholder, error
        job.stage, job.progress, job.error = "Terminé", 1.0, ""
        job.status = "termine"

    def _pipeline(self, job: Job) -> Transcript:
        options = job.options
        model = models.get_model(options.model_id)
        if not models.is_installed(model.id):
            raise RuntimeError(f"Le modèle {model.name} n'est pas téléchargé.")

        diarization_dir = None
        separate = options.diarize and options.num_speakers != 1
        needs_download = options.diarize and not models.is_installed(models.DIARIZATION_ID)
        if options.translate and not model.translates:
            raise RuntimeError(f"Le modèle {model.name} ne sait pas traduire : choisissez un autre "
                               "modèle (Whisper Large V3 ou Medium de préférence).")
        job.steps = (
            (["Téléchargement"] if needs_download else [])
            + ["Lecture", "Modèle", "Traduction" if options.translate else "Transcription", "Pauses"]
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
        if job.video is None:  # fichier audio : gardé pour le lecteur de la page
            job.audio = probe_audio(job.input_path) or AudioInfo(duration, "", job.input_path.suffix)
            if job.audio.duration <= 0:
                job.audio.duration = duration
        elif job.video.duration <= 0:  # durée absente du fichier : celle du son
            job.video.duration = duration
        waveform = peaks(audio)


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

        if options.translate:
            update = job.step("Reconnaissance de la parole et traduction en anglais", weights[2], weights[3],
                              show_eta=True, name="Traduction")
        else:
            update = job.step("Reconnaissance de la parole", weights[2], weights[3], show_eta=True,
                              name="Transcription")
        try:
            words, language = self.whisper.transcribe(
                whisper_model, audio, options.language, update, job.cancel_event, options.hotwords,
                translate=options.translate,
            )
        except Exception as exc:
            # La carte graphique NVIDIA a lâché (mémoire pleine…) : nouvel essai, une
            # seule fois, avec le processeur (plus lent, mais la transcription aboutit).
            if getattr(self.whisper, "device", "") != "cuda" or not gpu_failure(exc):
                raise
            traceback.print_exc()
            job.step("La carte graphique a échoué : nouvel essai avec le processeur", weights[1], weights[2],
                     name="Modèle")
            whisper_model = self.whisper.load(model.id, models.model_dir(model.id), cpu=True)
            self.whisper.device_note = ("La carte graphique NVIDIA a échoué pendant la transcription : "
                                        "transcription par le processeur.")
            update = job.step("Reconnaissance de la parole avec le processeur", weights[2], weights[3],
                              show_eta=True, name="Traduction" if options.translate else "Transcription")
            words, language = self.whisper.transcribe(
                whisper_model, audio, options.language, update, job.cancel_event, options.hotwords,
                translate=options.translate,
            )

        transcript = Transcript(
            source_name=job.source_name,
            language="en" if options.translate else language,  # la langue du texte
            duration=duration,
            model_name=model.name,
            words=words,
            peaks=waveform,
            translated_from=language if options.translate and language != "en" else "",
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
