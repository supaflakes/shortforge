"""Vidéo : analyse du fichier, aperçu exact d'une image, et export de la vidéo
avec les sous-titres incrustés.

Le dessin des sous-titres et l'encodage sont faits par FFmpeg (programme
fourni par le paquet imageio-ffmpeg, avec libass pour les sous-titres).
La vidéo est réencodée en très haute qualité et le son est copié tel quel :
la différence avec l'original ne se voit pas.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import av

from .awake import keep_awake
from .exporters import Cue
from .fonts import FONTS_DIR, all_fonts
from .subtitles import SubtitleStyle, build_ass

# Qualité de l'encodage H.264 / H.265 : plus le nombre est bas, meilleure est
# la qualité. 16 est visuellement identique à l'original.
QUALITY_CRF = 16
ENCODER_PRESET = "medium"
ASS_FILE = "sous-titres.ass"
PREVIEW_ASS_FILE = "apercu.ass"  # fichier à part : un aperçu ne gêne pas un export en cours
FONTS_SUBDIR = "polices"
# Codecs vidéo que les navigateurs savent lire (pour l'aperçu dans la page).
BROWSER_CODECS = {"h264", "vp8", "vp9", "av1", "hevc"}
# Sons que la page sait lire (lecteur des fichiers audio).
BROWSER_AUDIO_CODECS = {"mp3", "aac", "flac", "vorbis", "opus", "pcm_s16le", "pcm_s24le", "pcm_s32le",
                        "pcm_f32le", "pcm_u8"}

# Sons que l'on peut copier sans les réencoder, selon le format du fichier
# (ceux que tous les lecteurs savent lire dans ce format). Les autres sont
# convertis en AAC de très haute qualité.
COPYABLE_AUDIO = {
    ".mp4": {"aac", "mp3", "alac", "ac3", "eac3"},
    ".mov": {"aac", "mp3", "alac", "ac3", "eac3"},
}


class VideoError(Exception):
    """Erreur lisible par l'utilisateur."""


class RenderCancelled(Exception):
    pass


@dataclass
class VideoInfo:
    width: int  # dimensions affichées (après rotation éventuelle)
    height: int
    duration: float
    fps: float
    codec: str
    pix_fmt: str
    audio_codecs: list[str]
    extension: str  # extension du fichier d'origine (« .mp4 »…)

    @property
    def bit_depth(self) -> int:
        match = re.search(r"p(\d+)", self.pix_fmt)
        return int(match.group(1)) if match else 8

    @property
    def browser_playable(self) -> bool:
        return self.codec in BROWSER_CODECS

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "duration": self.duration,
            "fps": self.fps,
            "codec": self.codec,
            "playable": self.browser_playable,
        }


@dataclass
class AudioInfo:
    """Un fichier audio (sans image), gardé pour le lecteur de la page."""

    duration: float
    codec: str
    extension: str  # extension du fichier d'origine (« .mp3 »…)

    @property
    def browser_playable(self) -> bool:
        return self.codec in BROWSER_AUDIO_CODECS

    def to_dict(self) -> dict:
        return {"duration": self.duration, "codec": self.codec, "playable": self.browser_playable}


def probe_audio(path: Path) -> Optional[AudioInfo]:
    """Caractéristiques de la piste audio d'un fichier, ou None s'il n'en a pas."""
    try:
        container = av.open(str(path))
    except Exception:
        return None
    with container:
        if not container.streams.audio:
            return None
        stream = container.streams.audio[0]
        duration = 0.0
        if stream.duration and stream.time_base:
            duration = float(stream.duration * stream.time_base)
        elif container.duration:
            duration = container.duration / av.time_base
        return AudioInfo(duration=duration, codec=stream.codec_context.name, extension=path.suffix.lower())


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()



