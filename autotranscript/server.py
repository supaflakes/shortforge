"""Serveur local : il fait le lien entre la page web et le moteur de transcription.

Il n'écoute que sur l'ordinateur lui-même (127.0.0.1) : rien n'est accessible
depuis Internet ou depuis le réseau local.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import threading
import traceback
import urllib.parse
import uuid
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import (__version__, acceleration, cuts, emojis, faces, history, i18n, keywords, models, montage, passages,
               publish, review, subtitles, thumbnail, updates, video)

from .audio import AudioError
from .exporters import (
    FORMATS,
    SUBTITLE_PAUSE,
    ExportOptions,
    build_cues,
    clean_subtitle_text,
    export,
    export_filename,
    speaker_name,
)
from .fonts import DEFAULT_WIDTH, all_fonts
from .jobs import Job, JobManager, JobOptions, VideoDurationMismatch
from .languages import LANGUAGES, language_name
from .subtitles import SubtitleStyle, cue_to_json, cues_from_json, max_text_width, measure_for
from .transcript import Block, Word, paragraphs, speaker_blocks

STATIC_DIR = Path(__file__).resolve().parent / "static"
API_HEADER = "x-auto-transcript"
LANG_HEADER = "x-auto-transcript-lang"  # langue de la page (« fr » ou « en »)
PREVIEW_CHARS = 20000

downloads = models.DownloadManager()
jobs = JobManager(downloads)


def busy_with() -> str | None:
    """Ce qui est en cours (transcription, vidéo), en une phrase :
    pour demander confirmation avant de fermer l'application."""
    return jobs.busy_with()


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def index(request: Request) -> Response:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


def _lang(request: Request) -> str:
    """Langue de la page qui fait la demande (sinon, la dernière utilisée)."""
    lang = request.headers.get(LANG_HEADER, "")
    return lang if lang in i18n.LANGS else i18n.language()


async def info(request: Request) -> Response:
    # Appelé au chargement de la page : la langue est retenue pour les fenêtres
    # de l'ordinateur (Enregistrer sous, question avant de fermer…).
    if request.headers.get(LANG_HEADER) in i18n.LANGS:
        await run_in_threadpool(i18n.set_language, request.headers[LANG_HEADER])
    return JSONResponse(
        {
            "version": __version__,
            "languages": [{"code": c, "name": n} for c, n in LANGUAGES],
            "models_dir": str(models.MODELS_DIR),
            "engine": acceleration.engine_name(),  # « ctranslate2 » (faster-whisper) ou « mlx » (puce Apple)
        }
    )


# --------------------------------------------------------------------------
# Modèles
# --------------------------------------------------------------------------


async def list_models(request: Request) -> Response:
    # À part : la première vérification de la carte NVIDIA peut prendre
    # plusieurs secondes (réveil du pilote) ; le serveur continue de répondre.
    return JSONResponse(await run_in_threadpool(downloads.describe))


def _model_id(request: Request) -> str:
    model_id = request.path_params["model_id"]
    models.get_model(model_id)  # KeyError si inconnu
    return model_id


async def download_model(request: Request) -> Response:
    try:
        downloads.start(_model_id(request))
    except KeyError:
        return _error("Modèle inconnu.", 404)
    return JSONResponse({"ok": True})


async def cancel_download(request: Request) -> Response:
    try:
        downloads.cancel(_model_id(request))
    except KeyError:
        return _error("Modèle inconnu.", 404)
    return JSONResponse({"ok": True})


async def delete_model(request: Request) -> Response:
    try:
        model_id = _model_id(request)
    except KeyError:
        return _error("Modèle inconnu.", 404)
    if jobs.is_model_in_use(model_id):
        return _error("Ce modèle est utilisé par une transcription en cours : attendez la fin "
                      "ou annulez-la.", 409)
    # À côté : le moteur peut être en train de charger un modèle (il attend alors la fin).
    await run_in_threadpool(jobs.whisper.unload, model_id)
    note = await run_in_threadpool(downloads.delete, model_id)  # attend la fin d'un téléchargement annulé
    return JSONResponse({"ok": True, "note": note or ""})


# --------------------------------------------------------------------------
# Transcriptions
# --------------------------------------------------------------------------


def _job_options(params) -> JobOptions:
    """Réglages d'une transcription demandés par la page ; ValueError sinon."""
    model_id = params.get("model", "")
    try:
        model = models.get_model(model_id)
    except KeyError:
        model = None
    if model is None or model.kind != "whisper" or not models.is_installed(model_id):
        raise ValueError("Choisissez un modèle de transcription déjà téléchargé.")
    try:
        num_speakers = max(0, min(int(params.get("speakers", "0")), 20))
    except ValueError:
        num_speakers = 0
    language = params.get("language", "")
    if language not in {code for code, _ in LANGUAGES}:
        language = ""  # détection automatique
    translate = params.get("translate") == "1"
    if translate and not model.translates:
        raise ValueError(f"Le modèle {model.name} ne sait pas traduire : choisissez un autre "
                         "modèle (Whisper Large V3 ou Medium de préférence).")
    return JobOptions(
        model_id=model_id,
        language=language,
        diarize=params.get("diarize") == "1",
        num_speakers=num_speakers,
        hotwords=review.hotwords(review.load_lexicon()),
        translate=translate,
    )


UPLOAD_BLOCK = 4 * 1024 * 1024  # le fichier envoyé est écrit sur le disque par morceaux de 4 Mo


async def _receive_file(request: Request, path: Path) -> int:
    """Écrit le fichier envoyé par la page dans `path`, à côté de la boucle du
    serveur (qui continue de répondre pendant ce temps). Renvoie sa taille ;
    ValueError si le fichier est vide."""
    out = await run_in_threadpool(open, path, "wb")
    size = 0
    try:
        pending = bytearray()
        async for chunk in request.stream():
            pending.extend(chunk)
            size += len(chunk)
            if len(pending) >= UPLOAD_BLOCK:
                await run_in_threadpool(out.write, bytes(pending))
                pending.clear()
        if pending:
            await run_in_threadpool(out.write, bytes(pending))
    finally:
        await run_in_threadpool(out.close)
    if size == 0:
        raise ValueError("Le fichier envoyé est vide.")
    return size


async def _read_body(request: Request, limit: int) -> bytearray | None:
    """Le contenu envoyé par la page, en mémoire (None : plus de `limit` octets)."""
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            return None
    return data


