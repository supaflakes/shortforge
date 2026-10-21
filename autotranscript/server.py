"""Serveur local : il fait le lien entre la page web et le moteur de transcription.

Il n'écoute que sur l'ordinateur lui-même (127.0.0.1) : rien n'est accessible
depuis Internet ou depuis le réseau local.
"""

from __future__ import annotations

import urllib.parse
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__, davinci, models
from .exporters import SUBTITLE_PAUSE, ExportOptions, build_cues, export, srt_text
from .jobs import Job, JobManager, JobOptions
from .fonts import text_width
from .languages import LANGUAGES, language_name
from .transcript import speaker_blocks

STATIC_DIR = Path(__file__).resolve().parent / "static"
API_HEADER = "x-auto-transcript"
PREVIEW_CHARS = 20000

downloads = models.DownloadManager()
jobs = JobManager(downloads)


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def index(request: Request) -> Response:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


async def info(request: Request) -> Response:
    return JSONResponse(
        {
            "version": __version__,
            "languages": [{"code": c, "name": n} for c, n in LANGUAGES],
            "models_dir": str(models.MODELS_DIR),
        }
    )


# --------------------------------------------------------------------------
# Modèles
# --------------------------------------------------------------------------


async def list_models(request: Request) -> Response:
    return JSONResponse(downloads.describe())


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
    downloads.cancel(model_id)
    jobs.whisper.unload(model_id)
    downloads.delete(model_id)
    return JSONResponse({"ok": True})


# --------------------------------------------------------------------------
# Transcriptions
# --------------------------------------------------------------------------


async def create_job(request: Request) -> Response:
    params = request.query_params
    name = Path(params.get("name", "fichier")).name or "fichier"
    model_id = params.get("model", "")
    if not models.is_installed(model_id):
        return _error("Choisissez un modèle de transcription déjà téléchargé.")
    try:
        num_speakers = max(0, min(int(params.get("speakers", "0")), 20))
    except ValueError:
        num_speakers = 0
    language = params.get("language", "")
    if language not in {code for code, _ in LANGUAGES}:
        language = ""  # détection automatique
    options = JobOptions(
        model_id=model_id,
        language=language,
        diarize=params.get("diarize") == "1",
        num_speakers=num_speakers,
    )

    job = jobs.create(name, options)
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

    jobs.start(job)
    return JSONResponse({"id": job.id})


def _job_or_404(request: Request) -> Job | None:
    return jobs.get(request.path_params["job_id"])


def _result(job: Job) -> dict:
    transcript = job.transcript
    blocks = speaker_blocks(transcript.words, lambda s: str(s))
    return {
        "language": transcript.language,
        "language_name": language_name(transcript.language),
        "duration": transcript.duration,
        "model_name": transcript.model_name,
        "has_speakers": transcript.has_speakers,
        "speakers": transcript.speakers,
        "word_count": len(transcript.words),
        "warnings": transcript.warnings,
        "blocks": [
            {"speaker": b.speaker, "start": b.start, "text": b.text} for b in blocks
        ],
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
        "progress": job.progress,
        "stage_progress": job.stage_progress,
        "eta_seconds": job.eta_seconds,
        "error": job.error,
        "device": jobs.whisper.device,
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
    job.cancel_event.set()
    return JSONResponse({"ok": True})


def _export_options(body: dict) -> ExportOptions:
    return ExportOptions(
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


def _davinci_mode(body: dict) -> str:
    """« subtitles » : vrais sous-titres ; « titles » : titres Text+ animés."""
    return "titles" if body.get("davinci_mode") == "titles" else "subtitles"


def _davinci_style(body: dict) -> davinci.DavinciStyle:
    style = body.get("style") or {}
    default = davinci.DavinciStyle()
    return davinci.DavinciStyle(
        font=str(style.get("font") or default.font)[:100],
        font_style=str(style.get("font_style") or default.font_style)[:100],
        size=max(0.02, min(float(style.get("size", default.size)), 0.3)),
        position=max(0.0, min(float(style.get("position", default.position)), 1.0)),
        color=str(style.get("color", default.color)),
        outline_color=str(style.get("outline_color", default.outline_color)),
        outline=max(0.0, min(float(style.get("outline", default.outline)), 1.0)),
        animation=bool(style.get("animation", default.animation)),
    )


async def export_job(request: Request) -> Response:
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        options = _export_options(body)
        preview = bool(body.get("preview", False))
        if options.format == "davinci" and _davinci_mode(body) == "subtitles":
            options.format = "srt"  # aperçu du fichier .srt envoyé à DaVinci Resolve
        if options.format == "davinci":  # aperçu seulement : l'envoi a sa propre adresse
            cues = davinci.davinci_cues(job.transcript, options, _davinci_style(body))
            text = srt_text(cues)
            return JSONResponse({
                "text": text[:PREVIEW_CHARS],
                "truncated": len(text) > PREVIEW_CHARS,
                "longest": max((c.text for c in cues), key=text_width, default=""),
            })
        if preview and options.format == "word":
            options.format = "texte"  # aperçu en texte du document Word
        exported = export(job.transcript, options)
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
            }
        )

    quoted = urllib.parse.quote(exported.filename)
    ascii_name = exported.filename.encode("ascii", "replace").decode().replace('"', "")
    return Response(
        exported.content,
        media_type=exported.media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}",
            "X-Filename": quoted,
        },
    )


async def send_to_davinci(request: Request) -> Response:
    job = _job_or_404(request)
    if job is None or job.transcript is None:
        return _error("Transcription introuvable.", 404)
    try:
        body = await request.json()
        options = _export_options(body)
        style = _davinci_style(body)
        summary = davinci.send(job.transcript, options, style, mode=_davinci_mode(body))
    except (ValueError, TypeError, AttributeError) as exc:
        return _error(f"Options invalides : {exc}")
    except OSError as exc:
        return _error(f"Impossible d'écrire les fichiers pour DaVinci Resolve : {exc}", 500)
    return JSONResponse(summary)


async def davinci_status(request: Request) -> Response:
    return JSONResponse(davinci.install_script())


# --------------------------------------------------------------------------
# Protection : seule la page de l'application peut déclencher des actions.
# --------------------------------------------------------------------------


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
    Route("/api/jobs/{job_id}", job_status),
    Route("/api/jobs/{job_id}/cancel", cancel_job, methods=["POST"]),
    Route("/api/jobs/{job_id}/export", export_job, methods=["POST"]),
    Route("/api/jobs/{job_id}/davinci", send_to_davinci, methods=["POST"]),
    Route("/api/davinci", davinci_status, methods=["POST"]),
    Mount("/static", StaticFiles(directory=STATIC_DIR), name="static"),
]

app = Starlette(
    routes=routes,
    middleware=[
        Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),
        Middleware(RequireAppHeader),
    ],
)