def probe(path: Path) -> Optional[VideoInfo]:
    """Caractéristiques de la vidéo, ou None si le fichier n'a pas d'image
    (fichier audio, ou simple pochette d'album)."""
    try:
        container = av.open(str(path))
    except Exception:
        return None
    with container:
        streams = [
            s for s in container.streams.video
            if not (s.disposition & av.stream.Disposition.attached_pic)
        ]
        if not streams:
            return None
        stream = streams[0]
        rotation = 0
        try:
            frame = next(container.decode(stream))
            rotation = int(getattr(frame, "rotation", 0) or 0)
        except Exception:
            pass
        width, height = stream.codec_context.width, stream.codec_context.height
        if not width or not height:
            return None
        if rotation % 180:
            width, height = height, width
        duration = 0.0
        if stream.duration and stream.time_base:
            duration = float(stream.duration * stream.time_base)
        elif container.duration:
            duration = container.duration / av.time_base
        rate = stream.average_rate or stream.guessed_rate
        return VideoInfo(
            width=width,
            height=height,
            duration=duration,
            fps=float(rate) if rate else 0.0,
            codec=stream.codec_context.name,
            pix_fmt=stream.codec_context.pix_fmt or "yuv420p",
            audio_codecs=[a.codec_context.name for a in container.streams.audio],
            extension=path.suffix.lower(),
        )


# --------------------------------------------------------------------------
# Réglages de l'export
# --------------------------------------------------------------------------


def output_extension(info: VideoInfo) -> str:
    if info.codec == "prores" or info.extension == ".mov":
        return ".mov"
    return ".mp4"


def video_args(info: VideoInfo, hardware: Optional[str] = None) -> list[str]:
    """Encodage vidéo : même famille de format que l'original, très haute qualité.

    `hardware` : encodeur de la carte graphique à utiliser (clé de
    HARDWARE_ENCODERS), pour une vidéo H.264 8 bits seulement ; les vidéos
    ProRes et 10 bits restent encodées par le processeur.
    """
    if info.codec == "prores":  # format de montage : on reste en ProRes 422 HQ
        pix = "yuv444p10le" if "444" in info.pix_fmt else "yuv422p10le"
        profile = "4" if "444" in info.pix_fmt else "3"
        return ["-c:v", "prores_ks", "-profile:v", profile, "-vendor", "apl0", "-pix_fmt", pix]
    if info.bit_depth > 8:  # vidéo 10 bits (HDR…) : H.265 10 bits
        return ["-c:v", "libx265", "-crf", str(QUALITY_CRF), "-preset", ENCODER_PRESET,
                "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params", "log-level=error"]
    if hardware in HARDWARE_ENCODERS:
        return HARDWARE_ENCODERS[hardware].args(info)
    return ["-c:v", "libx264", "-crf", str(QUALITY_CRF), "-preset", ENCODER_PRESET,
            "-pix_fmt", "yuv420p", "-profile:v", "high"]


# --------------------------------------------------------------------------
# Encodage par la carte graphique
# --------------------------------------------------------------------------


def _generous_bitrate(info: VideoInfo) -> int:
    """Débit en kbit/s pour un encodage par la carte graphique réglé en débit
    (VideoToolbox sur les Mac Intel) : large, la différence ne se voit pas."""
    fps = info.fps if info.fps > 0 else 30.0
    return max(8000, int(info.width * info.height * fps * 0.2 / 1000))


@dataclass(frozen=True)
class HardwareEncoder:
    codec: str  # nom de l'encodeur FFmpeg
    name: str  # nom affiché dans l'application
    args: Callable[[VideoInfo], list[str]]