async def create_job(request: Request) -> Response:
    params = request.query_params
    name = Path(params.get("name", "fichier")).name or "fichier"
    try:
        options = _job_options(params)
    except ValueError as exc:
        return _error(str(exc))
    queued = params.get("queue") == "1"  # plusieurs fichiers à la suite : file d'attente de l'accueil

    # Fenêtre de l'application : le fichier est lu directement là où il est
    # (pas de copie, et la transcription rouverte plus tard retrouvera sa vidéo).
    source = await run_in_threadpool(_source_path, params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    if source is not None:
        job = await run_in_threadpool(jobs.create, source.name, options, source)
        job.queued = queued
        jobs.start(job)
        return JSONResponse({"id": job.id})

    job = await run_in_threadpool(jobs.create, name, options)
    job.queued = queued
    job.stage = "Réception du fichier…"
    try:
        await _receive_file(request, job.input_path)
    except Exception as exc:
        await run_in_threadpool(jobs.discard, job)
        return _error(str(exc) or "La réception du fichier a échoué.")

    job.stage = "En attente…"
    jobs.start(job)
    return JSONResponse({"id": job.id})


async def open_video_project(request: Request) -> Response:
    """Module Miniature, depuis l'accueil : la vidéo est ouverte sans être
    transcrite (fichier de l'ordinateur « path », ou envoyé par la page)."""
    params = request.query_params
    source = await run_in_threadpool(_source_path, params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    options = JobOptions(model_id="")
    if source is not None:
        # Cette vidéo a déjà un projet (miniature commencée, ou transcription) : on le reprend.
        entries = await run_in_threadpool(history.list_entries)
        existing = next((e for e in entries if e.get("source_path") == str(source)), None)
        if existing is not None and await _job_or_404_id(existing["id"]) is not None:
            return JSONResponse({"id": existing["id"], "existing": True})
        job = await run_in_threadpool(jobs.create, source.name, options, source)
    else:
        job = await run_in_threadpool(jobs.create, Path(params.get("name", "video")).name or "video", options)
        try:
            await _receive_file(request, job.input_path)
        except Exception as exc:
            await run_in_threadpool(jobs.discard, job)
            return _error(str(exc) or "La réception du fichier a échoué.")
    try:
        await run_in_threadpool(jobs.open_video, job)
    except AudioError as exc:
        await run_in_threadpool(jobs.discard, job)
        return _error(str(exc))
    return JSONResponse({"id": job.id})


async def transcribe_project(request: Request) -> Response:
    """Transcrit une vidéo ouverte sans transcription (même projet : la
    miniature est gardée), avec les réglages de l'accueil."""
    job = await _job_or_404(request)
    if job is None:
        return _error("Transcription introuvable.", 404)
    if job.transcribed:
        return _error("Cette vidéo est déjà transcrite.")
    if job.busy:
        return _error("Cette vidéo est déjà en cours de transcription.", 409)
    if not job.input_path.exists():
        return _error(NO_VIDEO, 404)
    try:
        options = _job_options(request.query_params)
    except ValueError as exc:
        return _error(str(exc))
    jobs.transcribe(job, options)
    return JSONResponse({"id": job.id})


async def replace_video(request: Request) -> Response:
    """Remplace la vidéo du projet par une nouvelle version du même montage
    (volume corrigé…) : fichier de l'ordinateur (« path », lu là où il est) ou
    envoyé par la page. Le texte, les sous-titres et le style sont gardés.
    Durée différente : 409, sauf avec « force=1 » (l'utilisateur a confirmé)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    if job.video is None:
        return _error("Seule la vidéo d'un projet vidéo peut être remplacée.")
    if job.busy:
        return _error("Attendez la fin de la transcription ou de la création de la vidéo.", 409)
    params = request.query_params
    force = params.get("force") == "1"
    source = await run_in_threadpool(_source_path, params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    if source is not None:
        path = source
    else:
        job.work_dir.mkdir(parents=True, exist_ok=True)  # supprimé si la vidéo n'était plus là
        suffix = Path(params.get("name", "")).suffix.lower() or ".mp4"
        path = job.work_dir / f"remplacement-{uuid.uuid4().hex[:6]}{suffix}"
        try:
            await _receive_file(request, path)
        except Exception as exc:
            path.unlink(missing_ok=True)
            return _error(str(exc) or "La réception du fichier a échoué.")
    try:
        await run_in_threadpool(jobs.replace_video, job, path, source, force)
    except VideoDurationMismatch as exc:
        if source is None:
            path.unlink(missing_ok=True)
        return JSONResponse({"error": "Durée différente.", "mismatch": True,
                             "old_duration": exc.old, "new_duration": exc.new}, status_code=409)
    except AudioError as exc:
        if source is None:
            path.unlink(missing_ok=True)
        return _error(str(exc))
    return JSONResponse({"id": job.id})


def _network_path(value: str) -> bool:
    """Chemin vers un autre ordinateur du réseau (« \\\\serveur\\partage… » ou « //serveur/… ») ?"""
    return value.startswith(("\\\\", "//", "\\/", "/\\"))


def _source_path(value: str, network: bool = True) -> Path | None:
    """Chemin d'un fichier de l'ordinateur donné par la fenêtre de l'application
    (None s'il est vide, introuvable ou si ce n'est pas un fichier).
    `network` : False pour refuser un fichier d'un autre ordinateur du réseau
    (simple lecture d'informations, qui ne doit jamais aller sur le réseau)."""
    if not value or (not network and _network_path(value)):
        return None
    try:
        path = Path(value).expanduser()
        if not path.is_absolute() or not path.is_file() or path.stat().st_size == 0:
            return None
        return path.resolve()
    except (OSError, ValueError):
        return None


async def file_info(request: Request) -> Response:
    """Durée et nature (audio ou vidéo) d'un fichier de l'ordinateur, avant de
    lancer la transcription (fenêtre de l'application)."""
    # Un fichier d'un autre ordinateur du réseau (\\serveur\partage) seulement
    # si la demande vient sûrement de notre page (« same-origin ») : une simple
    # lecture venue d'ailleurs ne doit pas faire sortir l'application sur le réseau.
    ours = request.headers.get("sec-fetch-site", "").lower() == "same-origin"
    source = await run_in_threadpool(_source_path, request.query_params.get("path", ""), ours)
    if source is None:
        return _error("Fichier introuvable.", 404)

    def describe() -> dict:
        info = video.probe(source)
        audio = None if info is not None else video.probe_audio(source)
        duration = info.duration if info is not None else (audio.duration if audio is not None else 0.0)
        return {"name": source.name, "size": source.stat().st_size, "duration": duration,
                "kind": "video" if info is not None else "audio", "readable": info is not None or audio is not None}

    return JSONResponse(await run_in_threadpool(describe))


async def _job_or_404(request: Request) -> Job | None:
    return await _job_or_404_id(request.path_params["job_id"])


async def _job_or_404_id(job_id: str) -> Job | None:
    job = jobs.get(job_id)
    if job is not None:
        return job
    # Rouverte depuis l'historique (lecture du disque : à côté, sans bloquer le serveur).
    return await run_in_threadpool(jobs.restore, job_id)


def _media_version(job: Job) -> str:
    try:
        stat = job.input_path.stat()
    except OSError:
        return ""
    return f"{stat.st_mtime_ns:x}{stat.st_size:x}"


def _result(job: Job) -> dict:
    transcript = job.transcript
    blocks = speaker_blocks(transcript.words, lambda s: str(s))
    has_file = job.input_path.exists()  # le fichier audio ou vidéo est-il encore là ?
    media = None
    if job.video is not None:
        media = {**job.video.to_dict(), "playable": job.video.browser_playable and has_file}
    audio = None
    if job.audio is not None:
        audio = {**job.audio.to_dict(), "playable": job.audio.browser_playable and has_file}
    return {
        "language": transcript.language,
        "language_name": language_name(transcript.language),
        # Traduction : la langue parlée dans le fichier (vide : pas de traduction).
        "translated_from": transcript.translated_from,
        "source_language_name": language_name(transcript.translated_from) if transcript.translated_from else "",
        "duration": transcript.duration,
        "model_name": transcript.model_name,
        "has_speakers": transcript.has_speakers,
        "speakers": transcript.speakers,
        "names": {str(k): v for k, v in job.names.items()},
        "word_count": len(transcript.words),
        "warnings": transcript.warnings,
        "blocks": [
            {"speaker": b.speaker, "start": b.start, "end": b.end, "text": b.text} for b in blocks
        ],
        "peaks": transcript.peaks,
        "video": media,
        "audio": audio,
        "has_file": has_file,
        # Change quand la vidéo est remplacée : la page ne garde pas l'ancienne en mémoire.
        "media_version": _media_version(job) if has_file else "",
        "source_path": str(job.source_path) if job.source_path is not None else None,
        # Sous-titres corrigés à la main et style, gardés avec la transcription.
        "cues": [cue_to_json(c) for c in job.cues] if job.cues is not None else None,
        "style": job.style,
        "thumbnail": job.thumbnail,  # réglages de la miniature (None : pas encore faite)
        "own_thumbnail": history.image_path(job.id) is not None,  # miniature importée par l'utilisateur
        # False : vidéo ouverte pour sa miniature, pas encore transcrite (et pourquoi
        # la dernière transcription demandée a échoué, s'il y a lieu).
        "transcribed": job.transcribed,
        "transcribe_error": job.transcribe_error,
    }



async def job_status(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is None:
        return _error("Transcription introuvable.", 404)
    data = {
        "id": job.id,
        "name": job.source_name,
        "status": job.status,
        "stage": job.stage,
        "steps": job.steps,
        "step_index": job.step_index,
        "progress": job.progress,
        "stage_progress": job.stage_progress,
        "eta_seconds": job.eta_seconds,
        "error": job.error,
        "device": jobs.whisper.device,  # « cpu », « cuda » (carte NVIDIA) ou « mlx » (puce Apple)
        "device_note": jobs.whisper.device_note,  # pourquoi la carte graphique n'est pas utilisée (ou rien)
        "elapsed": (
            (job.finished_at or 0) - job.started_at
            if job.started_at and job.finished_at
            else None
        ),
    }
    if job.status == "termine" and job.transcript is not None:
        data["result"] = _result(job)
    return JSONResponse(data)


async def cancel_job(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is None:
        return _error("Transcription introuvable.", 404)
    jobs.cancel(job)
    return JSONResponse({"ok": True})


# --------------------------------------------------------------------------
# File d'attente : plusieurs fichiers transcrits à la suite
# --------------------------------------------------------------------------


def _queue_item(job: Job, position: int) -> dict:
    return {
        "id": job.id,
        "name": job.source_name,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "eta_seconds": job.eta_seconds,
        "error": job.error,
        "position": position,  # rang dans la file pour une transcription qui attend (1 : la prochaine)
        "kind": "video" if job.video is not None else ("audio" if job.audio is not None else ""),
        "duration": job.transcript.duration if job.transcript is not None else None,
        "word_count": len(job.transcript.words) if job.transcript is not None else None,
    }


async def list_queue(request: Request) -> Response:
    items = []
    waiting = 0
    for job in jobs.queue():
        if job.status == "en_attente":
            waiting += 1
        items.append(_queue_item(job, waiting if job.status == "en_attente" else 0))
    busy = any(item["status"] in ("en_attente", "en_cours") for item in items)
    return JSONResponse({"jobs": items, "busy": busy})


async def clear_queue(request: Request) -> Response:
    jobs.clear_queue()
    return JSONResponse({"ok": True})


async def set_names(request: Request) -> Response:
    """Noms donnés aux personnes (« Personne 1 » → « Marie »), gardés avec la transcription."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        names = {int(k): str(v).strip()[:60] for k, v in (body.get("names") or {}).items()}
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Noms invalides : {exc}")
    job.names = {k: v for k, v in names.items() if v}
    await run_in_threadpool(_remember, job)
    return JSONResponse({"names": {str(k): v for k, v in job.names.items()}})


async def set_cues(request: Request) -> Response:
    """Sous-titres corrigés à la main et style, gardés avec la transcription
    (« cues » : liste, ou null quand il n'y a plus de correction ; « style »)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise TypeError("corps invalide")
        if "cues" in body:
            cues = body["cues"]
            if cues is None:
                job.cues = None
            else:
                duration = max(job.video.duration if job.video else 0.0, job.transcript.duration)
                job.cues = cues_from_json(list(cues), duration)
        if "style" in body:
            style = body["style"]
            job.style = SubtitleStyle.from_dict(style).to_dict() if isinstance(style, dict) else None
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Sous-titres invalides : {exc}")
    await run_in_threadpool(_remember, job)
    return JSONResponse({"ok": True, "edited": job.cues is not None})


def _remember(job: Job) -> None:
    """Met à jour l'historique (corrections, noms des personnes, sous-titres)."""
    if job.status == "termine":
        try:
            history.save(job)
        except Exception:  # disque plein, dossier en lecture seule… : le texte reste en mémoire
            traceback.print_exc()



def _text_layout(job: Job, lang: str = "fr") -> dict:
    """Le texte mot par mot (numéro, horaires, texte, personne, vérifié) et sa
    mise en paragraphes (comme dans les exports : une réplique par personne,
    coupée en paragraphes lisibles), pour le texte cliquable de la page."""
    transcript = job.transcript
    words = list(transcript.words)
    if transcript.has_speakers:
        options = ExportOptions(names=dict(job.names), language=lang)
        blocks = speaker_blocks(words, lambda s: speaker_name(options, s))
    else:
        blocks = [Block(None, words)] if words else []
    layout = []
    position = 0
    for block in blocks:
        for paragraph in paragraphs(block.words):
            layout.append({"speaker": block.speaker, "from": position, "to": position + len(paragraph)})
            position += len(paragraph)
    return {
        "has_speakers": transcript.has_speakers,
        "words": [[w.id, round(w.start, 3), round(w.end, 3), w.text, w.speaker, w.checked] for w in words],
        "paragraphs": layout,
    }


async def job_text(request: Request) -> Response:
    """Le texte complet, mot par mot, pour le texte cliquable (fichiers audio)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    return JSONResponse(await run_in_threadpool(_text_layout, job, _lang(request)))


async def search_job(request: Request) -> Response:
    """Passages du texte qui correspondent à « q », avec leurs horaires."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    query = request.query_params.get("q", "")[:200]
    words = list(job.transcript.words)
    matches = await run_in_threadpool(review.search, words, query)
    return JSONResponse({"matches": matches})


# --------------------------------------------------------------------------
# Historique des transcriptions
# --------------------------------------------------------------------------


async def list_history(request: Request) -> Response:
    def describe() -> list[dict]:
        entries = history.list_entries()
        for entry in entries:
            job = jobs.get(entry["id"])
            source = entry.get("source_path")
            entry["has_file"] = (job is not None and job.input_path.exists()) or (
                isinstance(source, str) and _source_path(source) is not None  # fichier lu là où il est, toujours là
            )
        return entries

    # Lectures du disque (le fichier est-il toujours là ?) : à côté, sans bloquer le serveur.
    return JSONResponse({"entries": await run_in_threadpool(describe)})


async def delete_history(request: Request) -> Response:
    job_id = request.path_params["job_id"]
    await run_in_threadpool(history.delete, job_id)
    job = jobs.get(job_id)
    if job is not None and job.status in ("termine", "erreur", "annule"):
        await run_in_threadpool(jobs.discard, job)
    return JSONResponse({"ok": True})



def _export_options(body: dict, lang: str = "fr") -> ExportOptions:
    return ExportOptions(
        language=lang,
        format=str(body.get("format", "texte")),
        show_speakers=bool(body.get("show_speakers", True)),
        show_timestamps=bool(body.get("show_timestamps", False)),
        names={int(k): str(v) for k, v in (body.get("names") or {}).items()},
        words_per_subtitle=max(1, min(int(body.get("words_per_subtitle", 3)), 20)),
        max_chars=max(0, min(int(body.get("max_chars", 0)), 200)),
        uppercase=bool(body.get("uppercase", False)),
        remove_punctuation=bool(body.get("remove_punctuation", False)),
        split_on_sentences=bool(body.get("split_on_sentences", True)),
        pause_split=max(0.1, min(float(body.get("pause_split", SUBTITLE_PAUSE)), 10.0)),
    )


async def export_job(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        options = _export_options(body, _lang(request))
        if options.format not in FORMATS:
            return _error(f"Format d'export inconnu : {options.format}")
        preview = bool(body.get("preview", False))
        filename = export_filename(job.transcript, options.format)
        if preview and options.format == "word":
            options.format = "texte"  # aperçu en texte du document Word

        def make() -> tuple:
            exported = export(job.transcript, options)
            longest = ""
            if preview and options.format == "srt":  # le sous-titre le plus long, pour l'aperçu
                longest = max((c.text for c in build_cues(job.transcript, options)), key=len, default="")
            return exported, longest

        exported, longest = await run_in_threadpool(make)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Options d'export invalides : {exc}")

    if preview:
        text = exported.content.decode("utf-8")
        return JSONResponse(
            {
                "text": text[:PREVIEW_CHARS],
                "truncated": len(text) > PREVIEW_CHARS,
                "longest": longest,
                "filename": filename,
            }
        )
    return _attachment(exported.content, exported.filename, exported.media_type)


def _attachment(content: bytes, filename: str, media_type: str) -> Response:
    quoted = urllib.parse.quote(filename)
    ascii_name = filename.encode("ascii", "replace").decode().replace('"', "")
    return Response(
        content,
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}",
            "X-Filename": quoted,
        },
    )


# --------------------------------------------------------------------------
# Relecture : lexique et mots à vérifier
# --------------------------------------------------------------------------


async def get_lexicon(request: Request) -> Response:
    return JSONResponse({"words": review.load_lexicon()})


async def set_lexicon(request: Request) -> Response:
    try:
        body = await request.json()
        words = review.save_lexicon(body.get("words") or [])
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Lexique invalide : {exc}")
    except OSError as exc:
        return _error(f"Le lexique n'a pas pu être enregistré : {exc}", 500)
    return JSONResponse({"words": words})


async def _doubts(job: Job) -> dict:
    words = list(job.transcript.words)  # copie : le calcul se fait à côté
    lexicon = review.load_lexicon()
    return {"doubts": await run_in_threadpool(review.describe, words, lexicon), "lexicon": lexicon}


async def job_doubts(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    return JSONResponse(await _doubts(job))


async def review_doubt(request: Request) -> Response:
    """Un mot à vérifier est juste (« check ») ou corrigé (« fix ») ; un
    sous-titre a été corrigé à la main (« edit », reporté dans le texte) ; une
    correction est annulée ou rétablie (« restore »)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        action = body.get("action")
        ids = [int(i) for i in body.get("ids") or []]
        everywhere = bool(body.get("everywhere", False))
        no_punctuation = bool(body.get("remove_punctuation", False))
        changes = []
        if action == "fix":
            changes = review.fix(job.transcript, ids, str(body.get("text", "")), everywhere)
        elif action == "check":
            review.check(job.transcript, ids, everywhere)
        elif action == "edit":
            changes = review.edit(job.transcript, ids, str(body.get("text", "")), no_punctuation)
        elif action == "restore":
            for item in body.get("items") or []:
                anchor = item.get("after")
                review.restore(job.transcript, [int(i) for i in item.get("ids") or []],
                               [dict(w) for w in item.get("words") or []],
                               None if anchor is None else int(anchor))
        else:
            return _error("Action inconnue.")
        remember = str(body.get("remember") or "")
        if remember:
            review.add_to_lexicon(remember)
    except review.PassageChanged as exc:
        return _error(f"{exc} La liste des mots à vérifier a été mise à jour.", 409)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Demande invalide : {exc}")
    except OSError as exc:
        return _error(f"Le lexique n'a pas pu être enregistré : {exc}", 500)

    await run_in_threadpool(_remember, job)
    data = await _doubts(job)
    data["changes"] = [_change_json(change, no_punctuation) for change in changes]
    return JSONResponse(data)


def _change_json(change: review.Change, no_punctuation: bool) -> dict:
    """Un passage remplacé, pour la page : les nouveaux mots tels qu'affichés
    dans les sous-titres (avec ou sans ponctuation), et de quoi annuler ou
    rétablir (les mots complets d'avant et d'après)."""
    def shown(w: Word) -> dict:
        return {"id": w.id, "start": round(w.start, 3), "end": round(w.end, 3),
                "text": clean_subtitle_text(w.text, False, no_punctuation)}

    return {
        "ids": change.ids,
        "words": [shown(w) for w in change.after],
        "undo": {"ids": [w.id for w in change.after], "words": [review.word_record(w) for w in change.before],
                 "after": change.anchor},
        "redo": {"ids": change.ids, "words": [review.word_record(w) for w in change.after],
                 "after": change.anchor},
    }


# --------------------------------------------------------------------------
# Sous-titres incrustés dans la vidéo
# --------------------------------------------------------------------------


async def list_fonts(request: Request) -> Response:
    """Polices, mesures et réglages utilisés par l'aperçu de la page."""
    return JSONResponse({
        "fonts": [
            {"id": f.id, "name": f.name, "file": f.file, "line_height": f.line_height,
             "ascent": f.ascent, "cap_height": f.cap_height, "widths": f.widths}
            for f in all_fonts().values()
        ],
        "default_style": SubtitleStyle().to_dict(),
        "presets": subtitles.PRESETS,
        "speaker_colors": list(subtitles.SPEAKER_COLORS),
        "emojis": [{"code": e["code"], "char": e["char"]} for e in emojis.catalog()],
        "silences": list(cuts.SILENCES),
        "constants": {
            "emphasis_scale": subtitles.EMPHASIS_SCALE,
            "emoji_scale": emojis.EMOJI_SCALE,
            "emoji_gap": emojis.EMOJI_GAP,
            "vertical": list(video.VERTICAL),
            "zoom_scale": video.ZOOM_SCALE,
            "zoom_ramp": video.ZOOM_RAMP,
            "logo_margin": video.LOGO_MARGIN,
            "progress_height": subtitles.PROGRESS_HEIGHT,
            "bounce_scales": subtitles.BOUNCE_SCALES,
            "bounce_step_ms": subtitles.BOUNCE_STEP_MS,
            "slide_ms": subtitles.SLIDE_MS,
            "slide_offset": subtitles.SLIDE_OFFSET,

            "highlight_scale": subtitles.HIGHLIGHT_SCALE,
            "pop_scales": subtitles.POP_SCALES,
            "pop_step_ms": subtitles.POP_STEP_MS,
            "fade_ms": subtitles.FADE_MS,
            "shadow_offset": subtitles.SHADOW_OFFSET,
            "shadow_alpha": subtitles.SHADOW_ALPHA,
            "box_padding": subtitles.BOX_PADDING,
            "word_box_padding": subtitles.WORD_BOX_PADDING,
            "word_box_space_share": subtitles.WORD_BOX_SPACE_SHARE,
            "word_box_radius": subtitles.WORD_BOX_RADIUS,
            "default_width": DEFAULT_WIDTH,
        },
    })


async def _video_job(request: Request) -> Job | None:
    job = await _job_or_404(request)
    if job is None or job.transcript is None or job.video is None or not job.input_path.exists():
        return None
    return job


NO_VIDEO = "La vidéo n'est plus disponible : relancez la transcription du fichier."


async def make_cues(request: Request) -> Response:
    """Découpe la transcription en sous-titres, selon les réglages et le style."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        options = _export_options({**body, "uppercase": False, "max_chars": 0})
        style = SubtitleStyle.from_dict(body.get("style"))
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    cues = await run_in_threadpool(
        build_cues, job.transcript, options, measure_for(style), max_text_width(style), style.max_lines,
        subtitles.highlight_extra(style),
    )
    return JSONResponse({"cues": [cue_to_json(c) for c in cues]})


def _edited(body: dict, job: Job):
    style = SubtitleStyle.from_dict(body.get("style"))
    cues = cues_from_json(body.get("cues") or [], max(job.video.duration, job.transcript.duration))
    return cues, style


def _crop(body: dict, job: Job):
    """Recadrage demandé par la page (« crop » : {"position": 0 à 1}, ou rien)."""
    crop = body.get("crop")
    if not isinstance(crop, dict):
        return None
    position = crop.get("position", 0.5)
    if isinstance(position, bool) or not isinstance(position, (int, float)):
        raise TypeError("position du recadrage invalide")
    return video.vertical_crop(job.video, float(position))


def _follows_face(body: dict) -> bool:
    """La page demande-t-elle un cadrage qui suit le visage (« crop » : {"follow": true}) ?"""
    crop = body.get("crop")
    return isinstance(crop, dict) and crop.get("follow") is True


def _cut_settings(body) -> tuple[float, bool]:
    """Coupes demandées par la page (« silence » : durée en secondes, 0 pour
    ne rien couper ; « fillers » : retirer les hésitations)."""
    if not isinstance(body, dict):
        return 0.0, False
    silence = body.get("silence", 0)
    if isinstance(silence, bool) or not isinstance(silence, (int, float)):
        raise TypeError("durée des blancs invalide")
    silence = float(silence)
    if silence not in cuts.SILENCES:
        silence = min(cuts.SILENCES, key=lambda value: abs(value - silence))
    return silence, body.get("fillers") is True


def _duration(job: Job) -> float:
    return job.video.duration if job.video else job.transcript.duration


def _trim(job: Job, settings):
    """Extrait gardé (« trim » : [début, fin]), ou None pour toute la vidéo."""
    if not isinstance(settings, dict):
        return None
    return cuts.trim_span(settings.get("trim"), _duration(job))


def _removed(job: Job, settings) -> list[tuple[float, float]]:
    """Passages retirés à l'intérieur de la vidéo (ou de l'extrait) : blancs,
    hésitations, et ceux coupés à la main (« manual » : [[début, fin]])."""
    silence, fillers = _cut_settings(settings)
    duration = _duration(job)
    automatic = cuts.removed_spans(job.transcript.words, duration, silence, fillers) if silence or fillers else []
    manual = cuts.manual_spans(settings.get("manual"), duration) if isinstance(settings, dict) else []
    return cuts.combine(duration, automatic, manual)


def _all_removed(job: Job, settings) -> list[tuple[float, float]]:
    """Tout ce qui n'est pas dans la vidéo créée : les passages retirés, et
    ce qui est en dehors de l'extrait."""
    duration = _duration(job)
    return cuts.combine(duration, _removed(job, settings), cuts.outside(_trim(job, settings), duration))


async def cut_spans(request: Request) -> Response:
    """Passages retirés de la vidéo créée (blancs, hésitations, coupes à la
    main, dehors de l'extrait), pour la frise et l'aperçu."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        settings = await request.json()
        removed = _all_removed(job, settings)
        trim = _trim(job, settings)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    return JSONResponse({"removed": removed, "removed_total": round(cuts.removed_total(removed), 3),
                         "duration": job.video.duration, "trim": trim})


# --------------------------------------------------------------------------
# Montage : cadrage qui suit le visage, zooms, son, logo, musique
# --------------------------------------------------------------------------

_tracks: dict[tuple, list] = {}  # cadrages déjà calculés : (projet, fichier, début, fin) → trajet
MAX_TRACKS = 30
_tracks_lock = threading.Lock()
# Un verrou par cadrage en calcul : deux demandes pour la même vidéo attendent
# le même calcul (jusqu'à 90 s) au lieu de le faire deux fois.
_track_locks: dict[tuple, threading.Lock] = {}


def _frame_share(job: Job) -> float:
    """Largeur du cadre vertical, en part de la largeur de la vidéo (0 : pas de recadrage possible)."""
    crop = video.vertical_crop(job.video)
    return crop[2] / job.video.width if crop else 0.0


def _face_track(job: Job, trim) -> list[tuple[float, float]]:
    """Cadrage qui suit le visage : [(moment, cadrage de 0 à 1)], calculé une
    fois pour la vidéo (ou l'extrait) puis gardé en mémoire."""
    share = _frame_share(job)
    if not share:
        return []
    start, end = trim or (0.0, job.video.duration)
    key = (job.id, _media_version(job), round(start, 2), round(end, 2))
    with _tracks_lock:
        if key in _tracks:
            return _tracks[key]
        lock = _track_locks.setdefault(key, threading.Lock())
    try:
        with lock:
            with _tracks_lock:
                if key in _tracks:  # calculé pendant l'attente, par une autre demande
                    return _tracks[key]
            # Arrêté si le projet est oublié (fermeture, place faite pour d'autres projets).
            path = faces.follow(job.input_path, start, end, share, cancelled=lambda: jobs.get(job.id) is not job)
            if getattr(path, "complete", True):  # un calcul interrompu n'est pas gardé
                with _tracks_lock:
                    while len(_tracks) >= MAX_TRACKS:
                        _tracks.pop(next(iter(_tracks)))
                    _tracks[key] = path
            return path
    finally:
        with _tracks_lock:
            if key in _tracks:
                _track_locks.pop(key, None)


def _track_pixels(job: Job, path) -> tuple[tuple[float, int], ...]:
    """Le trajet du cadre en pixels : le bord gauche du cadre à chaque moment."""
    return tuple((moment, video.vertical_crop(job.video, position)[0]) for moment, position in path)


async def face_track(request: Request) -> Response:
    """Cadrage qui suit le visage, pour l'aperçu : {"track": [[moment, cadrage]]}
    (liste vide : aucun visage trouvé, le cadrage choisi à la main est gardé)."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        trim = _trim(job, await request.json())
        path = await run_in_threadpool(_face_track, job, trim)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    except Exception as exc:  # fichier illisible, modèle absent…
        traceback.print_exc()
        return _error(f"Le visage n'a pas pu être suivi : {exc}", 500)
    return JSONResponse({"track": path})


def _number(value, low: float, high: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return default
    return subtitles.clamp(float(value), low, high)


def _logo(body: dict, job: Job):
    """Logo demandé par la page (« logo » : {"corner", "size", "opacity"}) : le
    logo gardé est copié dans le dossier de travail du projet."""
    wanted = body.get("logo")
    source = montage.asset_path("logo")
    if not isinstance(wanted, dict) or source is None:
        return None
    corner = wanted.get("corner") if wanted.get("corner") in video.LOGO_CORNERS else "tr"
    job.work_dir.mkdir(parents=True, exist_ok=True)
    name = f"logo{source.suffix}"
    target = job.work_dir / name
    if not target.exists() or target.stat().st_mtime < source.stat().st_mtime or target.stat().st_size != source.stat().st_size:
        target.write_bytes(source.read_bytes())
    return video.Logo(name, corner, _number(wanted.get("size"), 0.05, 0.5, 0.18),
                      _number(wanted.get("opacity"), 0.1, 1.0, 1.0))


def _music(body: dict):
    """Musique de fond demandée par la page (« music » : {"volume", "duck"})."""
    wanted = body.get("music")
    source = montage.asset_path("music")
    if not isinstance(wanted, dict) or source is None:
        return None
    return video.Music(str(source), _number(wanted.get("volume"), 0.0, 1.0, 0.2), wanted.get("duck") is not False)


def _zooms(cues) -> tuple[tuple[float, float], ...]:
    return video.merge_zooms((cue.start, cue.end) for cue in cues if cue.zoom)


def _edit(body: dict, job: Job, cues) -> video.Edit:
    """Toutes les retouches demandées par la page pour la vidéo créée."""
    settings = body.get("cuts")
    trim = _trim(job, settings)
    crop = _crop(body, job)
    track: tuple = ()
    if crop and _follows_face(body):
        try:
            track = _track_pixels(job, _face_track(job, trim))
        except Exception:  # visage introuvable, fichier illisible… : le cadrage choisi à la main est gardé
            traceback.print_exc()
    sound = body.get("sound") if isinstance(body.get("sound"), dict) else {}
    return video.Edit(
        crop=crop, removed=tuple(_removed(job, settings)), trim=trim, track=track, zooms=_zooms(cues),
        normalize=sound.get("normalize") is True, denoise=sound.get("denoise") is True,
        progress=body.get("progress") is True, logo=_logo(body, job), music=_music(body),
    )


async def montage_state(request: Request) -> Response:
    """Le logo et la musique de fond gardés pour toutes les vidéos."""
    logo, music = montage.asset_path("logo"), montage.asset_path("music")
    return JSONResponse({
        "logo": {"name": montage.asset_name("logo"), "version": f"{logo.stat().st_mtime_ns:x}"} if logo else None,
        "music": {"name": montage.asset_name("music"), "version": f"{music.stat().st_mtime_ns:x}"} if music else None,
    })


def _asset_kind(request: Request) -> str:
    kind = request.path_params["kind"]
    if kind not in montage.KINDS:
        raise KeyError(kind)
    return kind


async def upload_asset(request: Request) -> Response:
    """Le logo ou la musique de fond choisis par l'utilisateur (« ?name= » : nom du fichier)."""
    try:
        kind = _asset_kind(request)
    except KeyError:
        return _error("Fichier inconnu.", 404)
    limit = montage.MAX_LOGO_BYTES if kind == "logo" else montage.MAX_MUSIC_BYTES
    data = await _read_body(request, limit)
    if data is None:
        return _error("Fichier trop volumineux.")
    if kind == "logo":
        extension = _image_extension(bytes(data[:16]))
        if not extension:
            return _error("Choisissez une image JPG, PNG ou WebP.")
    else:
        extension = montage.music_extension(bytes(data[:16]))
        if not extension:
            return _error("Choisissez un fichier de musique MP3, M4A, WAV, FLAC ou OGG.")
    name = Path(request.query_params.get("name", "")).name
    try:
        path = await run_in_threadpool(montage.save_asset, kind, bytes(data), extension, name)
        if kind == "music" and await run_in_threadpool(video.probe_audio, path) is None:
            await run_in_threadpool(montage.delete_asset, kind)
            return _error("Ce fichier de musique n'a pas pu être lu.")
    except OSError as exc:
        return _error(f"Le fichier n'a pas pu être gardé : {exc}", 500)
    return await montage_state(request)


async def asset_file(request: Request) -> Response:
    try:
        kind = _asset_kind(request)
    except KeyError:
        return _error("Fichier inconnu.", 404)
    path = montage.asset_path(kind)
    if path is None:
        return _error("Aucun fichier.", 404)
    return FileResponse(path, media_type=montage.KINDS[kind][path.suffix[1:]], headers={"Cache-Control": "no-store"})


async def delete_asset(request: Request) -> Response:
    try:
        kind = _asset_kind(request)
    except KeyError:
        return _error("Fichier inconnu.", 404)
    await run_in_threadpool(montage.delete_asset, kind)
    return await montage_state(request)


# --------------------------------------------------------------------------
# Meilleurs passages, texte de publication, nouvelle version
# --------------------------------------------------------------------------


async def best_passages(request: Request) -> Response:
    """Meilleurs passages d'une longue vidéo, à transformer en vidéos courtes."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    lexicon = await run_in_threadpool(review.load_lexicon)
    found = await run_in_threadpool(passages.propose, job.transcript.words, _duration(job), lexicon)
    return JSONResponse({"passages": found, "min_duration": passages.MIN_VIDEO_SECONDS})


async def publish_text(request: Request) -> Response:
    """Titres, description et mots-dièse proposés (« trim » : pour l'extrait seulement)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        trim = _trim(job, await request.json())
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    words = job.transcript.words
    if trim:
        words = [w for w in words if w.start >= trim[0] - 0.05 and w.end <= trim[1] + 0.05]
    lexicon = await run_in_threadpool(review.load_lexicon)
    return JSONResponse(await run_in_threadpool(publish.suggest, words, lexicon))


async def update_check(request: Request) -> Response:
    """Une version plus récente de l'application est-elle disponible ?"""
    return JSONResponse(await run_in_threadpool(updates.check))


async def suggest(request: Request) -> Response:
    """Mots-clés (« keywords »), emojis (« emojis ») ou zooms (« zooms ») proposés pour les sous-titres envoyés."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        cues = cues_from_json(body.get("cues") or [], max(job.transcript.duration, job.video.duration if job.video else 0))
        kind = body.get("kind")
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Demande invalide : {exc}")
    # cues_from_json remet les sous-titres en ordre et écarte ceux qui sont
    # invalides : chacun retrouve son numéro dans la liste de la page par son début.
    starts = [round(float(item.get("start", 0)), 3) for item in body.get("cues") or []]
    index = {start: i for i, start in enumerate(starts)}
    if kind == "keywords":
        lexicon = await run_in_threadpool(review.load_lexicon)
        originals = {w.id: w.text for w in job.transcript.words}
        found = keywords.suggest(cues, lexicon, originals)
        return JSONResponse({"keywords": [[index.get(round(cues[c].start, 3), -1), w] for c, w in found]})
    if kind == "emojis":
        found = emojis.suggest(cues)
        return JSONResponse({"emojis": [[index.get(round(cues[c].start, 3), -1), code] for c, code in found]})
    if kind == "zooms":
        lexicon = await run_in_threadpool(review.load_lexicon)
        originals = {w.id: w.text for w in job.transcript.words}
        found = keywords.suggest_zooms(cues, lexicon, originals)
        return JSONResponse({"zooms": [index.get(round(cues[c].start, 3), -1) for c in found]})
    return _error("Demande inconnue.")


async def video_file(request: Request) -> Response:
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    return FileResponse(job.input_path, media_type=_video_type(job.input_path))


async def media_file(request: Request) -> Response:
    """Le fichier audio ou vidéo d'origine, pour le lecteur de la page."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None or not job.input_path.exists():
        return _error("Le fichier n'est plus disponible : relancez la transcription.", 404)
    return FileResponse(job.input_path, media_type=_video_type(job.input_path))


MEDIA_TYPES = {
    ".mov": "video/quicktime", ".webm": "video/webm", ".mkv": "video/x-matroska", ".mp4": "video/mp4",
    ".m4v": "video/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".aac": "audio/aac",
    ".flac": "audio/flac", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".weba": "audio/webm",
}


def _video_type(path: Path) -> str:
    return MEDIA_TYPES.get(path.suffix.lower(), "video/mp4")



async def video_frame(request: Request) -> Response:
    """Aperçu exact : une image de la vidéo avec les sous-titres dessinés par FFmpeg."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        cues, style = _edited(body, job)
        time_s = subtitles.clamp(float(body.get("time", 0)), 0.0,
                                 max(job.video.duration, job.transcript.duration, 0.0))
        edit = await run_in_threadpool(_edit, body, job, cues)
        crop = edit.crop
        if crop and len(edit.track) > 1:  # le cadre suit le visage : sa place à ce moment
            crop = (video.track_at(edit.track, time_s), *crop[1:])
        progress_at = None
        if edit.progress:  # part de la vidéo créée déjà passée à ce moment
            removed = _all_removed(job, body.get("cuts"))
            length = max(job.video.duration - cuts.removed_total(removed), 0.01)
            progress_at = cuts.TimeMap(removed)(time_s) / length
        image = await run_in_threadpool(
            video.render_frame, job.input_path, job.work_dir, cues, style, job.video, time_s, 1280, crop,
            video.zoom_at(edit.zooms, time_s), progress_at, edit.logo,
        )
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    except video.VideoError as exc:
        return _error(str(exc), 500)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:  # disque plein, FFmpeg trop lent…
        return _error(f"L'aperçu n'a pas pu être créé : {exc}", 500)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def list_encoders(request: Request) -> Response:
    """Encodeur de la carte graphique utilisable sur cet ordinateur (détecté
    une fois, par un essai réel), pour l'option « Utiliser la carte graphique »."""
    profile = await run_in_threadpool(video.hardware_encoder)
    return JSONResponse({"hardware": profile, "name": video.hardware_name(profile)})


async def start_render(request: Request) -> Response:
    """Crée la vidéo avec les sous-titres ; « intro » (en secondes, 0 pour une
    seule image) : la miniature envoyée juste avant est posée sur le début.
    Sans sous-titres (module Miniature), la vidéo n'a que la miniature au début."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        cues, style = _edited(body, job)
        hardware = bool(body.get("hardware", False))
        edit = await run_in_threadpool(_edit, body, job, cues)
        intro = None
        if body.get("intro") is not None:
            if isinstance(body["intro"], bool) or not isinstance(body["intro"], (int, float)):
                raise TypeError("durée de la miniature invalide")
            if not job.intro_file or not (job.work_dir / job.intro_file).exists():
                return _error("La miniature du début de la vidéo n'a pas été préparée.")
            seconds = subtitles.clamp(float(body["intro"]), 0.0, 5.0)
            intro = video.Intro(job.intro_file, video.intro_frame_count(job.video, seconds))
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    if not cues and intro is None and not edit.changes_picture and not edit.changes_sound:
        return _error("Il n'y a aucun sous-titre à incruster.")
    profile = None
    if hardware:  # la carte doit savoir créer le format de l'original (H.264 ou H.265)
        hevc = video.output_codec(job.video) == "hevc"
        profile = await run_in_threadpool(video.hardware_encoder, None, hevc)
    _drop_render(job)
    job.render = video.Render(job.work_dir / video.output_name(job.source_name, job.video, _lang(request),
                                                              subtitles=bool(cues)))
    job.render.start(job.input_path, job.work_dir, cues, style, job.video, profile, intro, edit)
    _forget_old_intros(job)
    return JSONResponse(job.render.to_dict())


def _drop_render(job: Job) -> None:
    """Arrête la vidéo précédente du projet et supprime son fichier. Si FFmpeg
    l'écrit encore, c'est lui qui la supprime en s'arrêtant (video.burn) :
    sous Windows, un fichier ouvert ne peut pas être supprimé."""
    render = job.render
    if render is None:
        return
    render.cancel_event.set()
    # Seulement dans le dossier de travail : une vidéo de la série rangée à côté
    # de l'original appartient désormais à l'utilisateur.
    if render.status not in ("en_attente", "en_cours") and job.work_dir in render.output_path.parents:
        try:
            render.output_path.unlink(missing_ok=True)
        except OSError:
            pass


def _forget_old_intros(job: Job) -> None:
    """Supprime les miniatures du début préparées avant la dernière, sauf celle
    de la vidéo en cours de création (elle la lit encore)."""
    keep = {job.intro_file}
    if job.render is not None and job.render.intro is not None:
        keep.add(job.render.intro.file)
    try:
        old = [path for path in job.work_dir.glob("miniature-debut-*.png") if path.name not in keep]
    except OSError:
        return
    for path in old:
        try:
            path.unlink(missing_ok=True)
        except OSError:  # encore ouverte (Windows) : supprimée avec le dossier de travail
            pass


async def render_status(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is None or job.render is None:
        return _error("Aucun export en cours.", 404)
    return JSONResponse(job.render.to_dict())


async def cancel_render(request: Request) -> Response:
    job = await _job_or_404(request)
    if job is not None and job.render is not None:
        job.render.cancel_event.set()
    return JSONResponse({"ok": True})


async def render_file(request: Request) -> Response:
    job = await _job_or_404(request)
    render = job.render if job is not None else None
    if render is None or render.status != "termine" or not render.output_path.exists():
        return _error("La vidéo n'est pas disponible.", 404)
    return FileResponse(render.output_path, filename=render.output_path.name,
                        media_type=_video_type(render.output_path))


# --------------------------------------------------------------------------
# Traitement en série : les vidéos de la file d'attente créées l'une après
# l'autre, avec le même style et les mêmes réglages
# --------------------------------------------------------------------------


class Batch:
    """Une série de vidéos en cours de création (une seule série à la fois)."""

    def __init__(self) -> None:
        self.items: list[dict] = []  # {"id", "name", "status", "path", "error"} pour chaque vidéo
        self.renders: dict[str, video.Render] = {}
        self.running = False
        self.cancel_event = threading.Event()

    def to_dict(self) -> dict:
        items = []
        for item in self.items:
            render = self.renders.get(item["id"])
            progress = render.progress if render is not None and item["status"] == "en_cours" else 0.0
            items.append({**item, "progress": 1.0 if item["status"] == "termine" else progress})
        return {"running": self.running, "items": items}


batch = Batch()


def _free_path(folder: Path, name: str) -> Path:
    """Un nom de fichier libre dans `folder` : « nom (2).mp4 » si « nom.mp4 » existe déjà."""
    target = folder / name
    number = 2
    while target.exists():
        target = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
        number += 1
    return target


def _batch_one(job: Job, item: dict, body: dict, style: SubtitleStyle, options: ExportOptions,
               hardware: bool, lang: str) -> None:
    """Crée la vidéo d'un projet de la série, puis la range à côté du fichier d'origine."""
    cues = job.cues or build_cues(job.transcript, options, measure_for(style), max_text_width(style),
                                  style.max_lines, subtitles.highlight_extra(style))
    edit = _edit(body, job, cues)
    profile = video.hardware_encoder(None, video.output_codec(job.video) == "hevc") if hardware else None
    _drop_render(job)
    name = video.output_name(job.source_name, job.video, lang, subtitles=bool(cues))
    # Créée directement à côté du fichier d'origine, sous un nom provisoire
    # (« nom.part.mp4 » : FFmpeg reconnaît encore le format), renommée à la fin :
    # pas de copie, ni de vidéo en double dans le dossier temporaire.
    target = partial = None
    if job.source_path is not None:
        target = _free_path(job.source_path.parent, name)
        partial = _writable(target.with_name(f"{target.stem}.part{target.suffix}"))
    render = video.Render(partial or job.work_dir / name)  # dossier en lecture seule : dans le projet
    render.hardware, render.edit = profile, edit
    job.render = batch.renders[job.id] = render
    if batch.cancel_event.is_set():
        render.cancel_event.set()
    try:
        render._run(job.input_path, job.work_dir, cues, style, job.video)  # (attend la fin de la création)
    finally:
        if partial is not None and render.status != "termine":
            _remove_quietly(partial)
    if render.status == "annule":
        item["status"] = "annule"
    elif render.status != "termine":
        item["status"], item["error"] = "erreur", render.error or "La vidéo n'a pas pu être créée."
    else:
        if target is not None and partial is None:  # pas pu l'écrire à côté de l'original : on essaie de la copier
            temporary = target.with_name(target.name + ".part")
            try:
                shutil.copyfile(render.output_path, temporary)
                os.replace(temporary, target)
                item["path"] = str(target)
            except OSError as exc:  # dossier en lecture seule, disque plein… : elle reste dans le projet
                _remove_quietly(temporary)
                print(f"La vidéo n'a pas pu être rangée à côté de l'original : {exc}")
        elif target is not None:
            try:
                os.replace(partial, target)
                render.output_path = target
                item["path"] = str(target)
            except OSError as exc:  # le nom provisoire reste : la vidéo est quand même là
                print(f"La vidéo n'a pas pu être renommée : {exc}")
                item["path"] = str(partial)
        item["status"] = "termine"


def _writable(path: Path) -> Path | None:
    """`path` si un fichier peut y être créé (il est créé, vide), sinon None."""
    try:
        with open(path, "xb"):
            pass
        return path
    except OSError:
        return None


def _remove_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _batch_run(targets: list[Job], body: dict, style: SubtitleStyle, options: ExportOptions,
               hardware: bool, lang: str) -> None:
    try:
        for job, item in zip(targets, batch.items):
            if batch.cancel_event.is_set():
                item["status"] = "annule"
                continue
            item["status"] = "en_cours"
            try:
                _batch_one(job, item, body, style, options, hardware, lang)
            except Exception as exc:  # réglages invalides pour cette vidéo, fichier disparu…
                traceback.print_exc()
                item["status"], item["error"] = "erreur", f"Une erreur inattendue s'est produite : {exc}"
    finally:
        batch.running = False


def _batch_targets() -> list[Job]:
    """Les vidéos transcrites de la file d'attente, dont le fichier est toujours là."""
    return [job for job in jobs.queue()
            if job.status == "termine" and job.transcribed and job.video is not None
            and job.transcript is not None and job.transcript.words and job.input_path.exists()]


async def start_batch(request: Request) -> Response:
    """Crée la vidéo de chaque vidéo transcrite de la file d'attente, avec le
    style (« style »), le découpage (« cutting ») et les retouches envoyés
    (comme pour une seule vidéo, sans extrait ni coupe à la main)."""
    if batch.running:
        return _error("Des vidéos sont déjà en cours de création.", 409)
    # La série est réservée tout de suite, avant de lire la demande : deux
    # clics rapprochés ne lancent pas deux séries.
    batch.running = True
    started = False
    try:
        try:
            body = await request.json()
            style = SubtitleStyle.from_dict(body.get("style"))
            cutting = body.get("cutting") if isinstance(body.get("cutting"), dict) else {}
            options = _export_options({**cutting, "uppercase": False, "max_chars": 0})
            settings = body.get("cuts") if isinstance(body.get("cuts"), dict) else {}
            body = {**body, "cuts": {"silence": settings.get("silence", 0), "fillers": settings.get("fillers") is True}}
            _cut_settings(body["cuts"])
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            return _error(f"Réglages invalides : {exc}")
        targets = _batch_targets()
        if not targets:
            return _error("Aucune vidéo transcrite dans la file d'attente.")
        batch.items = [{"id": job.id, "name": job.source_name, "status": "en_attente", "path": "", "error": ""}
                       for job in targets]
        batch.renders = {}
        batch.cancel_event = threading.Event()
        args = (targets, body, style, options, bool(body.get("hardware", False)), _lang(request))
        threading.Thread(target=_batch_run, args=args, daemon=True).start()
        started = True
        return JSONResponse(batch.to_dict())
    finally:
        if not started:
            batch.running = False


async def batch_status(request: Request) -> Response:
    return JSONResponse({**batch.to_dict(), "ready": len(_batch_targets())})


async def cancel_batch(request: Request) -> Response:
    batch.cancel_event.set()
    for render in list(batch.renders.values()):
        render.cancel_event.set()
    return JSONResponse({"ok": True})


# --------------------------------------------------------------------------
# Miniature : image de la vidéo, styles, titres et images proposés
# --------------------------------------------------------------------------

MAX_IMAGE_BYTES = 40_000_000
IMAGE_TYPES = {"jpg": ("image/jpeg", b"\xff\xd8\xff"), "png": ("image/png", b"\x89PNG\r\n\x1a\n")}
OWN_IMAGE_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}  # miniature importée


def _image_extension(data: bytes) -> str:
    """« jpg », « png » ou « webp » d'après le début du fichier (vide : autre chose)."""
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return next((ext for ext, (_, magic) in IMAGE_TYPES.items() if data.startswith(magic)), "")


async def list_subtitle_styles(request: Request) -> Response:
    """Styles de sous-titres enregistrés par l'utilisateur (« Mes styles »)."""
    return JSONResponse({"mine": await run_in_threadpool(subtitles.load_styles)})


async def save_subtitle_style(request: Request) -> Response:
    try:
        body = await request.json()
        style, mine = await run_in_threadpool(subtitles.save_style, body)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Style invalide : {exc}")
    except OSError as exc:
        return _error(f"Le style n'a pas pu être enregistré : {exc}", 500)
    return JSONResponse({"style": style, "mine": mine})


async def delete_subtitle_style(request: Request) -> Response:
    try:
        mine = await run_in_threadpool(subtitles.delete_style, request.path_params["style_id"])
    except OSError as exc:
        return _error(f"Le style n'a pas pu être supprimé : {exc}", 500)
    return JSONResponse({"mine": mine})


async def list_thumbnail_styles(request: Request) -> Response:
    """Styles prêts à l'emploi et styles enregistrés, avec les valeurs de chaque calque."""
    mine = await run_in_threadpool(thumbnail.load_styles)
    return JSONResponse({
        "builtin": thumbnail.builtin_styles(),
        "mine": mine,
        "default_style": thumbnail.DEFAULT_STYLE,
        "layer_defaults": thumbnail.LAYER_DEFAULTS,
        "filter_defaults": thumbnail.FILTER_DEFAULTS,
    })


async def save_thumbnail_style(request: Request) -> Response:
    try:
        body = await request.json()
        style, mine = await run_in_threadpool(thumbnail.save_style, body)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Style invalide : {exc}")
    except OSError as exc:
        return _error(f"Le style n'a pas pu être enregistré : {exc}", 500)
    return JSONResponse({"style": style, "mine": mine})


async def delete_thumbnail_style(request: Request) -> Response:
    try:
        mine = await run_in_threadpool(thumbnail.delete_style, request.path_params["style_id"])
    except OSError as exc:
        return _error(f"Le style n'a pas pu être supprimé : {exc}", 500)
    return JSONResponse({"mine": mine})


async def set_thumbnail(request: Request) -> Response:
    """Réglages de la miniature, gardés avec la transcription (« design » : null pour les oublier)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise TypeError("corps invalide")
        job.thumbnail = thumbnail.clean_design(body.get("design"))
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages de la miniature invalides : {exc}")
    await run_in_threadpool(_remember, job)
    return JSONResponse({"ok": True})


def _frame_time(job: Job, value) -> float:
    return subtitles.clamp(float(value), 0.0, max(job.video.duration, job.transcript.duration, 0.0))


async def thumbnail_frame(request: Request) -> Response:
    """L'image de la vidéo choisie pour la miniature, en pleine taille (PNG),
    avec les sous-titres si « subtitles » (et « cues », « style »)."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        time_s = _frame_time(job, body.get("time", 0))
        cues, style = _edited(body, job) if body.get("subtitles") else (None, None)
        image = await run_in_threadpool(
            video.capture_frame, job.input_path, job.work_dir, job.video, time_s, cues, style
        )
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        return _error(f"Réglages invalides : {exc}")
    except video.VideoError as exc:
        return _error(str(exc), 500)
    except (OSError, subprocess.SubprocessError) as exc:
        return _error(f"L'image de la vidéo n'a pas pu être lue : {exc}", 500)
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})


async def thumbnail_small_frame(request: Request) -> Response:
    """Petite image de la vidéo (images proposées), en JPEG."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        time_s = _frame_time(job, request.query_params.get("time", "0"))
        height = int(subtitles.clamp(float(request.query_params.get("height", "240")), 60, 720))
        image = await run_in_threadpool(
            video.capture_frame, job.input_path, job.work_dir, job.video, time_s, None, None, height
        )
    except ValueError as exc:
        return _error(f"Demande invalide : {exc}")
    except video.VideoError as exc:
        return _error(str(exc), 500)
    except (OSError, subprocess.SubprocessError) as exc:
        return _error(f"L'image de la vidéo n'a pas pu être lue : {exc}", 500)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


async def thumbnail_proposals(request: Request) -> Response:
    """Moments de la vidéo qui feraient une bonne miniature (calculés une fois par vidéo)."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    return JSONResponse({"frames": await run_in_threadpool(_proposals, job)})


def _proposals(job: Job) -> list:
    """Images proposées pour la miniature, calculées une seule fois même si la
    page les demande deux fois de suite (la seconde demande attend la première)."""
    with job.proposals_lock:
        if job.proposals is None:
            duration = max(job.video.duration, job.transcript.duration)
            try:
                job.proposals = thumbnail.propose_frames(job.input_path, duration)
            except Exception:  # vidéo illisible par PyAV : pas de proposition, le reste fonctionne
                traceback.print_exc()
                job.proposals = []
        return job.proposals


async def job_waveform(request: Request) -> Response:
    """Forme d'onde de la frise ; « pending » : encore en calcul (vidéo ouverte sans transcription)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    pending = jobs.waveform(job)
    return JSONResponse({"peaks": job.transcript.peaks, "pending": pending})


async def thumbnail_titles(request: Request) -> Response:
    """Titres proposés : des phrases courtes de la transcription (« time » : moment de l'image)."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        at = float(request.query_params["time"]) if request.query_params.get("time") else None
    except ValueError:
        at = None
    titles = await run_in_threadpool(thumbnail.title_suggestions, list(job.transcript.words), at)
    return JSONResponse({"titles": titles})


async def upload_thumbnail_image(request: Request) -> Response:
    """La miniature dessinée par la page : à enregistrer (« kind=export »), ou à
    poser au début de la vidéo (« kind=intro », en PNG)."""
    job = await _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    params = request.query_params
    kind = params.get("kind", "")
    image_format = params.get("format", "")
    if kind not in ("export", "intro") or image_format not in IMAGE_TYPES or (kind == "intro" and image_format != "png"):
        return _error("Demande invalide.")
    data = await _read_body(request, MAX_IMAGE_BYTES)
    if data is None:
        return _error("Image trop volumineuse.")
    if not data.startswith(IMAGE_TYPES[image_format][1]):
        return _error("Image invalide.")
    # Un nom de fichier à chaque fois : une vidéo en cours de création garde la sienne.
    name = f"miniature-{'debut' if kind == 'intro' else 'export'}-{uuid.uuid4().hex[:8]}.{image_format}"

    def write() -> None:
        job.work_dir.mkdir(parents=True, exist_ok=True)
        (job.work_dir / name).write_bytes(bytes(data))

    try:
        await run_in_threadpool(write)
    except OSError as exc:
        return _error(f"La miniature n'a pas pu être préparée : {exc}", 500)
    if kind == "intro":
        job.intro_file = name
        await run_in_threadpool(_forget_old_intros, job)
        return JSONResponse({"ok": True})
    if job.thumbnail_file is not None:
        job.thumbnail_file[0].unlink(missing_ok=True)
    size = params.get("size", "9:16") if params.get("size") in thumbnail.FORMATS else "9:16"
    filename = thumbnail.image_name(job.source_name, image_format, size, _lang(request))
    job.thumbnail_file = (job.work_dir / name, filename)
    return JSONResponse({"filename": filename, "size": len(data)})


async def upload_own_thumbnail(request: Request) -> Response:
    """Sa propre miniature, faite dans un autre logiciel (JPG, PNG ou WebP) :
    gardée avec le projet, elle remplace la précédente."""
    job = await _job_or_404(request)
    if job is None or job.transcript is None or job.video is None:
        return _error("Transcription introuvable.", 404)
    data = await _read_body(request, MAX_IMAGE_BYTES)
    if data is None:
        return _error("Image trop volumineuse.")
    extension = _image_extension(bytes(data[:16]))
    if not extension:
        return _error("Choisissez une image JPG, PNG ou WebP.")
    try:
        await run_in_threadpool(history.save_image, job.id, bytes(data), extension)
    except OSError as exc:
        return _error(f"L'image n'a pas pu être gardée : {exc}", 500)
    return JSONResponse({"ok": True})


async def own_thumbnail(request: Request) -> Response:
    """La miniature importée pour ce projet."""
    job = await _job_or_404(request)
    path = history.image_path(job.id) if job is not None else None
    if path is None:
        return _error("Aucune miniature importée.", 404)
    return FileResponse(path, media_type=OWN_IMAGE_TYPES[path.suffix[1:]], headers={"Cache-Control": "no-store"})


async def thumbnail_image(request: Request) -> Response:
    """La dernière miniature préparée (« kind=export »), à enregistrer sur l'ordinateur."""
    job = await _job_or_404(request)
    saved = job.thumbnail_file if job is not None else None
    if saved is None or not saved[0].exists():
        return _error("La miniature n'est pas disponible.", 404)
    media_type = IMAGE_TYPES["png" if saved[0].suffix == ".png" else "jpg"][0]
    return FileResponse(saved[0], filename=saved[1], media_type=media_type)


# --------------------------------------------------------------------------
# Protection : seule la page de l'application peut déclencher des actions.
# --------------------------------------------------------------------------


class InterfaceFiles(StaticFiles):
    """Fichiers de l'interface, toujours revérifiés par la fenêtre : après une
    mise à jour de l'application, elle ne garde pas d'anciens fichiers."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _own_origin(origin: str, scope) -> bool:
    """L'adresse « Origin » est-elle celle de l'application elle-même
    (http://127.0.0.1:port ou http://localhost:port, sur le port du serveur) ?"""
    try:
        parsed = urllib.parse.urlsplit(origin)
        port = parsed.port
    except ValueError:
        return False
    server_port = (scope.get("server") or (None, None))[1]
    if port is None:
        port = 80
    if server_port is None:
        server_port = 80
    return parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost") and port == server_port


class RequireAppHeader:
    """Refuse les demandes qui ne viennent pas de notre page.

    - Actions (POST, DELETE…) : il faut l'en-tête de l'application, qu'un autre
      site ouvert dans le navigateur ne peut pas ajouter.
    - Toutes les demandes à « /api/ », lectures comprises : refusées si le
      navigateur dit qu'elles viennent d'un autre site (« Sec-Fetch-Site »,
      « Origin »). Un autre site ne peut donc pas faire lire à l'application un
      fichier de son choix. Les vidéos et images affichées par la page
      elle-même viennent du même site : elles passent.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            refused = False
            if scope.get("path", "").startswith("/api/"):
                site = headers.get(b"sec-fetch-site", b"").decode("latin-1").strip().lower()
                origin = headers.get(b"origin")
                if site in ("cross-site", "same-site"):
                    refused = True
                elif origin is not None and not _own_origin(origin.decode("latin-1"), scope):
                    refused = True
            if scope["method"] not in ("GET", "HEAD") and headers.get(API_HEADER.encode()) != b"1":
                refused = True
            if refused:
                response = _error("Requête refusée.", 403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


routes = [
    Route("/", index),
    Route("/api/info", info),
    Route("/api/models", list_models),
    Route("/api/models/{model_id}/download", download_model, methods=["POST"]),
    Route("/api/models/{model_id}/cancel", cancel_download, methods=["POST"]),
    Route("/api/models/{model_id}", delete_model, methods=["DELETE"]),
    Route("/api/jobs", create_job, methods=["POST"]),
    Route("/api/projects", open_video_project, methods=["POST"]),
    Route("/api/jobs/{job_id}/transcribe", transcribe_project, methods=["POST"]),
    Route("/api/jobs/{job_id}/replace-video", replace_video, methods=["POST"]),
    Route("/api/jobs/{job_id}", job_status),
    Route("/api/jobs/{job_id}/cancel", cancel_job, methods=["POST"]),
    Route("/api/queue", list_queue),
    Route("/api/queue/clear", clear_queue, methods=["POST"]),
    Route("/api/jobs/{job_id}/names", set_names, methods=["POST"]),
    Route("/api/jobs/{job_id}/cues", set_cues, methods=["PUT"]),
    Route("/api/file-info", file_info),
    Route("/api/jobs/{job_id}/search", search_job),
    Route("/api/jobs/{job_id}/text", job_text),
    Route("/api/jobs/{job_id}/media", media_file),
    Route("/api/jobs/{job_id}/peaks", job_waveform),
    Route("/api/history", list_history),
    Route("/api/history/{job_id}", delete_history, methods=["DELETE"]),
    Route("/api/jobs/{job_id}/export", export_job, methods=["POST"]),

    Route("/api/lexicon", get_lexicon, methods=["GET"]),
    Route("/api/lexicon", set_lexicon, methods=["POST"]),
    Route("/api/jobs/{job_id}/review", job_doubts, methods=["GET"]),
    Route("/api/jobs/{job_id}/review", review_doubt, methods=["POST"]),
    Route("/api/fonts", list_fonts),
    Route("/api/encoders", list_encoders),
    Route("/api/jobs/{job_id}/cues", make_cues, methods=["POST"]),
    Route("/api/jobs/{job_id}/video", video_file),
    Route("/api/jobs/{job_id}/frame", video_frame, methods=["POST"]),
    Route("/api/jobs/{job_id}/render", start_render, methods=["POST"]),
    Route("/api/jobs/{job_id}/render", render_status, methods=["GET"]),
    Route("/api/jobs/{job_id}/render/cancel", cancel_render, methods=["POST"]),
    Route("/api/jobs/{job_id}/render/file", render_file),
    Route("/api/jobs/{job_id}/cuts", cut_spans, methods=["POST"]),
    Route("/api/jobs/{job_id}/suggest", suggest, methods=["POST"]),
    Route("/api/jobs/{job_id}/track", face_track, methods=["POST"]),
    Route("/api/jobs/{job_id}/passages", best_passages),
    Route("/api/jobs/{job_id}/publish", publish_text, methods=["POST"]),
    Route("/api/montage", montage_state),
    Route("/api/montage/{kind}", upload_asset, methods=["PUT"]),
    Route("/api/montage/{kind}", asset_file, methods=["GET"]),
    Route("/api/montage/{kind}", delete_asset, methods=["DELETE"]),
    Route("/api/update", update_check),
    Route("/api/batch", start_batch, methods=["POST"]),
    Route("/api/batch", batch_status, methods=["GET"]),
    Route("/api/batch/cancel", cancel_batch, methods=["POST"]),
    Route("/api/subtitle-styles", list_subtitle_styles, methods=["GET"]),
    Route("/api/subtitle-styles", save_subtitle_style, methods=["POST"]),
    Route("/api/subtitle-styles/{style_id}", delete_subtitle_style, methods=["DELETE"]),
    Route("/api/thumbnail/styles", list_thumbnail_styles, methods=["GET"]),
    Route("/api/thumbnail/styles", save_thumbnail_style, methods=["POST"]),
    Route("/api/thumbnail/styles/{style_id}", delete_thumbnail_style, methods=["DELETE"]),
    Route("/api/jobs/{job_id}/thumbnail", set_thumbnail, methods=["PUT"]),
    Route("/api/jobs/{job_id}/thumbnail/frame", thumbnail_frame, methods=["POST"]),
    Route("/api/jobs/{job_id}/thumbnail/frame", thumbnail_small_frame, methods=["GET"]),
    Route("/api/jobs/{job_id}/thumbnail/proposals", thumbnail_proposals),
    Route("/api/jobs/{job_id}/thumbnail/titles", thumbnail_titles),
    Route("/api/jobs/{job_id}/thumbnail/image", upload_thumbnail_image, methods=["PUT"]),
    Route("/api/jobs/{job_id}/thumbnail/image", thumbnail_image, methods=["GET"]),
    Route("/api/jobs/{job_id}/thumbnail/own", upload_own_thumbnail, methods=["PUT"]),
    Route("/api/jobs/{job_id}/thumbnail/own", own_thumbnail, methods=["GET"]),
    Mount("/static", InterfaceFiles(directory=STATIC_DIR), name="static"),
]


def _tidy_up() -> None:
    try:
        models.remove_abandoned_downloads()
        history.remove_leftovers()
    except Exception:
        traceback.print_exc()


@contextlib.asynccontextmanager
async def lifespan(app):
    video.cleanup_old_work_dirs()
    models.remove_flagged()  # suppressions remises au démarrage (bibliothèques NVIDIA en cours d'utilisation)
    # Téléchargements interrompus oubliés depuis longtemps, fichiers temporaires de l'historique.
    threading.Thread(target=_tidy_up, name="rangement", daemon=True).start()
    acceleration.prepare_nvidia_libraries(models.nvidia_libraries_dir())
    # La carte NVIDIA est cherchée dès le démarrage, en arrière-plan : la liste
    # des modèles, demandée par la page juste après, n'a souvent plus à l'attendre.
    threading.Thread(target=acceleration.nvidia_cards, name="carte-nvidia", daemon=True).start()
    yield
    jobs.cleanup()  # vidéos et fichiers de travail supprimés à la fermeture


app = Starlette(
    routes=routes,
    lifespan=lifespan,
    middleware=[
        Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),
        Middleware(RequireAppHeader),
    ],
)
