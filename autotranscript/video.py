"""Vidéo : analyse du fichier, aperçu exact d'une image, et export de la vidéo
avec les sous-titres incrustés.

Le dessin des sous-titres et l'encodage sont faits par FFmpeg (programme
fourni par le paquet imageio-ffmpeg, avec libass pour les sous-titres).
La vidéo est réencodée en très haute qualité, dans le même format que
l'original (H.264, H.265 ou ProRes) et sans dépasser son débit ; le son est
copié tel quel : la différence avec l'original ne se voit pas.

Retouches possibles (Edit) : recadrage (une vidéo horizontale passée en
vertical), coupe des blancs et des hésitations (cuts.py, le son est alors
réencodé). Les emojis des sous-titres (emojis.py) sont des images posées
par-dessus la vidéo.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Optional

import av

from . import cuts, emojis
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
EMOJIS_SUBDIR = "emojis"
MAX_INLINE_GRAPH = 6000  # au-delà (caractères), le graphe est écrit dans un fichier
VERTICAL = (9, 16)  # format vertical (TikTok, Reels, Shorts) : largeur, hauteur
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


@dataclass(frozen=True)
class Edit:
    """Retouches de la vidéo créée : recadrage et passages retirés."""

    crop: Optional[tuple[int, int, int, int]] = None  # gauche, haut, largeur, hauteur (pixels de l'original)
    removed: tuple[tuple[float, float], ...] = ()  # passages retirés (secondes de l'original)

    def output(self, info: "VideoInfo") -> "VideoInfo":
        """Dimensions et durée de la vidéo créée."""
        result = replace(info)
        if self.crop:
            result.width, result.height = self.crop[2], self.crop[3]
        if self.removed:
            result.duration = max(0.0, info.duration - cuts.removed_total(list(self.removed)))
        return result

    def kept(self, info: "VideoInfo") -> list[tuple[float, float]]:
        return cuts.kept_spans(list(self.removed), info.duration)


def vertical_crop(info: "VideoInfo", position: float = 0.5) -> Optional[tuple[int, int, int, int]]:
    """Recadrage d'une vidéo plus large que le format vertical (9:16) : toute
    la hauteur, la largeur du format vertical. `position` : de 0 (bord
    gauche) à 1 (bord droit). None si la vidéo est déjà verticale (ou plus étroite)."""
    width = int(info.height * VERTICAL[0] / VERTICAL[1]) // 2 * 2  # nombre pair (encodeurs)
    height = info.height // 2 * 2
    if width < 2 or width >= info.width - 1:
        return None
    position = min(max(float(position), 0.0), 1.0)
    x = math.floor((info.width - width) * position + 0.5) // 2 * 2  # (arrondi comme la page)
    return min(x, info.width - width), 0, width, height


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


def output_codec(info: VideoInfo) -> str:
    """Format de la vidéo créée : « prores », « hevc » ou « h264 ». On garde la
    famille de l'original : une vidéo H.265 réencodée en H.264 pèserait
    environ deux fois plus lourd pour la même qualité."""
    if info.codec == "prores":
        return "prores"
    if info.codec == "hevc" or info.bit_depth > 8:
        return "hevc"
    return "h264"


# Formats bien plus compacts que le H.264 : réencodés en H.264, il leur faut
# environ deux fois plus de débit pour la même qualité.
EFFICIENT_CODECS = {"hevc", "av1", "vp9"}


def source_bitrate(path: Path, info: VideoInfo) -> int:
    """Débit de l'image de la vidéo d'origine, en kbit/s (0 s'il est inconnu)."""
    try:
        with av.open(str(path)) as container:
            stream = next(s for s in container.streams.video
                          if not (s.disposition & av.stream.Disposition.attached_pic))
            if stream.bit_rate:
                return int(stream.bit_rate // 1000)
            # Débit absent (MKV, WebM…) : celui du fichier, moins le son.
            sound = sum(a.bit_rate or 0 for a in container.streams.audio)
            duration = info.duration or (container.duration or 0) / av.time_base
            if duration <= 0:
                return 0
            total = path.stat().st_size * 8 / duration
            return max(0, int((total - sound) // 1000))
    except Exception:
        return 0


def bitrate_cap(info: VideoInfo, source_kbps: int) -> int:
    """Débit maximal de la vidéo créée, en kbit/s (0 : pas de plafond).

    La qualité visée (CRF 16) peut demander bien plus que l'original : la
    vidéo ne doit pas peser plus lourd que lui pour une différence invisible.
    Un plancher garde de quoi dessiner proprement les sous-titres sur une
    vidéo très compressée."""
    if source_kbps <= 0 or output_codec(info) == "prores":
        return 0
    cap = float(source_kbps)
    if output_codec(info) == "h264" and info.codec in EFFICIENT_CODECS:
        cap *= 2
    fps = info.fps if info.fps > 0 else 30.0
    floor = info.width * info.height * fps * 0.04 / 1000
    return int(max(cap, floor))


def _cap_args(cap: int) -> list[str]:
    return ["-maxrate", f"{cap}k", "-bufsize", f"{cap * 2}k"] if cap > 0 else []


def video_args(info: VideoInfo, hardware: Optional[str] = None, cap: int = 0) -> list[str]:
    """Encodage vidéo : même famille de format que l'original, très haute qualité.

    `hardware` : encodeur de la carte graphique à utiliser (clé de
    HARDWARE_ENCODERS), pour une vidéo 8 bits seulement ; les vidéos ProRes et
    10 bits restent encodées par le processeur. `cap` : débit maximal en
    kbit/s (voir bitrate_cap), 0 pour aucun.
    """
    codec = output_codec(info)
    if codec == "prores":  # format de montage : on reste en ProRes 422 HQ
        pix = "yuv444p10le" if "444" in info.pix_fmt else "yuv422p10le"
        profile = "4" if "444" in info.pix_fmt else "3"
        return ["-c:v", "prores_ks", "-profile:v", profile, "-vendor", "apl0", "-pix_fmt", pix]
    ten_bits = info.bit_depth > 8
    if hardware in HARDWARE_ENCODERS and not ten_bits:
        return HARDWARE_ENCODERS[hardware].args(info, codec == "hevc", cap)
    if codec == "hevc":  # H.265, en 10 bits si l'original l'est (HDR…)
        return ["-c:v", "libx265", "-crf", str(QUALITY_CRF), "-preset", ENCODER_PRESET, *_cap_args(cap),
                "-pix_fmt", "yuv420p10le" if ten_bits else "yuv420p", "-tag:v", "hvc1",
                "-x265-params", "log-level=error"]
    return ["-c:v", "libx264", "-crf", str(QUALITY_CRF), "-preset", ENCODER_PRESET, *_cap_args(cap),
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
    codec: str  # nom de l'encodeur FFmpeg (H.264)
    hevc_codec: str  # le même pour le H.265
    name: str  # nom affiché dans l'application
    # (vidéo, en H.265 ?, débit maximal en kbit/s ou 0) → réglages FFmpeg
    args: Callable[[VideoInfo, bool, int], list[str]]


def _hw_profile(hevc: bool) -> list[str]:
    return ["-profile:v", "main", "-tag:v", "hvc1"] if hevc else ["-profile:v", "high"]


def _hw_bitrate(info: VideoInfo, cap: int) -> list[str]:
    """Réglage en débit, pour les encodeurs qui ne savent pas plafonner une
    qualité constante : visé un peu sous le plafond, sans jamais le dépasser."""
    if cap <= 0:
        cap = _generous_bitrate(info) * 3 // 2
    return ["-b:v", f"{cap * 10 // 11}k", "-maxrate", f"{cap}k", "-bufsize", f"{cap * 2}k"]


def _nvenc(info: VideoInfo, hevc: bool, cap: int) -> list[str]:
    return ["-c:v", "hevc_nvenc" if hevc else "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr",
            "-cq", str(QUALITY_CRF), "-b:v", "0", *_cap_args(cap), "-spatial-aq", "1", "-temporal-aq", "1",
            *_hw_profile(hevc), "-pix_fmt", "yuv420p"]


def _amf(info: VideoInfo, hevc: bool, cap: int) -> list[str]:
    rate = (["-rc", "vbr_peak", *_hw_bitrate(info, cap)] if cap > 0 else
            ["-rc", "cqp", "-qp_i", str(QUALITY_CRF), "-qp_p", str(QUALITY_CRF + 2)])
    return ["-c:v", "hevc_amf" if hevc else "h264_amf", "-quality", "quality", *rate,
            *_hw_profile(hevc), "-pix_fmt", "yuv420p"]


def _qsv(info: VideoInfo, hevc: bool, cap: int) -> list[str]:
    rate = _hw_bitrate(info, cap) if cap > 0 else ["-global_quality", str(QUALITY_CRF + 2)]
    return ["-c:v", "hevc_qsv" if hevc else "h264_qsv", "-preset", "slower", *rate,
            *_hw_profile(hevc), "-pix_fmt", "nv12"]


def _videotoolbox(info: VideoInfo, hevc: bool, cap: int) -> list[str]:
    rate = _hw_bitrate(info, cap) if cap > 0 else ["-q:v", "65"]
    return ["-c:v", "hevc_videotoolbox" if hevc else "h264_videotoolbox", *rate,
            *_hw_profile(hevc), "-pix_fmt", "yuv420p"]


def _videotoolbox_bitrate(info: VideoInfo, hevc: bool, cap: int) -> list[str]:
    return ["-c:v", "hevc_videotoolbox" if hevc else "h264_videotoolbox", *_hw_bitrate(info, cap),
            *_hw_profile(hevc), "-pix_fmt", "yuv420p"]


HARDWARE_ENCODERS: dict[str, HardwareEncoder] = {
    "nvenc": HardwareEncoder("h264_nvenc", "hevc_nvenc", "NVIDIA (NVENC)", _nvenc),
    "amf": HardwareEncoder("h264_amf", "hevc_amf", "AMD (AMF)", _amf),
    "qsv": HardwareEncoder("h264_qsv", "hevc_qsv", "Intel (Quick Sync)", _qsv),
    # Mac : qualité constante (puces Apple), sinon un débit large (Mac Intel).
    "videotoolbox": HardwareEncoder("h264_videotoolbox", "hevc_videotoolbox", "Apple (VideoToolbox)",
                                    _videotoolbox),
    "videotoolbox_bitrate": HardwareEncoder("h264_videotoolbox", "hevc_videotoolbox", "Apple (VideoToolbox)",
                                            _videotoolbox_bitrate),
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


def _encoder_works(profile: str, hevc: bool = False) -> bool:
    """Essai réel : un encodeur peut être présent dans FFmpeg sans carte
    graphique compatible (ou sans pilote) sur cet ordinateur."""
    encoder = HARDWARE_ENCODERS[profile]
    info = VideoInfo(256, 256, 0.2, 30.0, "rawvideo", "yuv420p", [], ".mp4")
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=black:size=256x256:rate=30:duration=0.2",
        "-frames:v", "3", *encoder.args(info, hevc, 0), "-f", "null", "-",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, creationflags=_creation_flags())
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def hardware_encoder(platform: Optional[str] = None, hevc: bool = False) -> Optional[str]:
    """Encodeur de la carte graphique utilisable sur cet ordinateur (clé de
    HARDWARE_ENCODERS), ou None ; `hevc` : il doit aussi savoir créer du H.265.
    La détection (un ou deux essais d'encodage, environ une seconde) n'est
    faite qu'une fois pour chaque format."""
    key = "hevc" if hevc else "profile"
    with _hardware_lock:
        if key in _hardware_result:
            return _hardware_result[key]
        system = platform or ("linux" if sys.platform.startswith("linux") else sys.platform)
        available = _available_encoders()
        found = None
        for profile in HARDWARE_CANDIDATES.get(system, ()):
            encoder = HARDWARE_ENCODERS[profile]
            if (encoder.hevc_codec if hevc else encoder.codec) in available and _encoder_works(profile, hevc):
                found = profile
                break
        _hardware_result[key] = found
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
            ass_file: str = ASS_FILE) -> list[emojis.Placement]:
    """Écrit le fichier de sous-titres, les polices et les images des emojis
    dans le dossier de travail ; renvoie les emojis à poser sur la vidéo."""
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
    placed = emojis.placements(cues, style, info.width, info.height)
    if placed:
        folder = work_dir / EMOJIS_SUBDIR
        folder.mkdir(exist_ok=True)
        for code in {p.code for p in placed}:
            target = folder / f"{code}.png"
            if not target.exists():
                shutil.copy(emojis.image_path(code), target)
    return placed


def _subtitles_filter(ass_file: str = ASS_FILE) -> str:
    # Chemins relatifs (FFmpeg est lancé dans le dossier de travail) : évite
    # les problèmes de caractères spéciaux dans les chemins Windows.
    return f"ass={ass_file}:fontsdir={FONTS_SUBDIR}"


def _crop_filter(crop: Optional[tuple[int, int, int, int]]) -> list[str]:
    return [f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}"] if crop else []


def _picture_graph(first: list[str], ass_file: Optional[str], placed: list[emojis.Placement],
                   next_input: int = 1, intro: Optional["Intro"] = None,
                   size: Optional[tuple[int, int]] = None, last: list[str] = ()) -> tuple[list[str], list[str]]:
    """Graphe de filtres de l'image : `first` (filtres appliqués d'abord :
    coupe, recadrage…), les sous-titres, les emojis (une entrée par image
    d'emoji, à partir du numéro `next_input`), puis la miniature au début et
    `last`. Renvoie (entrées FFmpeg à ajouter, morceaux du graphe) ; l'image
    finale s'appelle [video]."""
    chain = [*first, *([_subtitles_filter(ass_file)] if ass_file else [])]
    graph = [f"[0:v:0]{','.join(chain) or 'null'}[v0]"]
    inputs: list[str] = []
    current = "v0"
    groups: dict[str, list[emojis.Placement]] = {}
    for placement in placed:
        groups.setdefault(placement.code, []).append(placement)
    for code, items in groups.items():
        index = next_input
        next_input += 1
        inputs += ["-i", f"{EMOJIS_SUBDIR}/{code}.png"]
        sources = [f"[{index}:v]"]
        if len(items) > 1:  # la même image, posée plusieurs fois
            sources = [f"[e{index}x{k}]" for k in range(len(items))]
            graph.append(f"[{index}:v]split={len(items)}" + "".join(sources))
        for k, (source, item) in enumerate(zip(sources, items)):
            image, output = f"i{index}x{k}", f"o{index}x{k}"
            graph.append(f"{source}scale={item.size}:{item.size}[{image}]")
            graph.append(f"[{current}][{image}]overlay={item.x}:{item.y}:format=auto:"
                         f"enable='between(t,{item.start:.3f},{item.end:.3f})'[{output}]")
            current = output
    if intro is not None:
        width, height = size or (0, 0)
        inputs += ["-i", intro.file]
        # Miniature de l'original recadré : elle remplit l'image, sans être déformée.
        graph.append(f"[{next_input}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                     f"crop={width}:{height},setsar=1[intro]")
        graph.append(f"[{current}][intro]overlay=0:0:format=auto:enable='lt(n,{intro.frames})'[vi]")
        current = "vi"
    graph.append(f"[{current}]{','.join(last) or 'null'}[video]")
    return inputs, graph


def _graph_args(work_dir: Path, graph: list[str]) -> list[str]:
    """Option FFmpeg du graphe de filtres : sur la ligne de commande, ou dans
    un fichier s'il est très long (beaucoup de coupes ou d'emojis)."""
    text = ";".join(graph)
    if len(text) <= MAX_INLINE_GRAPH:
        return ["-filter_complex", text]
    name = f"filtres-{uuid.uuid4().hex[:8]}.txt"
    (work_dir / name).write_text(text, encoding="utf-8")
    return ["-/filter_complex", name]


def _creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)  # pas de fenêtre noire en plus sous Windows


# --------------------------------------------------------------------------
# Aperçu exact d'une image
# --------------------------------------------------------------------------


def render_frame(input_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
                 info: VideoInfo, time_s: float, max_height: int = 1280,
                 crop: Optional[tuple[int, int, int, int]] = None) -> bytes:
    """Image JPEG de la vidéo au temps `time_s`, avec les sous-titres (et les
    emojis) dessinés par FFmpeg ; `crop` : le recadrage de la vidéo créée."""
    placed = prepare(work_dir, cues, style, Edit(crop).output(info), PREVIEW_ASS_FILE)
    return _grab_frame(input_path, work_dir, info, time_s, PREVIEW_ASS_FILE, max_height,
                       ["-c:v", "mjpeg", "-q:v", "3"], "L'aperçu n'a pas pu être créé : ", placed, crop)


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
    placed = prepare(work_dir, cues, style, info, ass_file)
    try:
        return _grab_frame(input_path, work_dir, info, time_s, ass_file, max_height, codec, failure, placed)
    finally:
        (work_dir / ass_file).unlink(missing_ok=True)


def _grab_frame(input_path: Path, work_dir: Path, info: VideoInfo, time_s: float, ass_file: Optional[str],
                max_height: Optional[int], codec: list[str], failure: str,
                placed: Optional[list[emojis.Placement]] = None,
                crop: Optional[tuple[int, int, int, int]] = None) -> bytes:
    time_s = max(0.0, time_s)
    if info.duration > 0:
        time_s = min(time_s, max(info.duration - 0.05, 0.0))
    # Après le saut au temps voulu, l'image a le temps 0 : on lui redonne
    # son vrai temps pour que les sous-titres correspondent.
    first = [f"setpts=PTS+{time_s:.3f}/TB", *_crop_filter(crop)]
    last = [f"scale=-2:'min(ih,{max_height})'"] if max_height else []
    if placed:  # emojis : des images en plus, posées par-dessus
        inputs, graph = _picture_graph(first, ass_file, placed, last=last)
        picture = [*inputs, *_graph_args(work_dir, graph), "-map", "[video]"]
    else:
        filters = [*first, *([_subtitles_filter(ass_file)] if ass_file else []), *last]
        picture = ["-vf", ",".join(filters)]
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "error",
        "-ss", f"{time_s:.3f}", "-i", str(input_path), *picture,
        "-frames:v", "1",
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


def _picture_args(work_dir: Path, info: VideoInfo, intro: Optional[Intro],
                  placed: Optional[list[emojis.Placement]] = None, edit: Optional[Edit] = None) -> list[str]:
    """Image et son de la vidéo : les sous-titres, les emojis, et la miniature
    posée sur les premières images (rien n'est décalé : sans coupe, le son,
    les sous-titres et le nombre d'images restent ceux de l'original).
    `edit` : recadrage et passages retirés (le son est alors coupé aussi)."""
    edit = edit or Edit()
    if intro is not None and (intro.frames <= 0 or not (work_dir / intro.file).exists()):
        intro = None
    if intro is None and not placed and not edit.crop and not edit.removed:
        return ["-map", "0:v:0", "-map", "0:a?", "-vf", _subtitles_filter()]
    first = _crop_filter(edit.crop)
    sound = ["-map", "0:a?"]
    graph_audio: list[str] = []
    if edit.removed:
        kept = edit.kept(info)
        select, shift = cuts.select_expression(kept), cuts.shift_expression(kept)
        first = [f"select='{select}'", f"setpts='{shift}'", *first]
        if info.audio_codecs:  # le son suit les mêmes coupes (premier son seulement)
            graph_audio = [f"[0:a:0]aselect='{select}',asetpts='{shift}',aresample=async=1:first_pts=0[audio]"]
            sound = ["-map", "[audio]"]
        else:
            sound = []
    out = edit.output(info)
    inputs, graph = _picture_graph(first, ASS_FILE, placed or [], intro=intro, size=(out.width, out.height))
    return [*inputs, *_graph_args(work_dir, graph + graph_audio), "-map", "[video]", *sound]


def burn(input_path: Path, output_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
         info: VideoInfo, on_progress: Optional[Callable[[float], None]] = None,
         cancel_event: Optional[threading.Event] = None, hardware: Optional[str] = None,
         intro: Optional[Intro] = None, edit: Optional[Edit] = None) -> None:
    """Crée la vidéo finale avec les sous-titres incrustés.

    `hardware` : encodeur de la carte graphique (clé de HARDWARE_ENCODERS), ou
    None pour le processeur. `intro` : la miniature à poser sur les premières
    images. `edit` : recadrage et passages retirés ; les sous-titres donnés
    sont ceux de l'original, ils sont recalés ici."""
    edit = edit or Edit()
    out = edit.output(info)
    cues = cuts.remap_cues(cues, list(edit.removed))
    placed = prepare(work_dir, cues, style, out)
    extension = output_path.suffix.lower()
    cap = bitrate_cap(out, source_bitrate(input_path, info))
    sound = audio_args(info, extension)
    if edit.removed and sound == ["-c:a", "copy"]:  # son coupé : il faut le réencoder
        sound = ["-c:a", "aac", "-b:a", "320k"]
    command = [
        ffmpeg_exe(), "-hide_banner", "-nostdin", "-y",
        "-i", str(input_path),
        *_picture_args(work_dir, info, intro, placed, edit),
        *video_args(out, hardware, cap),
        *sound,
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
            if line.startswith("out_time_us=") and on_progress and out.duration > 0:
                try:
                    done = int(line.split("=", 1)[1]) / 1e6 / out.duration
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
        self.edit: Optional[Edit] = None  # recadrage et passages retirés

    def start(self, input_path: Path, work_dir: Path, cues: list[Cue], style: SubtitleStyle,
              info: VideoInfo, hardware: Optional[str] = None, intro: Optional[Intro] = None,
              edit: Optional[Edit] = None) -> None:
        self.hardware = hardware
        self.intro = intro
        self.edit = edit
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
                             self._update, self.cancel_event, self.hardware, self.intro, self.edit)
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
                             self._update, self.cancel_event, intro=self.intro, edit=self.edit)
                else:
                    burn(input_path, self.output_path, work_dir, cues, style, info,
                         self._update, self.cancel_event, intro=self.intro, edit=self.edit)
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