HARDWARE_ENCODERS: dict[str, HardwareEncoder] = {
    "nvenc": HardwareEncoder("h264_nvenc", "NVIDIA (NVENC)", lambda info: [
        "-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", str(QUALITY_CRF),
        "-b:v", "0", "-spatial-aq", "1", "-temporal-aq", "1", "-profile:v", "high", "-pix_fmt", "yuv420p",
    ]),
    "amf": HardwareEncoder("h264_amf", "AMD (AMF)", lambda info: [
        "-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", str(QUALITY_CRF),
        "-qp_p", str(QUALITY_CRF + 2), "-profile:v", "high", "-pix_fmt", "yuv420p",
    ]),
    "qsv": HardwareEncoder("h264_qsv", "Intel (Quick Sync)", lambda info: [
        "-c:v", "h264_qsv", "-preset", "slower", "-global_quality", str(QUALITY_CRF + 2),
        "-profile:v", "high", "-pix_fmt", "nv12",
    ]),
    # Mac : qualité constante (puces Apple), sinon un débit large (Mac Intel).
    "videotoolbox": HardwareEncoder("h264_videotoolbox", "Apple (VideoToolbox)", lambda info: [
        "-c:v", "h264_videotoolbox", "-q:v", "65", "-profile:v", "high", "-pix_fmt", "yuv420p",
    ]),
    "videotoolbox_bitrate": HardwareEncoder("h264_videotoolbox", "Apple (VideoToolbox)", lambda info: [
        "-c:v", "h264_videotoolbox", "-b:v", f"{_generous_bitrate(info)}k",
        "-maxrate", f"{_generous_bitrate(info) * 3 // 2}k", "-bufsize", f"{_generous_bitrate(info) * 3}k",
        "-profile:v", "high", "-pix_fmt", "yuv420p",
    ]),
}

# Encodeurs à essayer, dans l'ordre, selon le système.
HARDWARE_CANDIDATES = {
    "win32": ("nvenc", "amf", "qsv"),
    "darwin": ("videotoolbox", "videotoolbox_bitrate"),
    "linux": ("nvenc",),
}

_hardware_lock = threading.Lock()
_hardware_result: dict = {}  # {"profile": clé ou None}, une fois la détection faite


def _available_encoders() -> set[str]:
    """Encodeurs présents dans le FFmpeg fourni."""
    try:
        result = subprocess.run([ffmpeg_exe(), "-hide_banner", "-encoders"], capture_output=True, text=True,
                                timeout=30, creationflags=_creation_flags())
    except (OSError, subprocess.SubprocessError):
        return set()
    found = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            found.add(parts[1])
    return found


def _encoder_works(profile: str) -> bool:
    """Essai réel : un encodeur peut être présent dans FFmpeg sans carte
    graphique compatible (ou sans pilote) sur cet ordinateur."""
    encoder = HARDWARE_ENCODERS[profile]
    info = VideoInfo(256, 256, 0.2, 30.0, "rawvideo", "yuv420p", [], ".mp4")
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=black:size=256x256:rate=30:duration=0.2",
        "-frames:v", "3", *encoder.args(info), "-f", "null", "-",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, creationflags=_creation_flags())
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def hardware_encoder(platform: Optional[str] = None) -> Optional[str]:
    """Encodeur de la carte graphique utilisable sur cet ordinateur (clé de
    HARDWARE_ENCODERS), ou None. La détection (un ou deux essais d'encodage,
    environ une seconde) n'est faite qu'une fois."""
    with _hardware_lock:
        if "profile" in _hardware_result:
            return _hardware_result["profile"]
        system = platform or ("linux" if sys.platform.startswith("linux") else sys.platform)
        available = _available_encoders()
        found = None
        for profile in HARDWARE_CANDIDATES.get(system, ()):
            if HARDWARE_ENCODERS[profile].codec in available and _encoder_works(profile):
                found = profile
                break
        _hardware_result["profile"] = found
        return found


def hardware_name(profile: Optional[str]) -> str:
    return HARDWARE_ENCODERS[profile].name if profile in HARDWARE_ENCODERS else ""


def audio_args(info: VideoInfo, extension: str) -> list[str]:
    copyable = COPYABLE_AUDIO.get(extension, set())
    if extension == ".mov":
        copyable = copyable | {c for c in info.audio_codecs if c.startswith("pcm_")}
    if all(codec in copyable for codec in info.audio_codecs):
        return ["-c:a", "copy"]  # son d'origine, sans aucune perte
    return ["-c:a", "aac", "-b:a", "320k"]


