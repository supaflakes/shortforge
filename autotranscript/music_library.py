"""Module Musique : la bibliothèque des morceaux créés, les styles et les
plans proposés, le morceau de référence et le morceau à reprendre.

Les morceaux (fichiers WAV) sont rangés dans le dossier « Musique » de
l'utilisateur, sous-dossier « ShortForge » : faciles à retrouver pour les
glisser dans un logiciel de montage. Leur liste, avec ce qui a servi à les
créer (description, style, plan, tempo…), est gardée dans les données de
l'application (« musique.json »). Un morceau dont le fichier a disparu
(supprimé à la main) n'apparaît plus dans la liste.

Le morceau de référence (facultatif) est un fichier audio choisi par
l'utilisateur, dont ACE-Step reprend le son (instruments, mixage, ambiance)
sans sa mélodie. Le morceau à reprendre (facultatif aussi) est rejoué dans le
style décrit : ACE-Step en garde la mélodie, le rythme et les accords
(« cover »). Chacun est converti une fois en WAV dans les données de
l'application (« musique-reference.wav », « musique-reprise.wav »), et sert
jusqu'à ce qu'il soit retiré.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import audio
from .desktop import data_dir

MAX_TITLE = 80
REFERENCE_SECONDS = 300  # du morceau de référence, seules les 5 premières minutes servent
COVER_SECONDS = 600  # du morceau à reprendre, les 10 premières minutes (le plus long que fait ACE-Step)

_lock = threading.Lock()


# --------------------------------------------------------------------------
# Styles proposés : un nom, la description qui remplit le champ « Description »
# et le plan qui sert quand le plan du morceau reste « Automatique ».
# La description est écrite comme celles avec lesquelles ACE-Step a appris (en
# anglais, en phrases) : le genre, l'ambiance, six ou sept instruments, le
# grain du son, et comment l'arrangement évolue (qui ouvre le morceau, qui
# prend la mélodie, les solos). Le plan reprend ces moments, avec les mêmes
# instruments (ACE-Step s'embrouille si le plan et la description ne disent
# pas la même chose) ; jamais de mot qui appellerait une voix : la musique est
# instrumentale. `former` : les descriptions d'avant, remplacées dans le formulaire.
# --------------------------------------------------------------------------

STYLE_PLAN_MIN_SECONDS = 30  # plus court, les étapes du plan d'un style seraient trop serrées


@dataclass(frozen=True)
class Style:
    id: str
    name: str
    name_en: str
    prompt: str
    plan: str
    former: tuple[str, ...] = ()


STYLES = (
    Style("lofi", "Lo-fi chill", "Lo-fi chill",
          "A mellow, nostalgic lo-fi hip hop instrumental with a cozy late-night atmosphere. A warm Rhodes "
          "electric piano plays jazzy chords over dusty boom bap drums and a deep, round bassline, with gentle "
          "vinyl crackle and tape saturation. A soft jazzy guitar answers with a relaxed melody, and a short "
          "Rhodes solo brings some variation before the guitar melody returns. Laid-back, warm and intimate "
          "until a gentle fade.",
          "[Intro - Rhodes piano and vinyl crackle]\n[Main Theme - jazzy guitar melody]\n[Rhodes Solo]\n"
          "[Breakdown - drums and bass]\n[Main Theme - jazzy guitar melody]\n[Outro - gentle fade]",
          ("lo-fi hip hop, mellow and nostalgic, warm Rhodes electric piano, soft jazzy guitar chords, "
           "dusty boom bap drums, deep round bass, gentle vinyl crackle, tape saturation, laid-back groove, "
           "cozy late-night atmosphere",
           "lo-fi hip hop, mellow, warm Rhodes piano, dusty drums, soft vinyl crackle, relaxed, chill")),
    Style("pop", "Pop joyeuse", "Happy pop",
          "An upbeat, happy modern pop instrumental with catchy, feel-good energy. Strummed acoustic guitar "
          "and a bouncy bass open the track, then punchy drums with handclaps kick in. A bright synth lead "
          "carries a memorable hook over shimmering synth pads, and a short breakdown strips back to handclaps "
          "and bass before the full arrangement returns even bigger. Polished studio production with a wide, "
          "sparkling mix.",
          "[Intro - acoustic guitar]\n[Main Theme - bright synth lead]\n[Climax - full and catchy]\n"
          "[Breakdown - handclaps and bass]\n[Climax - full and catchy]\n[Outro]",
          ("upbeat modern pop, happy and catchy, bright synth lead melody, strummed acoustic guitar, "
           "punchy drums with handclaps, bouncy bass, shimmering synth pads, polished studio production, "
           "energetic feel-good groove",
           "upbeat pop, happy and catchy, bright synth melody, acoustic guitar, energetic drums, feel-good")),
    Style("cinematique", "Cinématique épique", "Epic cinematic",
          "An epic, heroic orchestral piece in the style of a high-fidelity film trailer score. It opens with "
          "quiet low strings and distant cymbal swells, then taiko drums and timpani build the tension. Bold "
          "French horns and brass state a powerful main theme over a soaring string section, and after a brief "
          "passage for solo strings the full orchestra returns for a grand, triumphant climax. Wide concert "
          "hall reverb and huge dynamics.",
          "[Intro - quiet low strings]\n[Build-up - taiko drums and timpani]\n[Main Theme - French horns and brass]\n"
          "[Interlude - solo strings]\n[Climax - full orchestra, epic]\n[Outro - resolving]",
          ("epic cinematic orchestral, heroic and powerful, soaring string section, bold French horns and brass, "
           "taiko drums and timpani, deep low strings, cymbal swells, grand trailer build-up, wide concert hall "
           "reverb, high-fidelity film score",
           "epic cinematic orchestral, powerful strings, brass, taiko drums, heroic, building tension, trailer")),
    Style("edm", "Électro / EDM", "Electro / EDM",
          "An energetic progressive house instrumental with a euphoric festival feel. A catchy plucked synth "
          "lead opens over soft pads, then a punchy four-on-the-floor kick and a rolling sidechained bass drive "
          "the build-up, with risers and noise sweeps raising the tension. The drop explodes with big supersaw "
          "chords, followed by a calm breakdown and a second, even bigger drop. Loud, polished club mix with a "
          "wide stereo image.",
          "[Intro - plucked synth]\n[Build-up - risers and noise sweeps]\n[Drop - big supersaw chords]\n"
          "[Breakdown - soft pads]\n[Build-up - rising tension]\n[Drop - euphoric, full energy]\n[Outro]",
          ("energetic EDM, progressive house, punchy four-on-the-floor kick, big supersaw synth chords, "
           "catchy plucked lead melody, rolling sidechained bass, risers and noise sweeps, euphoric build-up "
           "and drop, loud polished club mix",
           "energetic EDM, electronic dance music, punchy kick, big synth drop, festival energy")),
    Style("hiphop", "Hip-hop / Trap", "Hip-hop / Trap",
          "A dark, confident modern trap instrumental with a heavy low end. A moody piano melody opens over "
          "atmospheric synth pads, then a deep sliding 808 bass, crisp rolling hi-hats and a hard snappy snare "
          "kick in. A haunting bell melody takes the lead in the middle section, and a short beat switch strips "
          "the drums back before the full beat returns. Polished modern mix with punchy, hard-hitting drums.",
          "[Intro - moody piano]\n[Main Theme - 808 and rolling hi-hats]\n[Variation - bell melody]\n"
          "[Breakdown - beat switch]\n[Main Theme - full beat]\n[Outro - piano]",
          ("modern hip hop trap beat, dark and confident, deep sliding 808 bass, crisp rolling hi-hats, "
           "hard snappy snare, moody piano melody, atmospheric synth pads, subtle bell accents, heavy low end, "
           "polished modern mix",
           "hip hop trap beat, deep 808 bass, crisp hi-hats, dark piano, confident and modern")),
    Style("acoustique", "Acoustique douce", "Soft acoustic",
          "A soft, warm acoustic folk instrumental with an intimate, heartfelt mood. A fingerpicked acoustic "
          "guitar opens alone, then a gentle piano and soft brushed percussion join in. A light cello plays a "
          "warm melody in the middle section, and a subtle mandolin adds sparkle as the arrangement grows, "
          "before the guitar closes the piece alone. Airy natural room sound, like an organic live recording.",
          "[Intro - fingerpicked guitar]\n[Main Theme - guitar and gentle piano]\n[Interlude - cello melody]\n"
          "[Main Theme - mandolin joins]\n[Outro - guitar alone]",
          ("soft acoustic folk, warm and intimate, fingerpicked acoustic guitar, gentle piano, light cello, "
           "soft brushed percussion, subtle mandolin, airy natural room sound, organic live recording, "
           "peaceful and heartfelt",
           "soft acoustic guitar, gentle folk, warm and intimate, light percussion, peaceful")),
    Style("ambiance", "Ambiance calme", "Calm ambient",
          "A calm, meditative ambient instrumental with a dreamy, soothing atmosphere. Warm drones and slowly "
          "evolving synth pads open the piece, then soft felt piano notes drift in with a delicate melody. "
          "Airy shimmering textures, distant chimes and a gentle nature atmosphere float through a lush reverb, "
          "and the layers slowly swell and recede before fading into silence. Spacious, peaceful and unhurried.",
          "[Intro - warm drones]\n[Main Theme - soft felt piano]\n[Interlude - shimmering textures and chimes]\n"
          "[Main Theme - evolving pads]\n[Outro - fade into silence]",
          ("calm ambient, meditative and dreamy, slow evolving synth pads, soft felt piano notes, warm drones, "
           "airy shimmering textures, distant chimes, gentle nature atmosphere, lush reverb, spacious and "
           "soothing, slow tempo",
           "ambient, atmospheric pads, calm and meditative, soft evolving textures, slow")),
    Style("motivant", "Motivant", "Uplifting",
          "An inspiring, uplifting instrumental with positive, motivational energy. Bright piano arpeggios "
          "open the track, then a warm string section and light acoustic guitar join over soft synth pads. "
          "Steady modern percussion enters and the arrangement builds to a full, powerful climax, with a brief "
          "reflective moment for piano and guitar before a final, triumphant lift. Polished, modern production.",
          "[Intro - piano arpeggios]\n[Main Theme - strings and acoustic guitar]\n[Build-up - percussion enters]\n"
          "[Climax - full and uplifting]\n[Bridge - piano and guitar]\n[Finale - triumphant]",
          ("inspiring uplifting background music, positive and motivational, bright piano arpeggios, "
           "warm string section, light acoustic guitar, steady modern percussion, soft synth pads, "
           "gradual build to a full arrangement, polished production",
           "inspiring uplifting background music, piano and strings, light percussion, positive, motivational")),
    Style("suspense", "Suspense", "Suspense",
          "A tense, mysterious dark cinematic instrumental in the style of a thriller film score. Ticking "
          "percussion and deep cello drones open the piece, then a pulsing low synth ostinato drives the "
          "tension forward. Eerie piano notes and cold metallic textures appear in a quieter, unsettling "
          "passage, before staccato strings join and the tension builds to a dark, intense climax. Wide, "
          "cinematic and ominous.",
          "[Intro - ticking percussion and cello drones]\n[Main Theme - pulsing synth ostinato]\n"
          "[Interlude - eerie piano]\n[Build-up - staccato strings]\n[Climax - dark and intense]\n"
          "[Outro - fading tension]",
          ("suspenseful dark cinematic, tense and mysterious, pulsing low synth ostinato, staccato strings, "
           "deep cello drones, ticking percussion, eerie piano notes, metallic textures, slow-building tension, "
           "thriller film score",
           "suspenseful dark cinematic, tense pulsing synth, low strings, mysterious, thriller")),
    Style("rock", "Rock énergique", "Energetic rock",
          "An energetic, anthemic rock instrumental with a raw stadium sound. Distorted electric guitar riffs "
          "open the track, then powerful live drums and a solid bass guitar kick in as a tight band. A Hammond "
          "organ fills out a short bridge, followed by a soaring, melodic lead guitar solo, before the main "
          "riff returns with big, driving energy. Loud, punchy and full of attitude.",
          "[Intro - distorted guitar riff]\n[Main Theme - full band]\n[Bridge - Hammond organ]\n"
          "[Guitar Solo - melodic]\n[Main Theme - big and anthemic]\n[Outro - final chord]",
          ("energetic rock, driving and anthemic, distorted electric guitar riffs, melodic lead guitar, "
           "powerful live drums, solid bass guitar, Hammond organ layer, big chorus energy, raw stadium sound, "
           "tight band performance",
           "energetic rock, driving electric guitars, powerful drums, bass, anthemic")),
    Style("jazz", "Jazz lounge", "Jazz lounge",
          "A smooth jazz lounge instrumental with a relaxed evening mood. Mellow piano comping opens over a "
          "walking upright bass and brushed jazz drums, then a smooth tenor saxophone plays the main melody. "
          "The piano takes an expressive solo, followed by a soft muted trumpet solo, before the saxophone "
          "returns with the theme. Intimate club atmosphere and a warm analog recording.",
          "[Intro - piano]\n[Main Theme - tenor saxophone]\n[Piano Solo]\n[Trumpet Solo - muted]\n"
          "[Main Theme - tenor saxophone]\n[Outro - soft ending]",
          ("smooth jazz lounge, relaxed evening mood, walking upright bass, brushed jazz drums, mellow piano "
           "comping, smooth tenor saxophone melody, soft muted trumpet, intimate club atmosphere, warm analog "
           "recording",
           "smooth jazz lounge, upright bass, brushed drums, piano, saxophone, relaxed evening")),
    Style("funk", "Funk groovy", "Groovy funk",
          "An upbeat, groovy 70s funk instrumental, fun and danceable. A tight syncopated drum break opens the "
          "track, then a slap bass and a wah-wah rhythm guitar lock into the groove. Punchy brass stabs answer "
          "the main riff, a clavinet takes a funky solo over a Hammond organ, and the full band returns for a "
          "final groove. Warm analog sound with a tight, live band feel.",
          "[Intro - drum break]\n[Main Theme - slap bass and wah guitar]\n[Interlude - brass stabs]\n"
          "[Clavinet Solo]\n[Main Theme - full groove]\n[Outro - fade out]",
          ("groovy funk, upbeat and fun, slap bass, wah-wah rhythm guitar, tight syncopated drums, punchy brass "
           "stabs, clavinet, Hammond organ, 70s analog warmth, danceable groove",
           "funky groove, slap bass, wah guitar, tight drums, brass stabs, upbeat and fun")),
)


def get_style(style_id: str) -> Optional[Style]:
    return next((s for s in STYLES if s.id == style_id), None)


def styles() -> list[dict]:
    return [{"id": s.id, "name": s.name, "prompt": s.prompt, "former": list(s.former)} for s in STYLES]


def style_plan(style_id: str, prompt: str, duration: float) -> str:
    """Le plan d'un style, quand le plan du morceau reste « Automatique » : si
    la description est encore celle du style (changée, elle pourrait ne plus
    citer les instruments du plan) et si le morceau dure assez pour ses
    étapes ; "" sinon (le modèle décide)."""
    style = get_style(style_id)
    if style is None or prompt.strip() != style.prompt or duration < STYLE_PLAN_MIN_SECONDS:
        return ""
    return style.plan


# --------------------------------------------------------------------------
# Plans proposés : les étapes du morceau, dans l'ordre, une par ligne entre
# crochets (en anglais). ACE-Step les reçoit à la place des paroles : sans
# paroles, la musique reste instrumentale.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    text: str


PLANS = (
    Plan("montee", "Montée progressive",
         "[Intro - soft, sparse]\n[Build-up - layers added gradually]\n[Climax - full arrangement, powerful]\n"
         "[Outro - fade out]"),
    Plan("refrains", "Couplets et refrains",
         "[Intro]\n[Verse - instrumental, light]\n[Chorus - instrumental, full and catchy]\n"
         "[Verse - instrumental, light]\n[Chorus - instrumental, full and catchy]\n[Outro]"),
    Plan("fond", "Fond sonore régulier",
         "[Intro - gentle]\n[Main Theme - steady groove]\n[Main Theme - subtle variation]\n[Outro - gentle ending]"),
    Plan("drop", "Montée et drop (électro)",
         "[Intro]\n[Build-up - rising tension]\n[Drop - big, energetic]\n[Breakdown - calm, minimal]\n"
         "[Build-up - rising tension]\n[Drop - big, energetic]\n[Outro]"),
    Plan("epique", "Épique (bande-annonce)",
         "[Intro - quiet, mysterious]\n[Build-up - tension rising]\n[Climax - epic, powerful]\n"
         "[Outro - resolving, fading]"),
)


def plans() -> list[dict]:
    return [{"id": p.id, "name": p.name, "text": p.text} for p in PLANS]


def clean_structure(text: str, limit: int) -> str:
    """Plan écrit par l'utilisateur : une étape par ligne, entre crochets. Un
    texte sans crochets y est mis (sinon ACE-Step le chanterait), et le plan
    s'arrête à la dernière étape entière avant `limit` caractères."""
    lines: list[str] = []
    size = 0
    for piece in re.split(r"[\[\]\r\n]+", str(text or "")):
        piece = " ".join(piece.split())
        if not piece:
            continue
        size += len(piece) + 3  # crochets et retour à la ligne
        if size > limit:
            break
        lines.append(f"[{piece}]")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Dossiers
