"""Serveur local : il fait le lien entre la page web et le moteur de transcription.

Il n'écoute que sur l'ordinateur lui-même (127.0.0.1) : rien n'est accessible
depuis Internet ou depuis le réseau local.
"""

from __future__ import annotations

import contextlib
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

from . import (__version__, acceleration, history, i18n, models, music, music_generation, music_library, review,
               subtitles, thumbnail, video)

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
from .jobs import Job, JobManager, JobOptions
from .languages import LANGUAGES, language_name
from .subtitles import SubtitleStyle, cue_to_json, cues_from_json, max_text_width, measure_for
from .transcript import Block, Word, paragraphs, speaker_blocks

STATIC_DIR = Path(__file__).resolve().parent / "static"
API_HEADER = "x-auto-transcript"
LANG_HEADER = "x-auto-transcript-lang"  # langue de la page (« fr » ou « en »)
PREVIEW_CHARS = 20000

downloads = models.DownloadManager()
jobs = JobManager(downloads)
music_downloads = music.MusicDownloads()
music_maker = music_generation.MusicGenerator(music_downloads)


def busy_with() -> str | None:
    """Ce qui est en cours (transcription, vidéo, musique), en une phrase :
    pour demander confirmation avant de fermer l'application."""
    return jobs.busy_with() or music_maker.busy_with()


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
    jobs.whisper.unload(model_id)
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
    source = _source_path(params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    if source is not None:
        job = jobs.create(source.name, options, source)
        job.queued = queued
        jobs.start(job)
        return JSONResponse({"id": job.id})

    job = jobs.create(name, options)
    job.queued = queued
    job.stage = "Réception du fichier…"
    try:
        size = 0
        with open(job.input_path, "wb") as out:
            async for chunk in request.stream():
                out.write(chunk)
                size += len(chunk)
        if size == 0:
            raise ValueError("Le fichier envoyé est vide.")
    except Exception as exc:
        jobs.discard(job)
        return _error(str(exc) or "La réception du fichier a échoué.")

    job.stage = "En attente…"
    jobs.start(job)
    return JSONResponse({"id": job.id})


async def open_video_project(request: Request) -> Response:
    """Module Miniature, depuis l'accueil : la vidéo est ouverte sans être
    transcrite (fichier de l'ordinateur « path », ou envoyé par la page)."""
    params = request.query_params
    source = _source_path(params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    options = JobOptions(model_id="")
    if source is not None:
        # Cette vidéo a déjà un projet (miniature commencée, ou transcription) : on le reprend.
        entries = await run_in_threadpool(history.list_entries)
        existing = next((e for e in entries if e.get("source_path") == str(source)), None)
        if existing is not None and _job_or_404_id(existing["id"]) is not None:
            return JSONResponse({"id": existing["id"], "existing": True})
        job = jobs.create(source.name, options, source)
    else:
        job = jobs.create(Path(params.get("name", "video")).name or "video", options)
        try:
            size = 0
            with open(job.input_path, "wb") as out:
                async for chunk in request.stream():
                    out.write(chunk)
                    size += len(chunk)
            if size == 0:
                raise ValueError("Le fichier envoyé est vide.")
        except Exception as exc:
            jobs.discard(job)
            return _error(str(exc) or "La réception du fichier a échoué.")
    try:
        await run_in_threadpool(jobs.open_video, job)
    except AudioError as exc:
        jobs.discard(job)
        return _error(str(exc))
    return JSONResponse({"id": job.id})


async def transcribe_project(request: Request) -> Response:
    """Transcrit une vidéo ouverte sans transcription (même projet : la
    miniature est gardée), avec les réglages de l'accueil."""
    job = _job_or_404(request)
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


def _source_path(value: str) -> Path | None:
    """Chemin d'un fichier de l'ordinateur donné par la fenêtre de l'application
    (None s'il est vide, introuvable ou si ce n'est pas un fichier)."""
    if not value:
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
    source = _source_path(request.query_params.get("path", ""))
    if source is None:
        return _error("Fichier introuvable.", 404)

    def describe() -> dict:
        info = video.probe(source)
        audio = None if info is not None else video.probe_audio(source)
        duration = info.duration if info is not None else (audio.duration if audio is not None else 0.0)
        return {"name": source.name, "size": source.stat().st_size, "duration": duration,
                "kind": "video" if info is not None else "audio", "readable": info is not None or audio is not None}

    return JSONResponse(await run_in_threadpool(describe))


def _job_or_404(request: Request) -> Job | None:
    return _job_or_404_id(request.path_params["job_id"])


def _job_or_404_id(job_id: str) -> Job | None:
    return jobs.get(job_id) or jobs.restore(job_id)  # ou rouverte depuis l'historique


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
    job = _job_or_404(request)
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
    job = _job_or_404(request)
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
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        names = {int(k): str(v).strip()[:60] for k, v in (body.get("names") or {}).items()}
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Noms invalides : {exc}")
    job.names = {k: v for k, v in names.items() if v}
    await run_in_threadpool(_remember, job)
    return JSONResponse({"names": {str(k): v for k, v in job.names.items()}})


async def set_cues(request: Request) -> Response:
    """Sous-titres corrigés à la main et style, gardés avec la transcription
    (« cues » : liste, ou null quand il n'y a plus de correction ; « style »)."""
    job = _job_or_404(request)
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
    except (ValueError, TypeError, AttributeError) as exc:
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
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    return JSONResponse(await run_in_threadpool(_text_layout, job, _lang(request)))


async def search_job(request: Request) -> Response:
    """Passages du texte qui correspondent à « q », avec leurs horaires."""
    job = _job_or_404(request)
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
    entries = await run_in_threadpool(history.list_entries)
    for entry in entries:
        job = jobs.get(entry["id"])
        source = entry.get("source_path")
        entry["has_file"] = (job is not None and job.input_path.exists()) or (
            isinstance(source, str) and _source_path(source) is not None  # fichier lu là où il est, toujours là
        )
    return JSONResponse({"entries": entries})


async def delete_history(request: Request) -> Response:
    job_id = request.path_params["job_id"]
    await run_in_threadpool(history.delete, job_id)
    job = jobs.get(job_id)
    if job is not None and job.status in ("termine", "erreur", "annule"):
        jobs.discard(job)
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
    job = _job_or_404(request)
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
        exported = await run_in_threadpool(export, job.transcript, options)
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Options d'export invalides : {exc}")

    if preview:
        text = exported.content.decode("utf-8")
        longest = ""
        if options.format == "srt":
            longest = max((c.text for c in build_cues(job.transcript, options)), key=len, default="")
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
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Lexique invalide : {exc}")
    except OSError as exc:
        return _error(f"Le lexique n'a pas pu être enregistré : {exc}", 500)
    return JSONResponse({"words": words})


async def _doubts(job: Job) -> dict:
    words = list(job.transcript.words)  # copie : le calcul se fait à côté
    lexicon = review.load_lexicon()
    return {"doubts": await run_in_threadpool(review.describe, words, lexicon), "lexicon": lexicon}


async def job_doubts(request: Request) -> Response:
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    return JSONResponse(await _doubts(job))


async def review_doubt(request: Request) -> Response:
    """Un mot à vérifier est juste (« check ») ou corrigé (« fix ») ; un
    sous-titre a été corrigé à la main (« edit », reporté dans le texte) ; une
    correction est annulée ou rétablie (« restore »)."""
    job = _job_or_404(request)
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
    except (ValueError, TypeError, AttributeError) as exc:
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
        "constants": {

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


def _video_job(request: Request) -> Job | None:
    job = _job_or_404(request)
    if job is None or job.transcript is None or job.video is None or not job.input_path.exists():
        return None
    return job


NO_VIDEO = "La vidéo n'est plus disponible : relancez la transcription du fichier."


async def make_cues(request: Request) -> Response:
    """Découpe la transcription en sous-titres, selon les réglages et le style."""
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        options = _export_options({**body, "uppercase": False, "max_chars": 0})
        style = SubtitleStyle.from_dict(body.get("style"))
    except (ValueError, TypeError, AttributeError) as exc:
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


async def video_file(request: Request) -> Response:
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    return FileResponse(job.input_path, media_type=_video_type(job.input_path))


async def media_file(request: Request) -> Response:
    """Le fichier audio ou vidéo d'origine, pour le lecteur de la page."""
    job = _job_or_404(request)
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
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        cues, style = _edited(body, job)
        time_s = subtitles.clamp(float(body.get("time", 0)), 0.0,
                                 max(job.video.duration, job.transcript.duration, 0.0))
        image = await run_in_threadpool(
            video.render_frame, job.input_path, job.work_dir, cues, style, job.video, time_s
        )
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Réglages invalides : {exc}")
    except video.VideoError as exc:
        return _error(str(exc), 500)
    except (OSError, subprocess.SubprocessError) as exc:  # disque plein, FFmpeg trop lent…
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
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        cues, style = _edited(body, job)
        hardware = bool(body.get("hardware", False))
        intro = None
        if body.get("intro") is not None:
            if isinstance(body["intro"], bool) or not isinstance(body["intro"], (int, float)):
                raise TypeError("durée de la miniature invalide")
            if not job.intro_file or not (job.work_dir / job.intro_file).exists():
                return _error("La miniature du début de la vidéo n'a pas été préparée.")
            seconds = subtitles.clamp(float(body["intro"]), 0.0, 5.0)
            intro = video.Intro(job.intro_file, video.intro_frame_count(job.video, seconds))
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Réglages invalides : {exc}")
    if not cues and intro is None:
        return _error("Il n'y a aucun sous-titre à incruster.")
    profile = await run_in_threadpool(video.hardware_encoder) if hardware else None
    if job.render is not None:
        job.render.cancel_event.set()
        job.render.output_path.unlink(missing_ok=True)
    job.render = video.Render(job.work_dir / video.output_name(job.source_name, job.video, _lang(request),
                                                              subtitles=bool(cues)))
    job.render.start(job.input_path, job.work_dir, cues, style, job.video, profile, intro)
    return JSONResponse(job.render.to_dict())


async def render_status(request: Request) -> Response:
    job = _job_or_404(request)
    if job is None or job.render is None:
        return _error("Aucun export en cours.", 404)
    return JSONResponse(job.render.to_dict())


async def cancel_render(request: Request) -> Response:
    job = _job_or_404(request)
    if job is not None and job.render is not None:
        job.render.cancel_event.set()
    return JSONResponse({"ok": True})


async def render_file(request: Request) -> Response:
    job = _job_or_404(request)
    render = job.render if job is not None else None
    if render is None or render.status != "termine" or not render.output_path.exists():
        return _error("La vidéo n'est pas disponible.", 404)
    return FileResponse(render.output_path, filename=render.output_path.name,
                        media_type=_video_type(render.output_path))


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
    except (ValueError, TypeError, AttributeError) as exc:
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
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise TypeError("corps invalide")
        job.thumbnail = thumbnail.clean_design(body.get("design"))
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Réglages de la miniature invalides : {exc}")
    await run_in_threadpool(_remember, job)
    return JSONResponse({"ok": True})


def _frame_time(job: Job, value) -> float:
    return subtitles.clamp(float(value), 0.0, max(job.video.duration, job.transcript.duration, 0.0))


async def thumbnail_frame(request: Request) -> Response:
    """L'image de la vidéo choisie pour la miniature, en pleine taille (PNG),
    avec les sous-titres si « subtitles » (et « cues », « style »)."""
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    try:
        body = await request.json()
        time_s = _frame_time(job, body.get("time", 0))
        cues, style = _edited(body, job) if body.get("subtitles") else (None, None)
        image = await run_in_threadpool(
            video.capture_frame, job.input_path, job.work_dir, job.video, time_s, cues, style
        )
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Réglages invalides : {exc}")
    except video.VideoError as exc:
        return _error(str(exc), 500)
    except (OSError, subprocess.SubprocessError) as exc:
        return _error(f"L'image de la vidéo n'a pas pu être lue : {exc}", 500)
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})


async def thumbnail_small_frame(request: Request) -> Response:
    """Petite image de la vidéo (images proposées), en JPEG."""
    job = _video_job(request)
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
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    if job.proposals is None:
        duration = max(job.video.duration, job.transcript.duration)
        try:
            job.proposals = await run_in_threadpool(thumbnail.propose_frames, job.input_path, duration)
        except Exception:  # vidéo illisible par PyAV : pas de proposition, le reste fonctionne
            traceback.print_exc()
            job.proposals = []
    return JSONResponse({"frames": job.proposals})


async def job_waveform(request: Request) -> Response:
    """Forme d'onde de la frise ; « pending » : encore en calcul (vidéo ouverte sans transcription)."""
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    pending = jobs.waveform(job)
    return JSONResponse({"peaks": job.transcript.peaks, "pending": pending})


async def thumbnail_titles(request: Request) -> Response:
    """Titres proposés : des phrases courtes de la transcription (« time » : moment de l'image)."""
    job = _job_or_404(request)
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
    job = _video_job(request)
    if job is None:
        return _error(NO_VIDEO, 404)
    params = request.query_params
    kind = params.get("kind", "")
    image_format = params.get("format", "")
    if kind not in ("export", "intro") or image_format not in IMAGE_TYPES or (kind == "intro" and image_format != "png"):
        return _error("Demande invalide.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_IMAGE_BYTES:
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
    job = _job_or_404(request)
    if job is None or job.transcript is None or job.video is None:
        return _error("Transcription introuvable.", 404)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_IMAGE_BYTES:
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
    job = _job_or_404(request)
    path = history.image_path(job.id) if job is not None else None
    if path is None:
        return _error("Aucune miniature importée.", 404)
    return FileResponse(path, media_type=OWN_IMAGE_TYPES[path.suffix[1:]], headers={"Cache-Control": "no-store"})


async def thumbnail_image(request: Request) -> Response:
    """La dernière miniature préparée (« kind=export »), à enregistrer sur l'ordinateur."""
    job = _job_or_404(request)
    saved = job.thumbnail_file if job is not None else None
    if saved is None or not saved[0].exists():
        return _error("La miniature n'est pas disponible.", 404)
    media_type = IMAGE_TYPES["png" if saved[0].suffix == ".png" else "jpg"][0]
    return FileResponse(saved[0], filename=saved[1], media_type=media_type)


# --------------------------------------------------------------------------
# Musique : versions du modèle, création des morceaux, bibliothèque
# --------------------------------------------------------------------------


def _music_state() -> dict:
    task = music_maker.task
    return {
        **music_downloads.describe(),
        "styles": music_library.styles(),
        "plans": music_library.plans(),
        "reference": music_library.reference_info(),
        "cover": music_library.reference_info("cover"),
        "composers": music_generation.known_composers(),
        "tracks": music_library.list_tracks(),
        "folder": str(music_library.library_dir()),
        "task": task.to_dict() if task is not None else None,
        "limits": {"duration": [music_generation.MIN_DURATION, music_generation.MAX_DURATION],
                   "count": music_generation.MAX_COUNT, "prompt": music_generation.MAX_PROMPT,
                   "structure": music_generation.MAX_STRUCTURE},
    }


async def music_state(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(_music_state))


def _version_id(request: Request) -> str:
    version_id = request.path_params["version_id"]
    music.get_version(version_id)  # KeyError si inconnue
    return version_id


async def download_music_version(request: Request) -> Response:
    if music_maker.busy():
        return _error("Une création de musique est en cours : attendez la fin ou annulez-la.", 409)
    music_maker.stop_worker()  # le moteur peut être mis à jour : il ne doit plus servir
    try:
        music_downloads.start(_version_id(request))
    except KeyError:
        return _error("Version inconnue.", 404)
    except music.MusicBusy as exc:
        return _error(str(exc), 409)
    except music.MusicError as exc:
        return _error(str(exc))
    return JSONResponse({"ok": True})


async def cancel_music_download(request: Request) -> Response:
    try:
        music_downloads.cancel(_version_id(request))
    except KeyError:
        return _error("Version inconnue.", 404)
    return JSONResponse({"ok": True})


async def delete_music_version(request: Request) -> Response:
    try:
        version_id = _version_id(request)
    except KeyError:
        return _error("Version inconnue.", 404)
    if music_maker.busy():
        return _error("Une création de musique est en cours : attendez la fin ou annulez-la.", 409)
    music_maker.stop_worker()  # les fichiers du modèle ne doivent plus être ouverts
    await run_in_threadpool(music_downloads.delete, version_id)
    return JSONResponse({"ok": True})


async def start_music(request: Request) -> Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Demande invalide.")
        task = music_maker.start(body, _lang(request))
    except music.MusicBusy as exc:
        return _error(str(exc), 409)
    except (music.MusicError, ValueError) as exc:
        return _error(str(exc))
    return JSONResponse(task.to_dict())


MAX_REFERENCE_BYTES = 2_000_000_000
# Morceau de référence, ou morceau à reprendre : pendant une création, il ne
# change pas ; s'il ne peut pas être préparé, pourquoi.
CHOSEN_MESSAGES = {
    "reference": ("Attendez la fin de la création pour changer de morceau de référence.",
                  "Le morceau de référence n'a pas pu être préparé : {}"),
    "cover": ("Attendez la fin de la création pour changer de morceau à reprendre.",
              "Le morceau à reprendre n'a pas pu être préparé : {}"),
}


async def set_music_reference(request: Request) -> Response:
    return await _set_chosen_track(request, "reference")


async def set_music_cover(request: Request) -> Response:
    return await _set_chosen_track(request, "cover")


async def _set_chosen_track(request: Request, kind: str) -> Response:
    """Morceau de référence, ou morceau à reprendre : un fichier de l'ordinateur
    (« path », fenêtre de l'application) ou envoyé par la page (« name », le
    fichier dans la demande)."""
    busy, failed = CHOSEN_MESSAGES[kind]
    if music_maker.busy():
        return _error(busy, 409)
    params = request.query_params
    source = _source_path(params.get("path", ""))
    if params.get("path") and source is None:
        return _error("Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?", 404)
    received = None
    if source is None:
        name = Path(params.get("name", "")).name or kind
        received = music_library.reference_upload_path(Path(name).suffix, kind)
        try:
            size = 0
            with open(received, "wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_REFERENCE_BYTES:
                        raise ValueError("Ce fichier est trop volumineux.")
                    out.write(chunk)
            if size == 0:
                raise ValueError("Le fichier envoyé est vide.")
        except (OSError, ValueError) as exc:
            received.unlink(missing_ok=True)
            return _error(str(exc) or "La réception du fichier a échoué.")
        source = received
    else:
        name = source.name
    try:
        info = await run_in_threadpool(music_library.set_reference, source, name, kind)
    except AudioError as exc:
        return _error(str(exc))
    except OSError as exc:
        return _error(failed.format(exc), 500)
    finally:
        if received is not None:
            received.unlink(missing_ok=True)
    return JSONResponse(info)


async def clear_music_reference(request: Request) -> Response:
    return await _clear_chosen_track("reference")


async def clear_music_cover(request: Request) -> Response:
    return await _clear_chosen_track("cover")


async def _clear_chosen_track(kind: str) -> Response:
    if music_maker.busy():
        return _error(CHOSEN_MESSAGES[kind][0], 409)
    await run_in_threadpool(music_library.clear_reference, kind)
    return JSONResponse({"ok": True})


async def music_task(request: Request) -> Response:
    task = music_maker.task
    return JSONResponse(task.to_dict() if task is not None else None)


async def cancel_music(request: Request) -> Response:
    music_maker.cancel()
    return JSONResponse({"ok": True})


async def list_music_tracks(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(music_library.list_tracks))


async def update_music_track(request: Request) -> Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("demande invalide")
        title = body.get("title")
        favorite = body.get("favorite")
        if title is not None and not isinstance(title, str):
            raise ValueError("titre invalide")
        if favorite is not None and not isinstance(favorite, bool):
            raise ValueError("favori invalide")
        track = await run_in_threadpool(music_library.update_track, request.path_params["track_id"], title, favorite)
    except KeyError:
        return _error("Ce morceau n'existe plus.", 404)
    except ValueError as exc:
        return _error(f"Modification impossible : {exc}")
    return JSONResponse(track)


async def delete_music_track(request: Request) -> Response:
    try:
        await run_in_threadpool(music_library.delete_track, request.path_params["track_id"])
    except KeyError:
        return _error("Ce morceau n'existe plus.", 404)
    except OSError:
        return _error("Le fichier est utilisé par un autre logiciel : fermez-le, puis réessayez.", 409)
    return JSONResponse({"ok": True})


async def music_track_audio(request: Request) -> Response:
    track = await run_in_threadpool(music_library.get_track, request.path_params["track_id"])
    if track is None:
        return _error("Ce morceau n'existe plus.", 404)
    return FileResponse(track["path"], media_type="audio/wav", filename=Path(track["path"]).name)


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


class RequireAppHeader:
    """Refuse les actions (POST, DELETE…) qui ne viennent pas de notre page.

    Un autre site ouvert dans le navigateur ne peut pas ajouter cet en-tête.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
            headers = dict(scope["headers"])
            if headers.get(API_HEADER.encode()) != b"1":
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
    Route("/api/music", music_state),
    Route("/api/music/versions/{version_id}/download", download_music_version, methods=["POST"]),
    Route("/api/music/versions/{version_id}/cancel", cancel_music_download, methods=["POST"]),
    Route("/api/music/versions/{version_id}", delete_music_version, methods=["DELETE"]),
    Route("/api/music/generate", start_music, methods=["POST"]),
    Route("/api/music/task", music_task),
    Route("/api/music/reference", set_music_reference, methods=["POST"]),
    Route("/api/music/reference", clear_music_reference, methods=["DELETE"]),
    Route("/api/music/cover", set_music_cover, methods=["POST"]),
    Route("/api/music/cover", clear_music_cover, methods=["DELETE"]),
    Route("/api/music/cancel", cancel_music, methods=["POST"]),
    Route("/api/music/tracks", list_music_tracks),
    Route("/api/music/tracks/{track_id}", update_music_track, methods=["PUT"]),
    Route("/api/music/tracks/{track_id}", delete_music_track, methods=["DELETE"]),
    Route("/api/music/tracks/{track_id}/audio", music_track_audio),
    Mount("/static", InterfaceFiles(directory=STATIC_DIR), name="static"),
]


@contextlib.asynccontextmanager
async def lifespan(app):
    video.cleanup_old_work_dirs()
    models.remove_flagged()  # suppressions remises au démarrage (bibliothèques NVIDIA en cours d'utilisation)
    acceleration.prepare_nvidia_libraries(models.nvidia_libraries_dir())
    # La carte NVIDIA est cherchée dès le démarrage, en arrière-plan : la liste
    # des modèles, demandée par la page juste après, n'a souvent plus à l'attendre.
    threading.Thread(target=acceleration.nvidia_cards, name="carte-nvidia", daemon=True).start()
    yield
    jobs.cleanup()  # vidéos et fichiers de travail supprimés à la fermeture
    music_maker.stop_worker()  # mémoire de la carte graphique rendue


app = Starlette(
    routes=routes,
    lifespan=lifespan,
    middleware=[
        Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),
        Middleware(RequireAppHeader),
    ],
)