def prepare(work_dir: Path, cues: list[Cue], style: SubtitleStyle, info: VideoInfo,
            ass_file: str = ASS_FILE) -> None:
    """Écrit le fichier de sous-titres et les polices dans le dossier de travail."""
    # Le dossier d'une transcription plus ancienne a pu être vidé pour faire de
    # la place (jobs.py) : il est recréé, le fichier d'origine étant toujours là.
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / ass_file).write_text(build_ass(cues, style, info.width, info.height), encoding="utf-8")
    fonts = work_dir / FONTS_SUBDIR
    fonts.mkdir(exist_ok=True)
    for font in all_fonts().values():
        target = fonts / font.file
        if not target.exists():
            shutil.copy(FONTS_DIR / font.file, target)


def _subtitles_filter(ass_file: str = ASS_FILE) -> str:
    # Chemins relatifs (FFmpeg est lancé dans le dossier de travail) : évite
    # les problèmes de caractères spéciaux dans les chemins Windows.
    return f"ass={ass_file}:fontsdir={FONTS_SUBDIR}"


def _creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)  # pas de fenêtre noire en plus sous Windows


# --------------------------------------------------------------------------
# Aperçu exact d'une image
# --------------------------------------------------------------------------


def render_frame(input_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
                 info: VideoInfo, time_s: float, max_height: int = 1280) -> bytes:
    """Image JPEG de la vidéo au temps `time_s`, avec les sous-titres dessinés par FFmpeg."""
    prepare(work_dir, cues, style, info, PREVIEW_ASS_FILE)
    return _grab_frame(input_path, work_dir, info, time_s, PREVIEW_ASS_FILE, max_height,
                       ["-c:v", "mjpeg", "-q:v", "3"], "L'aperçu n'a pas pu être créé : ")


def capture_frame(input_path: Path, work_dir: Path, info: VideoInfo, time_s: float,
                  cues: Optional[list[Cue]] = None, style: Optional[SubtitleStyle] = None,
                  max_height: Optional[int] = None) -> bytes:
    """Image de la vidéo au temps `time_s`, pour la miniature : en PNG et en
    pleine taille (sans perte), ou en petit JPEG si `max_height` est donné
    (images proposées). Avec les sous-titres si `cues` et `style` sont donnés."""
    codec = ["-c:v", "mjpeg", "-q:v", "4"] if max_height else ["-c:v", "png", "-pix_fmt", "rgb24"]
    failure = "L'image de la vidéo n'a pas pu être lue : "
    if cues is None or style is None:
        work_dir.mkdir(parents=True, exist_ok=True)
        return _grab_frame(input_path, work_dir, info, time_s, None, max_height, codec, failure)
    # Un fichier de sous-titres par image : deux demandes en même temps ne se gênent pas.
    ass_file = f"miniature-{uuid.uuid4().hex[:8]}.ass"
    prepare(work_dir, cues, style, info, ass_file)
    try:
        return _grab_frame(input_path, work_dir, info, time_s, ass_file, max_height, codec, failure)
    finally:
        (work_dir / ass_file).unlink(missing_ok=True)


def _grab_frame(input_path: Path, work_dir: Path, info: VideoInfo, time_s: float, ass_file: Optional[str],
                max_height: Optional[int], codec: list[str], failure: str) -> bytes:
    time_s = max(0.0, time_s)
    if info.duration > 0:
        time_s = min(time_s, max(info.duration - 0.05, 0.0))
    # Après le saut au temps voulu, l'image a le temps 0 : on lui redonne
    # son vrai temps pour que les sous-titres correspondent.
    filters = [f"setpts=PTS+{time_s:.3f}/TB"]
    if ass_file:
        filters.append(_subtitles_filter(ass_file))
    if max_height:
        filters.append(f"scale=-2:'min(ih,{max_height})'")
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error",
        "-ss", f"{time_s:.3f}", "-i", str(input_path),
        "-frames:v", "1", "-vf", ",".join(filters),
        "-f", "image2pipe", *codec, "pipe:1",
    ]
    result = subprocess.run(command, cwd=work_dir, capture_output=True, timeout=60,
                            creationflags=_creation_flags())
    if result.returncode != 0 or not result.stdout:
        raise VideoError(failure + (result.stderr.decode("utf-8", "replace").strip()[-300:] or "erreur inconnue"))
    return result.stdout