# --------------------------------------------------------------------------


def library_dir() -> Path:
    """Dossier des morceaux : Musique/ShortForge (ou, sans dossier Musique,
    dans les données de l'application). Il est créé avec le premier morceau."""
    home = Path.home()
    for name in ("Music", "Musique"):
        if (home / name).is_dir():
            return home / name / "ShortForge"
    return data_dir() / "musique"


def index_path() -> Path:
    return data_dir() / "musique.json"


# --------------------------------------------------------------------------
# Titres et noms de fichiers
# --------------------------------------------------------------------------


def clean_title(title: str) -> str:
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    return title[:MAX_TITLE].strip()


def safe_filename(title: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return (stem or "morceau")[:MAX_TITLE]


def base_title(prompt: str, style_id: str = "", lang: str = "fr") -> str:
    """Titre d'un nouveau morceau : le nom du style, sinon les premiers mots
    de la description."""
    style = get_style(style_id)
    if style is not None and (not prompt or prompt.strip() == style.prompt):
        return style.name_en if lang == "en" else style.name
    words = re.findall(r"[\w'’-]+", prompt or "")[:4]
    title = " ".join(words) or ("Track" if lang == "en" else "Morceau")
    return title[:1].upper() + title[1:]


def variant_title(title: str, lang: str = "fr") -> str:
    """« Lo-fi chill 1 – variante » : titre des variantes d'un morceau."""
    return f"{title} – {'variation' if lang == 'en' else 'variante'}"


def cover_title(name: str, lang: str = "fr") -> str:
    """« Mon morceau – reprise » : titre des reprises d'un morceau."""
    return f"{name} – {'cover' if lang == 'en' else 'reprise'}"


def passage_title(title: str, lang: str = "fr") -> str:
    """« Lo-fi chill 1 – passage refait » : un morceau dont un passage a été refait."""
    return f"{title} – {'reworked section' if lang == 'en' else 'passage refait'}"


def numbered_title(base: str, taken: set[str]) -> str:
    """« Lo-fi chill 3 » : le premier numéro libre pour ce titre."""
    base = clean_title(base) or "Morceau"
    number = 1
    while f"{base} {number}".lower() in taken:
        number += 1
    return f"{base} {number}"


def free_path(folder: Path, title: str, keep: Optional[Path] = None) -> Path:
    """Fichier « <titre>.wav » qui n'existe pas encore dans le dossier
    (« <titre> (2).wav » sinon). `keep` : fichier actuel du morceau, accepté."""
    stem = safe_filename(title)
    path = folder / f"{stem}.wav"
    number = 2
    while path.exists() and path != keep:
        path = folder / f"{stem} ({number}).wav"
        number += 1
    return path


# --------------------------------------------------------------------------
# Liste des morceaux
# --------------------------------------------------------------------------


def _read() -> list[dict]:
    try:
        data = json.loads(index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [t for t in data if isinstance(t, dict) and t.get("id") and t.get("file")] if isinstance(data, list) else []


def _write(tracks: list[dict]) -> None:
    path = index_path()
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(tracks, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def _present(tracks: list[dict]) -> list[dict]:
    folder = library_dir()
    return [t for t in tracks if (folder / t["file"]).is_file()]


def list_tracks() -> list[dict]:
    """Les morceaux, le plus récent d'abord, avec le chemin de leur fichier."""
    folder = library_dir()
    with _lock:
        tracks = _present(_read())
    tracks.sort(key=lambda t: -float(t.get("created_at", 0)))
    return [{**t, "path": str(folder / t["file"])} for t in tracks]


def taken_titles() -> set[str]:
    with _lock:
        return {str(t.get("title", "")).lower() for t in _present(_read())}


def add_track(*, title: str, path: Path, prompt: str, style: str, duration: float, bpm: Optional[int],
              keyscale: str, seed: int, version: str, structure: str = "", reference: str = "",
              composer: Optional[bool] = None, creativity: Optional[str] = None, variation: Optional[dict] = None,
              passage: Optional[dict] = None, cover: Optional[dict] = None) -> dict:
    """Range un morceau créé. `seed` : son point de départ (celui du morceau
    d'origine pour une variante, `variation` disant alors de combien elle
    s'en écarte) ; `passage` : pour un passage refait, le morceau d'origine et
    le passage ; `reference` : nom du morceau de référence ; `cover` : pour
    une reprise, le nom du morceau repris et ses réglages ; `composer` : le
    compositeur a-t-il préparé le morceau ? `creativity` : sa créativité
    demandée (None, l'un comme l'autre : sans objet)"""
    track = {
        "id": uuid.uuid4().hex[:12],
        "title": clean_title(title),
        "file": path.name,
        "prompt": prompt,
        "style": style,
        "structure": structure,
        "reference": reference,
        "duration": round(float(duration), 2),
        "bpm": int(bpm) if bpm else None,
        "keyscale": str(keyscale or ""),
        "seed": int(seed),
        "variation": variation,
        "passage": passage,
        "cover": cover,
        "version": version,
        "composer": composer,
        "creativity": creativity,
        "created_at": time.time(),
        "favorite": False,
    }
    with _lock:
        tracks = _present(_read())
        tracks.append(track)
        _write(tracks)
    return {**track, "path": str(path)}


def get_track(track_id: str) -> Optional[dict]:
    return next((t for t in list_tracks() if t["id"] == track_id), None)


def update_track(track_id: str, title: Optional[str] = None, favorite: Optional[bool] = None) -> dict:
    """Renomme un morceau (son fichier aussi, si possible) ou le met dans les favoris."""
    folder = library_dir()
    with _lock:
        tracks = _present(_read())
        track = next((t for t in tracks if t["id"] == track_id), None)
        if track is None:
            raise KeyError(track_id)
        if favorite is not None:
            track["favorite"] = bool(favorite)
        if title is not None:
            title = clean_title(title)
            if not title:
                raise ValueError("le titre est vide")
            track["title"] = title
            current = folder / track["file"]
            wanted = free_path(folder, title, keep=current)
            if wanted != current:
                try:
                    os.replace(current, wanted)
                    track["file"] = wanted.name
                except OSError:
                    pass  # fichier ouvert ailleurs : il garde son nom
        _write(tracks)
    return {**track, "path": str(folder / track["file"])}


def delete_track(track_id: str) -> None:
    folder = library_dir()
    with _lock:
        tracks = _read()
        track = next((t for t in tracks if t["id"] == track_id), None)
        if track is None:
            raise KeyError(track_id)
        (folder / track["file"]).unlink(missing_ok=True)
        _write([t for t in tracks if t["id"] != track_id])


# --------------------------------------------------------------------------
# Morceaux choisis dans l'ordinateur : le morceau de référence (`kind`
# « reference ») et le morceau à reprendre (« cover »)
# --------------------------------------------------------------------------

# Pour chacun : le nom de ses fichiers, ce qui en est gardé et la durée la plus
# courte acceptée, en secondes (une reprise dure autant que l'original : au
# moins 10 secondes, comme tout morceau d'ACE-Step), et le nom donné quand le
# fichier n'en a pas.
CHOSEN = {
    "reference": ("musique-reference", REFERENCE_SECONDS, 1, "Référence"),
    "cover": ("musique-reprise", COVER_SECONDS, 10, "Morceau"),
}


def reference_path(kind: str = "reference") -> Path:
    return data_dir() / f"{CHOSEN[kind][0]}.wav"


def _reference_info_path(kind: str) -> Path:
    return data_dir() / f"{CHOSEN[kind][0]}.json"


def reference_upload_path(suffix: str = "", kind: str = "reference") -> Path:
    """Où recevoir un fichier envoyé par la page, avant de le préparer."""
    data_dir().mkdir(parents=True, exist_ok=True)
    return data_dir() / f"{CHOSEN[kind][0]}-envoi{suffix[:10]}"


def reference_info(kind: str = "reference") -> Optional[dict]:
    """Le morceau choisi : son nom et sa durée (None s'il n'y en a pas)."""
    if not reference_path(kind).is_file():
        return None
    try:
        info = json.loads(_reference_info_path(kind).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    if not isinstance(info, dict):
        info = {}
    return {"name": str(info.get("name") or CHOSEN[kind][3]), "duration": float(info.get("duration") or 0)}


def set_reference(source: Path, name: str, kind: str = "reference") -> dict:
    """Prend le son de `source` (fichier audio ou vidéo) comme morceau de
    référence, ou comme morceau à reprendre ; audio.AudioError si ce fichier
    ne convient pas."""
    stem, max_seconds, min_seconds, default_name = CHOSEN[kind]
    data_dir().mkdir(parents=True, exist_ok=True)
    temporary = reference_path(kind).with_name(f"{stem}.preparation.wav")
    try:
        duration = audio.export_wav(str(source), str(temporary), max_seconds=max_seconds)
        if duration < min_seconds:
            raise audio.AudioError("Ce morceau est trop court : il faut au moins une seconde de son." if min_seconds == 1
                                   else f"Ce morceau est trop court : il faut au moins {min_seconds} secondes de son.")
        os.replace(temporary, reference_path(kind))
    finally:
        temporary.unlink(missing_ok=True)
    info = {"name": clean_title(Path(name).stem) or default_name, "duration": round(duration, 1)}
    _reference_info_path(kind).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def clear_reference(kind: str = "reference") -> None:
    reference_path(kind).unlink(missing_ok=True)
    _reference_info_path(kind).unlink(missing_ok=True)
