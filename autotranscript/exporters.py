"""Création des fichiers d'export : texte, Word, dialogue et sous-titres (.srt)."""

from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from .i18n import tr
from .languages import language_name
from .transcript import (
    Block,
    Transcript,
    Word,
    ends_sentence,
    join_words,
    paragraphs,
    silence_between,
    speaker_blocks,
)

FORMATS = {
    # identifiant : (extension, suffixe ajouté au nom du fichier, type MIME)
    "texte": (".txt", "", "text/plain; charset=utf-8"),
    "dialogue": (".txt", " - dialogue", "text/plain; charset=utf-8"),
    "word": (
        ".docx",
        "",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "srt": (".srt", "", "application/x-subrip; charset=utf-8"),
}

# Petits mots qui annoncent la suite : un sous-titre évite de finir par l'un
# d'eux (« il parle | de la maison » plutôt que « il parle de | la maison »).
WEAK_ENDINGS = {
    "fr": set("""
        le la les un une des du de au aux ce cet cette ces mon ma mes ton ta tes son sa ses
        notre nos votre vos leur leurs quel quelle quels quelles toute toutes chaque quelques plusieurs
        à en dans par pour sur sous avec sans chez vers entre contre
        et ou mais donc car ni que qui quand si comme lorsque puisque
        je tu il ils on ne se me te très
        d'un d'une qu'un qu'une qu'il qu'ils qu'elle qu'elles qu'on s'il s'ils
        jusqu'à jusqu'au lorsqu'il lorsqu'on puisqu'il puisqu'on
    """.split()),
    "en": set("""
        the a an this that these those my your his its our their
        to of in on at for with from by about as into
        and or but so if than when because i you he she we they
    """.split()),
}

# Coût d'une coupure maladroite, comparé à celui d'un sous-titre de plus.
WEAK_ENDING_COST = 1.0  # sous-titre qui finit par « de », « la », « et »…
INNER_PAUSE_COST = 0.5  # virgule au milieu d'un sous-titre plutôt qu'à la fin

# Sous-titres : une pause plus longue que ça coupe le sous-titre (réglable).
SUBTITLE_PAUSE = 0.5
# Sous-titres : un trou plus court que ça est comblé pour éviter le clignotement.
SUBTITLE_FILL_GAP = 0.6
SUBTITLE_MIN_DURATION = 0.4


@dataclass
class ExportOptions:
    format: str = "texte"
    show_speakers: bool = True
    show_timestamps: bool = False
    names: dict[int, str] = field(default_factory=dict)
    words_per_subtitle: int = 3
    max_chars: int = 0  # caractères par sous-titre, espaces compris (0 = pas de limite)
    uppercase: bool = False
    remove_punctuation: bool = False
    split_on_sentences: bool = True
    pause_split: float = SUBTITLE_PAUSE
    language: str = "fr"  # langue de l'interface : « Personne 1 » ou « Speaker 1 »…


@dataclass
class ExportedFile:
    content: bytes
    filename: str
    media_type: str


def export(transcript: Transcript, options: ExportOptions) -> ExportedFile:
    if options.format not in FORMATS:
        raise ValueError(f"Format inconnu : {options.format}")
    extension, suffix, media_type = FORMATS[options.format]
    builders = {
        "texte": _plain_text,
        "dialogue": _dialogue,
        "word": _word,
        "srt": _srt,
    }
    content = builders[options.format](transcript, options)
    if isinstance(content, str):
        content = content.encode("utf-8")
    return ExportedFile(content, export_filename(transcript, options.format), media_type)


def export_filename(transcript: Transcript, format: str) -> str:
    extension, suffix, _ = FORMATS[format]
    stem = Path(transcript.source_name).stem or "transcription"
    return f"{stem}{suffix}{extension}"


# --------------------------------------------------------------------------
# Outils communs
# --------------------------------------------------------------------------


def speaker_name(options: ExportOptions, speaker: Optional[int]) -> str:
    if speaker is None:
        return ""
    custom = (options.names.get(speaker) or "").strip()
    return custom or tr("Personne {n}", options.language, n=speaker + 1)


def _uses_speakers(transcript: Transcript, options: ExportOptions) -> bool:
    return transcript.has_speakers and options.show_speakers


def _blocks(transcript: Transcript, options: ExportOptions) -> list[Block]:
    """Répliques si les personnes sont distinguées, sinon un seul bloc."""
    if transcript.has_speakers:
        return speaker_blocks(transcript.words, lambda s: speaker_name(options, s))
    if not transcript.words:
        return []
    return [Block(speaker=None, words=transcript.words)]


def clock(seconds: float) -> str:
    """00:01:23"""
    seconds = int(seconds)
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def human_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min {secs:02d} s"
    return f"{secs} s"


# --------------------------------------------------------------------------
# Texte simple
# --------------------------------------------------------------------------


def _plain_text(transcript: Transcript, options: ExportOptions) -> str:
    with_names = _uses_speakers(transcript, options)
    lines = []
    for block in _blocks(transcript, options):
        for i, paragraph in enumerate(paragraphs(block.words)):
            line = join_words(paragraph)
            if with_names and i == 0:
                line = tr("{name} : {text}", options.language, name=speaker_name(options, block.speaker), text=line)
            if options.show_timestamps:
                line = f"[{clock(paragraph[0].start)}] {line}"
            lines.append(line)
    return "\n\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Dialogue : une réplique par personne
# --------------------------------------------------------------------------


def _dialogue(transcript: Transcript, options: ExportOptions) -> str:
    lines = []
    for block in _blocks(transcript, options):
        name = speaker_name(options, block.speaker)
        groups = [block.words] if name else paragraphs(block.words)
        for words in groups:
            line = tr("{name} : {text}", options.language, name=name, text=join_words(words)) if name else join_words(words)
            if options.show_timestamps:
                line = f"[{clock(words[0].start)}] {line}"
            lines.append(line)
    return "\n\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Document Word
# --------------------------------------------------------------------------

SPEAKER_COLORS = ("1F5FAD", "B5470F", "2E7D32", "8E24AA", "C62828", "00838F", "6D4C41", "5D6D7E")


def _word(transcript: Transcript, options: ExportOptions) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    grey = RGBColor(0x6B, 0x6B, 0x6B)
    lang = options.language
    title = tr("Transcription – {name}", lang, name=transcript.source_name)
    document = Document()
    document.core_properties.title = title
    document.add_heading(title, level=1)

    language = language_name(transcript.language, lang)
    if transcript.translated_from:  # « français → anglais » : traduit par Whisper
        language = f"{language_name(transcript.translated_from, lang)} → {language}"
    details = [
        tr("Date : {date}", lang, date=date.today().strftime(tr("%d/%m/%Y", lang))),
        tr("Durée : {duration}", lang, duration=human_duration(transcript.duration)),
        tr("Langue : {language}", lang, language=language),
    ]
    with_names = _uses_speakers(transcript, options)
    if with_names:
        names = []
        for speaker in transcript.speakers:
            name = speaker_name(options, speaker)
            if name not in names:
                names.append(name)
        details.append(tr("Personnes : {names}", lang, names=", ".join(names)))
    meta = document.add_paragraph()
    meta_run = meta.add_run("  ·  ".join(details))
    meta_run.font.size = Pt(9)
    meta_run.font.color.rgb = grey

    for block in _blocks(transcript, options):
        if with_names:
            header = document.add_paragraph()
            header.paragraph_format.space_before = Pt(10)
            header.paragraph_format.space_after = Pt(2)
            header.paragraph_format.keep_with_next = True
            name_run = header.add_run(speaker_name(options, block.speaker))
            name_run.bold = True
            name_run.font.color.rgb = RGBColor.from_string(
                SPEAKER_COLORS[(block.speaker or 0) % len(SPEAKER_COLORS)]
            )
            if options.show_timestamps:
                time_run = header.add_run(f"   {clock(block.start)}")
                time_run.font.size = Pt(9)
                time_run.font.color.rgb = grey
        for words in paragraphs(block.words):
            paragraph = document.add_paragraph()
            if options.show_timestamps and not with_names:
                time_run = paragraph.add_run(f"[{clock(words[0].start)}] ")
                time_run.font.color.rgb = grey
            paragraph.add_run(join_words(words))

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------------------
# Sous-titres .srt (DaVinci Resolve, Premiere, CapCut…)
# --------------------------------------------------------------------------


@dataclass
class CueWord:
    start: float
    end: float
    text: str  # tel qu'affiché (après majuscules, ponctuation)
    id: int = -1  # numéro du mot de la transcription (Word.id)
    color: str = ""  # couleur choisie à la main pour ce mot (« #RRGGBB »), ou rien
    big: bool = False  # mot-clé mis en valeur : affiché plus gros


@dataclass
class Cue:
    start: float
    end: float
    text: str
    words: list[CueWord] = field(default_factory=list)
    speaker: Optional[int] = None  # personne qui parle (un sous-titre n'en mélange jamais deux)
    emoji: str = ""  # emoji affiché au-dessus du texte (code du catalogue, emojis.py), ou rien
    zoom: bool = False  # la vidéo zoome légèrement pendant ce sous-titre (moment fort)


def _phrases(transcript: Transcript, options: ExportOptions) -> list[list[Word]]:
    """Morceaux qu'un sous-titre ne doit jamais chevaucher.

    On coupe à chaque changement de personne, à chaque pause, et (si l'option
    est cochée) à chaque fin de phrase, quel que soit le nombre de mots choisi.
    """
    words = transcript.words
    phrases: list[list[Word]] = []
    current: list[Word] = []
    for i, word in enumerate(words):
        current.append(word)
        next_word = words[i + 1] if i + 1 < len(words) else None
        if (
            next_word is None
            or (options.split_on_sentences and ends_sentence(word))
            or next_word.speaker != word.speaker
            or silence_between(transcript.speech_regions, word.end, next_word.start)
            >= options.pause_split
        ):
            phrases.append(current)
            current = []
    return phrases


def _weak_ending(word: Word, weak_words: set[str]) -> bool:
    text = word.text.lower().lstrip("«“\"'(¿¡ ")
    return text in weak_words  # « de, » (avec ponctuation) n'en fait pas partie


def _fits(lengths: list[float], space: float, limit: float, max_lines: int, extra: float = 0.0) -> bool:
    """Ces mots tiennent-ils sur au plus `max_lines` lignes de longueur
    `limit` (0 = pas de limite) ? Un mot plus long que la limite occupe une
    ligne à lui seul. `extra` : part de la longueur du mot le plus long de la
    ligne ajoutée à la ligne (le mot prononcé agrandi, dans la vidéo)."""
    if not limit:
        return True
    lines, current, widest = 1, None, 0.0  # longueur de la ligne en cours (None : vide)
    for length in lengths:
        if current is None:
            current, widest = length, length
        elif current + space + length + extra * max(widest, length) <= limit + 1e-9:
            current += space + length
            widest = max(widest, length)
        else:
            lines += 1
            current, widest = length, length
            if lines > max_lines:
                return False
    return True


def _balanced_chunks(
    words: list[Word], max_words: int, limit: float, lengths: list[float], space: float = 1,
    weak: Optional[list[bool]] = None, max_lines: int = 1, extra: float = 0.0,
) -> list[list[Word]]:
    """Coupe une phrase en sous-titres d'au plus `max_words` mots et d'une
    longueur d'au plus `limit` (0 = pas de limite) par ligne, sur au plus
    `max_lines` lignes.

    La longueur d'un sous-titre est la somme des longueurs de ses mots plus
    les espaces : en caractères (lengths = nombre de lettres, space = 1) ou en
    largeur réelle à l'écran (largeurs mesurées dans la police).

    On cherche d'abord le moins de sous-titres possible, en ajoutant un coût
    pour chaque coupure maladroite : un sous-titre qui finit par un petit mot
    annonçant la suite (`weak` : « de », « la », « et »… : autant qu'un
    sous-titre de plus), ou qui a une virgule au milieu plutôt qu'à la fin
    (moitié moins). Puis les longueurs les plus régulières.
    Exemple avec 3 mots maximum : 4 mots donnent 2 + 2 plutôt que 3 + 1. Un mot
    plus long que la limite forme un sous-titre à lui seul.
    """
    n = len(words)
    weak = weak or [False] * n
    # best[i] = (sous-titres + fins maladroites, fins maladroites, irrégularité
    # des longueurs, irrégularité des mots, début du dernier sous-titre) pour
    # les i premiers mots.
    best: list = [(0, 0, 0.0, 0, 0)] + [None] * n
    pauses = [w.text.rstrip("»”’\"')").endswith((",", ";", ":")) for w in words]
    for end in range(1, n + 1):
        length = -space
        inner_pauses = 0  # virgules au milieu du sous-titre
        for start in range(end - 1, max(-1, end - max_words - 1), -1):
            length += lengths[start] + space
            count = end - start
            if start < end - 1 and pauses[start]:
                inner_pauses += 1
            if limit and count > 1 and not _fits(lengths[start:end], space, limit, max_lines, extra):
                break  # ajouter des mots ne fera que rallonger
            prev = best[start]
            awkward = inner_pauses * INNER_PAUSE_COST + (WEAK_ENDING_COST if end < n and weak[end - 1] else 0)
            candidate = (prev[0] + 1 + awkward, prev[1] + awkward, prev[2] + length * length,
                         prev[3] + count * count, start)
            if best[end] is None or candidate[:4] < best[end][:4]:
                best[end] = candidate
    chunks: list[list[Word]] = []
    end = n
    while end > 0:
        start = best[end][4]
        chunks.append(words[start:end])
        end = start
    return chunks[::-1]


def clean_subtitle_text(text: str, uppercase: bool, remove_punctuation: bool) -> str:
    if remove_punctuation:
        # Retire virgules, points… sauf dans les nombres (3,5 ou 10.000).
        text = re.sub(r"[,.;:…](?!\d)|(?<!\d)[,.;:…]", "", text)
        text = re.sub(r"[«»“”\"]", "", text)
        text = re.sub(r"\s+", " ", text).strip()
    if uppercase:
        text = text.upper()
    return text


def build_cues(
    transcript: Transcript,
    options: ExportOptions,
    measure: Optional[Callable[[str], float]] = None,
    max_width: float = 0.0,
    max_lines: int = 1,
    highlight_extra: float = 0.0,
) -> list[Cue]:
    """Découpe le texte en sous-titres.

    La longueur d'un sous-titre est limitée en caractères (options.max_chars),
    ou, si `measure` est donné, en largeur à l'écran : `measure(texte)` renvoie
    la largeur d'un texte, qui ne doit pas dépasser `max_width` (0 = pas de
    limite) par ligne, sur au plus `max_lines` lignes. `highlight_extra` :
    part de la largeur du mot le plus large d'une ligne ajoutée à la ligne
    (le mot prononcé agrandi dans la vidéo).
    """
    max_words = max(1, int(options.words_per_subtitle))

    def shown(word: Word) -> str:  # texte affiché (après majuscules, ponctuation)
        return clean_subtitle_text(word.text, options.uppercase, options.remove_punctuation)

    if measure is not None:  # largeur réelle à l'écran
        space, limit = measure(" "), max(0.0, max_width)
    else:  # nombre de caractères
        measure, space, limit = len, 1, max(0, int(options.max_chars))

    weak_words = WEAK_ENDINGS.get(transcript.language, set())
    groups: list[list[Word]] = []
    for phrase in _phrases(transcript, options):
        lengths = [measure(shown(w)) for w in phrase]
        weak = [_weak_ending(w, weak_words) for w in phrase]
        groups.extend(_balanced_chunks(phrase, max_words, limit, lengths, space, weak, max(1, int(max_lines)),
                                       highlight_extra if measure is not len else 0.0))

    cues: list[Cue] = []
    for words in groups:
        shown_words = [CueWord(w.start, w.end, shown(w), w.id) for w in words]
        shown_words = [w for w in shown_words if w.text]
        if shown_words:
            text = " ".join(w.text for w in shown_words)
            cues.append(Cue(words[0].start, words[-1].end, text, shown_words, speaker=words[0].speaker))

    # Ajuste les horaires : pas de chevauchement, pas de clignotement.
    for i, cue in enumerate(cues):
        next_start = cues[i + 1].start if i + 1 < len(cues) else math.inf
        if i > 0 and cue.start < cues[i - 1].end:
            cue.start = cues[i - 1].end
        if next_start - cue.end < SUBTITLE_FILL_GAP:
            cue.end = next_start
        cue.end = max(cue.end, min(cue.start + SUBTITLE_MIN_DURATION, next_start))
        cue.end = min(cue.end, next_start)
        if cue.end <= cue.start:
            cue.end = cue.start + 0.05
        for word in cue.words:  # les mots restent dans leur sous-titre
            word.start = min(max(word.start, cue.start), cue.end)
            word.end = min(max(word.end, word.start), cue.end)
    return cues


def srt_time(seconds: float) -> str:
    millis = int(round(max(seconds, 0) * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def srt_text(cues: list[Cue]) -> str:
    return "\n".join(
        f"{n}\n{srt_time(c.start)} --> {srt_time(c.end)}\n{c.text}\n" for n, c in enumerate(cues, 1)
    )


def _srt(transcript: Transcript, options: ExportOptions) -> str:
    return srt_text(build_cues(transcript, options))