# --------------------------------------------------------------------------
# Export de la vidéo avec les sous-titres
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Intro:
    """Miniature posée sur les premières images de la vidéo."""

    file: str  # image PNG, dans le dossier de travail
    frames: int  # nombre de premières images recouvertes


def intro_frame_count(info: VideoInfo, seconds: float) -> int:
    """Nombre d'images de la vidéo recouvertes par la miniature (au moins une)."""
    fps = info.fps if info.fps > 0 else 30.0
    return max(1, round(seconds * fps))


def _picture_args(work_dir: Path, info: VideoInfo, intro: Optional[Intro]) -> list[str]:
    """Image de la vidéo : les sous-titres, et la miniature posée sur les
    premières images (rien n'est décalé : le son, les sous-titres et le nombre
    d'images restent ceux de l'original)."""
    if intro is None or intro.frames <= 0 or not (work_dir / intro.file).exists():
        return ["-map", "0:v:0", "-map", "0:a?", "-vf", _subtitles_filter()]
    graph = (f"[0:v:0]{_subtitles_filter()}[sub];[1:v]scale={info.width}:{info.height},setsar=1[intro];"
             f"[sub][intro]overlay=0:0:format=auto:enable='lt(n,{intro.frames})'[video]")
    return ["-i", intro.file, "-filter_complex", graph, "-map", "[video]", "-map", "0:a?"]


def burn(input_path: Path, output_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
         info: VideoInfo, on_progress: Optional[Callable[[float], None]] = None,
         cancel_event: Optional[threading.Event] = None, hardware: Optional[str] = None,
         intro: Optional[Intro] = None) -> None:
    """Crée la vidéo finale avec les sous-titres incrustés.

    `hardware` : encodeur de la carte graphique (clé de HARDWARE_ENCODERS), ou
    None pour le processeur. `intro` : la miniature à poser sur les premières images."""
    prepare(work_dir, cues, style, info)
    extension = output_path.suffix.lower()
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-y",
        "-i", str(input_path),
        *_picture_args(work_dir, info, intro),
        *video_args(info, hardware),
        *audio_args(info, extension),
        "-fps_mode", "passthrough",  # garde exactement les mêmes images
        "-map_metadata", "0",
        "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats",
        str(output_path),
    ]
    log_path = work_dir / "ffmpeg.log"
    with open(log_path, "wb") as log:
        process = subprocess.Popen(command, cwd=work_dir, stdout=subprocess.PIPE, stderr=log,
                                   creationflags=_creation_flags())
        watcher = threading.Thread(target=_stop_when_cancelled, args=(process, cancel_event), daemon=True)
        watcher.start()
        assert process.stdout is not None
        for raw in process.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("out_time_us=") and on_progress and info.duration > 0:
                try:
                    done = int(line.split("=", 1)[1]) / 1e6 / info.duration
                except ValueError:
                    continue
                on_progress(max(0.0, min(done, 1.0)))
        code = process.wait()

    if cancel_event is not None and cancel_event.is_set():
        output_path.unlink(missing_ok=True)
        raise RenderCancelled()
    if code != 0 or not output_path.exists():
        output_path.unlink(missing_ok=True)
        details = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-6:]
        print("Erreur FFmpeg :\n" + "\n".join(details))
        raise VideoError("La vidéo n'a pas pu être créée. " + (details[-1] if details else ""))
    if on_progress:
        on_progress(1.0)


def _stop_when_cancelled(process: subprocess.Popen, cancel_event: Optional[threading.Event]) -> None:
    if cancel_event is None:
        return
    while process.poll() is None:
        if cancel_event.wait(0.3):
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            return


# --------------------------------------------------------------------------
# Suivi d'un export (dans un fil d'exécution séparé)
# --------------------------------------------------------------------------


class Render:
    """Un export en cours ou terminé, consulté par la page."""

    _lock = threading.Lock()  # un seul export à la fois : il occupe tout le processeur

    def __init__(self, output_path: Path) -> None:
        self.output_path = output_path
        self.status = "en_attente"  # en_attente, en_cours, termine, erreur, annule
        self.progress = 0.0
        self.eta_seconds: Optional[float] = None
        self.error = ""
        self.cancel_event = threading.Event()
        self.started_at = 0.0
        self.hardware: Optional[str] = None  # encodeur de la carte graphique demandé
        self.hardware_used = False  # la vidéo a bien été encodée par la carte graphique
        self.note = ""  # remarque pour l'utilisateur (carte graphique inutilisable…)
        self.intro: Optional[Intro] = None  # miniature posée sur les premières images

    def start(self, input_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
              info: VideoInfo, hardware: Optional[str] = None, intro: Optional[Intro] = None) -> None:
        self.hardware = hardware
        self.intro = intro
        args = (input_path, work_dir, cues, style, info)
        threading.Thread(target=self._run, args=args, daemon=True).start()

    def _update(self, fraction: float) -> None:
        self.progress = fraction
        elapsed = time.monotonic() - self.started_at
        if fraction > 0.02 and elapsed > 3:
            self.eta_seconds = elapsed * (1 - fraction) / fraction

    def _run(self, input_path, work_dir, cues, style, info) -> None:
        with self._lock, keep_awake("création de la vidéo"):  # pas de mise en veille pendant l'export
            if self.cancel_event.is_set():
                self.status = "annule"
                return
            self.status = "en_cours"
            self.started_at = time.monotonic()
            try:
                if self.hardware:
                    try:
                        burn(input_path, self.output_path, work_dir, cues, style, info,
                             self._update, self.cancel_event, self.hardware, self.intro)
                        self.hardware_used = True
                    except VideoError as exc:
                        # Carte graphique indisponible (pilote, autre programme…) :
                        # on recommence avec le processeur, l'utilisateur est prévenu.
                        print(f"Encodage par la carte graphique impossible ({exc}) : passage au processeur.")
                        self.note = ("La carte graphique n'a pas pu être utilisée : "
                                     "la vidéo a été créée par le processeur.")
                        self.progress, self.eta_seconds = 0.0, None
                        self.started_at = time.monotonic()
                        burn(input_path, self.output_path, work_dir, cues, style, info,
                             self._update, self.cancel_event, intro=self.intro)
                else:
                    burn(input_path, self.output_path, work_dir, cues, style, info,
                         self._update, self.cancel_event, intro=self.intro)
                self.status = "termine"
            except RenderCancelled:
                self.status = "annule"
            except VideoError as exc:
                self.status = "erreur"
                self.error = str(exc)
            except Exception as exc:  # FFmpeg introuvable, disque plein…
                self.status = "erreur"
                self.error = f"Une erreur inattendue s'est produite : {exc}"
            finally:
                self.eta_seconds = None

    def to_dict(self) -> dict:
        size = self.output_path.stat().st_size if self.status == "termine" and self.output_path.exists() else 0
        return {
            "status": self.status,
            "progress": self.progress,
            "eta_seconds": self.eta_seconds,
            "error": self.error,
            "filename": self.output_path.name,
            "size": size,
            "hardware_used": self.hardware_used,
            "note": self.note,
        }


def safe_stem(name: str) -> str:
    stem = Path(name).stem or "video"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return stem or "video"


def output_name(source_name: str, info: VideoInfo, lang: str = "fr", subtitles: bool = True) -> str:
    """Nom proposé pour la vidéo créée (dans la langue de l'interface) ; sans
    sous-titres, c'est la vidéo avec sa miniature au début."""
    if subtitles:
        suffix = "subtitles" if lang == "en" else "sous-titres"
    else:
        suffix = "with thumbnail" if lang == "en" else "avec miniature"
    return f"{safe_stem(source_name)} - {suffix}{output_extension(info)}"


def cleanup_old_work_dirs(max_age_hours: float = 12) -> None:
    """Supprime les dossiers de travail oubliés (application fermée brutalement)."""
    import tempfile

    limit = time.time() - max_age_hours * 3600
    for folder in Path(tempfile.gettempdir()).glob("autotranscript-*"):
        try:
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass

