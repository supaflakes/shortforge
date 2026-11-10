"""Tests des sous-titres incrustés : style, fichier .ass, et rendu réel avec FFmpeg."""

import shutil
import subprocess
import time
from pathlib import Path

import av
import numpy as np
import pytest

from autotranscript import video
from autotranscript.exporters import Cue, CueWord, ExportOptions, build_cues
from autotranscript.fonts import all_fonts, text_width
from autotranscript.subtitles import (
    PRESETS,
    SubtitleStyle,
    ass_color,
    build_ass,
    cue_size,
    cue_to_json,
    cues_from_json,
    max_text_width,
    measure_for,
    word_box,
)
from autotranscript.transcript import Transcript, Word


def make_cue(start=1.0):
    words = [CueWord(start, start + 0.4, "bonjour"), CueWord(start + 0.5, start + 0.7, "à"),
             CueWord(start + 0.8, start + 1.4, "tous")]
    return Cue(start, start + 1.5, "bonjour à tous", words)


def dialogues(ass: str) -> list[str]:
    return [line for line in ass.splitlines() if line.startswith("Dialogue:")]


def test_style_from_dict_keeps_values_in_bounds():
    style = SubtitleStyle.from_dict({
        "font": "inconnue", "size": 5, "position": -1, "color": "rouge", "highlight": "clignote",
        "animation": "pop", "box": 1, "highlight_color": "#00FF00",
    })
    assert style.font == SubtitleStyle().font
    assert style.size == 0.3 and style.position == 0.0
    assert style.color == SubtitleStyle().color
    assert style.highlight == SubtitleStyle().highlight
    assert style.box is True and style.highlight_color == "#00FF00"


def test_presets_are_valid_styles():
    for preset in PRESETS.values():
        fields = {k: v for k, v in preset.items() if k != "name"}
        assert SubtitleStyle.from_dict(fields).to_dict() == {**SubtitleStyle().to_dict(), **fields}


def test_every_font_has_french_characters():
    for font in all_fonts().values():
        assert font.path.exists()
        missing = [ch for ch in "àâçéèêëîïôùûüœÀÇÉÈŒ«»’" if ch not in font.widths]
        assert not missing, (font.id, missing)


def test_ass_color():
    assert ass_color("#FFE14D") == "&H004DE1FF"
    assert ass_color("#000000", 0x60) == "&H60000000"


def test_spoken_word_is_highlighted_one_after_another():
    style = SubtitleStyle(highlight="scale", animation="none", highlight_color="#FFE14D")
    lines = dialogues(build_ass([make_cue()], style, 1080, 1920))
    assert len(lines) == 3  # un moment par mot
    times = [line.split(",")[1:3] for line in lines]
    assert times == [["0:00:01.00", "0:00:01.50"], ["0:00:01.50", "0:00:01.80"], ["0:00:01.80", "0:00:02.50"]]
    for i, line in enumerate(lines):
        highlighted = line.split("&H004DE1FF")[1].split("}")[1].split("{")[0]
        assert highlighted.strip() == ["BONJOUR", "À", "TOUS"][i]
        assert "\\fscx115" in line


def test_pop_animation_continues_across_moments():
    style = SubtitleStyle(highlight="color", animation="pop")
    cue = Cue(0.0, 1.0, "a b", [CueWord(0.0, 0.05, "a"), CueWord(0.05, 1.0, "b")])
    first, second = dialogues(build_ass([cue], style, 1080, 1920))
    assert "\\fscx55\\fscy55\\t(0,80,\\fscx108" in first
    # Le deuxième moment commence 50 ms après l'apparition : l'animation reprend où elle en était.
    assert "\\t(0,30,\\fscx108\\fscy108)\\t(30,110,\\fscx100\\fscy100)" in second


def test_words_appear_one_by_one():
    style = SubtitleStyle(highlight="none", reveal=True, animation="none")
    lines = dialogues(build_ass([make_cue()], style, 1080, 1920))
    assert len(lines) == 3  # un moment par mot, même sans mise en couleur
    # Les mots pas encore prononcés sont cachés (mais gardent leur place).
    assert [line.count("\\alpha&HFF&") for line in lines] == [2, 1, 0]
    assert "\\alpha&HFF&}TOUS" in lines[1]


def test_highlighter_is_drawn_under_the_spoken_word_after_the_pop():
    style = SubtitleStyle(highlight="box", highlight_color="#8B3DFF", animation="pop", box=True)
    lines = dialogues(build_ass([make_cue(1.0)], style, 1080, 1920))
    # Pour chaque mot : la ligne (calque 0), le surligneur (1), la ligne redessinée
    # par-dessus, seulement dans le surligneur (2).
    assert [line.split(",")[0] for line in lines] == ["Dialogue: 0", "Dialogue: 1", "Dialogue: 2"] * 3
    box, above = lines[1], lines[2]
    assert box.split(",")[1] == "0:00:01.16"  # après le « pop » (160 ms), quand le texte ne bouge plus
    assert "\\an7\\pos(0,0)" in box and "\\p1}m " in box and "&H00FF3D8B" in box
    assert "\\clip(" in above and "\\4a&HFF&" in above  # sans redessiner le fond de la ligne
    assert "\\bord0\\shad0" in above  # ni le contour du mot, qui cacherait le surligneur
    assert "&H00FF3D8B" not in lines[0]  # le mot garde la couleur du texte


def test_highlighter_never_touches_the_next_word():
    for font in all_fonts().values():
        style = SubtitleStyle(font=font.id, highlight="box", uppercase=True)
        words = ["AH", "OUI", "MOANA"]
        _, _, right, _ = word_box(words, 1, style, 100, 500, 500)
        next_word = 500 - text_width("AH OUI MOANA", font.id) * 50 + text_width("AH OUI ", font.id) * 100
        assert next_word - right >= 5, font.id  # au moins 5 % de la taille du texte d'écart


def test_box_style_uses_one_box_per_line():
    style = SubtitleStyle(box=True, box_color="#112233", box_opacity=0.5)
    ass = build_ass([make_cue()], style, 1080, 1920)
    style_line = next(line for line in ass.splitlines() if line.startswith("Style:"))
    assert ",&H80332211,0,0,0,0,100,100,0,0,4," in style_line


def test_special_characters_are_neutralised():
    cue = Cue(0, 1, "a {b} \\N c", [CueWord(0, 0.3, "a"), CueWord(0.3, 0.6, "{b}"), CueWord(0.6, 1, "\\N")])
    text = dialogues(build_ass([cue], SubtitleStyle(highlight="none"), 1080, 1920))[0]
    assert "(B)" in text and "/N" in text


def test_long_text_is_made_smaller_to_fit():
    style = SubtitleStyle(size=0.1, highlight="none")
    short = Cue(0, 1, "oui", [CueWord(0, 1, "oui")])
    long = Cue(0, 1, "anticonstitutionnellement", [CueWord(0, 1, "anticonstitutionnellement")])
    assert cue_size(short, style) == 0.1
    size = cue_size(long, style)
    assert size < 0.1
    width = text_width("ANTICONSTITUTIONNELLEMENT", style.font) + 2 * style.outline
    assert width * size == pytest.approx(style.usable_width)


def test_cues_are_cut_to_fit_the_screen():
    words = [Word(i * 0.3, i * 0.3 + 0.25, w) for i, w in enumerate(
        "extraordinairement magnifiquement incroyablement oui non".split())]
    transcript = Transcript("v.mp4", "fr", 2, "Test", words)
    style = SubtitleStyle(size=0.1)
    cues = build_cues(transcript, ExportOptions(words_per_subtitle=4), measure_for(style), max_text_width(style))
    for cue in cues:
        if len(cue.words) > 1:
            assert measure_for(style)(cue.text) <= max_text_width(style)
    assert all(cue.words for cue in cues)


def test_cues_from_json_cleans_page_data():
    cues = cues_from_json([
        {"start": 2, "end": 5, "text": "deux", "words": [{"start": 2, "end": 3, "text": " deux "}], "speaker": 1},
        {"start": 0, "end": 3, "text": "un mot", "speaker": "x"},
        {"start": 4, "end": 4, "text": "vide"},
        {"start": 6, "end": 7, "text": "   "},
    ], duration=10)
    assert [c.text for c in cues] == ["un mot", "deux"]
    assert cues[0].end == 2  # plus de chevauchement
    assert [w.text for w in cues[0].words] == ["un", "mot"]
    assert [c.speaker for c in cues] == [None, 1]


def test_cues_keep_the_speaker():
    words = [Word(0.0, 0.4, "Bonjour", speaker=0), Word(0.5, 0.9, "Marie", speaker=0),
             Word(1.2, 1.6, "Salut", speaker=1)]
    transcript = Transcript("v.mp4", "fr", 2, "Test", words, has_speakers=True)
    cues = build_cues(transcript, ExportOptions(words_per_subtitle=3))
    assert [(c.text, c.speaker) for c in cues] == [("Bonjour Marie", 0), ("Salut", 1)]


# --------------------------------------------------------------------------
# Rendu réel avec FFmpeg
# --------------------------------------------------------------------------


def make_video(path: Path, width=360, height=640, seconds=2.0) -> Path:
    subprocess.run([
        video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=0x404040:size={width}x{height}:rate=25:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


def decode_jpeg(data: bytes) -> np.ndarray:
    import io

    with av.open(io.BytesIO(data)) as container:
        return next(container.decode(video=0)).to_ndarray(format="rgb24")


@pytest.fixture
def clip(tmp_path):
    return make_video(tmp_path / "entree.mp4")


def test_probe(clip, tmp_path):
    info = video.probe(clip)
    assert (info.width, info.height, info.codec) == (360, 640, "h264")
    assert info.duration == pytest.approx(2.0, abs=0.1)
    assert info.audio_codecs == ["aac"] and info.browser_playable
    audio = tmp_path / "son.m4a"
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "sine=duration=1", "-c:a", "aac", str(audio)], check=True)
    assert video.probe(audio) is None


def test_exact_frame_recreates_an_emptied_work_folder(clip, tmp_path):
    # Le dossier de travail d'une transcription plus ancienne a été vidé pour
    # faire de la place : l'aperçu exact (et la création de la vidéo) le recréent.
    info = video.probe(clip)
    cue = Cue(0.2, 1.8, "ah oh", [CueWord(0.2, 0.9, "ah"), CueWord(1.0, 1.8, "oh")])
    work = tmp_path / "travail-supprime"
    image = decode_jpeg(video.render_frame(clip, work, [cue], SubtitleStyle(), info, 0.5))
    assert image.shape[:2] == (640, 360)


def test_exact_frame_shows_the_spoken_word_in_color(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(highlight="color", highlight_color="#FF0000", color="#FFFFFF",
                          animation="none", position=0.5, size=0.12)
    cue = Cue(0.2, 1.8, "ah oh", [CueWord(0.2, 0.9, "ah"), CueWord(1.0, 1.8, "oh")])
    work = tmp_path / "travail"
    work.mkdir()
    image = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 0.5))
    middle = image[image.shape[0] // 2 - 25: image.shape[0] // 2 + 25]
    red = (middle[..., 0] > 180) & (middle[..., 1] < 80) & (middle[..., 2] < 80)
    white = (middle > 200).all(axis=-1)
    columns_red = np.where(red.any(axis=0))[0]
    columns_white = np.where(white.any(axis=0))[0]
    assert len(columns_red) and len(columns_white)
    assert columns_red.mean() < columns_white.mean()  # « AH » (rouge) avant « OH » (blanc)
    later = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 1.5))
    later_mid = later[later.shape[0] // 2 - 25: later.shape[0] // 2 + 25]
    red_later = (later_mid[..., 0] > 180) & (later_mid[..., 1] < 80) & (later_mid[..., 2] < 80)
    assert np.where(red_later.any(axis=0))[0].mean() > columns_white.mean() - 1


def test_box_is_drawn_behind_the_whole_line(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(box=True, box_color="#00FF00", box_opacity=1.0, highlight="none",
                          animation="none", position=0.5, size=0.1, uppercase=True)
    cue = Cue(0.0, 2.0, "aa bb", [CueWord(0.0, 1.0, "aa"), CueWord(1.0, 2.0, "bb")])
    work = tmp_path / "travail"
    work.mkdir()
    image = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 1.0))
    row = image[image.shape[0] // 2 + int(0.1 * 360 * 0.6)]  # sous les lettres, dans le fond
    green = (row[..., 1] > 200) & (row[..., 0] < 80) & (row[..., 2] < 80)
    columns = np.where(green)[0]
    assert len(columns) > 60
    assert green[columns.min():columns.max() + 1].mean() > 0.95  # un seul fond, sans trou


def test_highlighter_is_drawn_behind_the_spoken_word(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(highlight="box", highlight_color="#00FF00", color="#FFFFFF", outline=0.1,
                          animation="none", position=0.5, size=0.1)
    cue = Cue(0.0, 2.0, "ah oh oui", [CueWord(0.0, 0.6, "ah"), CueWord(0.6, 1.2, "oh"), CueWord(1.2, 2.0, "oui")])
    work = tmp_path / "travail"
    work.mkdir()
    image = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 0.9))
    green = (image[..., 1] > 180) & (image[..., 0] < 100) & (image[..., 2] < 100)
    rows, columns = np.where(green)
    x0, y0, x1, y1 = word_box(["AH", "OH", "OUI"], 1, style, cue_size(cue, style) * 360, 180, 320)
    assert columns.min() == pytest.approx(x0, abs=2) and columns.max() == pytest.approx(x1, abs=2)
    assert rows.min() == pytest.approx(y0, abs=2) and rows.max() == pytest.approx(y1, abs=2)
    inside = image[int(y0) + 2:int(y1) - 2, int(x0) + 2:int(x1) - 2]
    assert (inside > 200).all(axis=-1).sum() > 50  # « OH » est écrit par-dessus, en blanc


def test_words_appear_when_spoken(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(highlight="none", reveal=True, color="#FFFFFF", animation="none",
                          position=0.5, size=0.1)
    cue = Cue(0.0, 2.0, "ah oh oui", [CueWord(0.0, 0.6, "ah"), CueWord(0.6, 1.2, "oh"), CueWord(1.2, 2.0, "oui")])
    work = tmp_path / "travail"
    work.mkdir()
    em = cue_size(cue, style) * 360
    oh_starts = word_box(["AH", "OH", "OUI"], 1, style, em, 180, 320)[0]
    early = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 0.3))
    white = np.where((early > 200).all(axis=-1).any(axis=0))[0]
    assert len(white) and white.max() < oh_starts  # seulement « AH »
    late = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 1.5))
    assert np.where((late > 200).all(axis=-1).any(axis=0))[0].max() > 180 + em  # toute la ligne


def test_burn_keeps_size_duration_and_sound(clip, tmp_path):
    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    output = work / video.output_name("Mon film : été.mp4", info)
    progress = []
    video.burn(clip, output, work, [make_cue(0.2)], SubtitleStyle(), info, progress.append)
    assert output.name == "Mon film été - sous-titres.mp4"
    result = video.probe(output)
    assert (result.width, result.height, result.codec) == (360, 640, "h264")
    assert result.duration == pytest.approx(info.duration, abs=0.1)
    assert result.audio_codecs == ["aac"]
    assert progress and progress[-1] == 1.0


def test_burn_can_be_cancelled(clip, tmp_path):
    import threading

    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    cancel = threading.Event()
    cancel.set()
    output = work / "sortie.mp4"
    with pytest.raises(video.RenderCancelled):
        video.burn(clip, output, work, [make_cue()], SubtitleStyle(), info, cancel_event=cancel)
    assert not output.exists()


def test_encoder_choice():
    base = dict(width=1080, height=1920, duration=1, fps=30, audio_codecs=["aac"], extension=".mov")
    prores = video.VideoInfo(codec="prores", pix_fmt="yuv422p10le", **base)
    assert video.output_extension(prores) == ".mov" and "prores_ks" in video.video_args(prores)
    hdr = video.VideoInfo(codec="hevc", pix_fmt="yuv420p10le", **{**base, "extension": ".mp4"})
    assert "libx265" in video.video_args(hdr) and video.output_extension(hdr) == ".mp4"
    normal = video.VideoInfo(codec="h264", pix_fmt="yuv420p", **{**base, "extension": ".mkv"})
    assert "libx264" in video.video_args(normal) and video.output_extension(normal) == ".mp4"
    assert video.audio_args(normal, ".mp4") == ["-c:a", "copy"]
    opus = video.VideoInfo(codec="vp9", pix_fmt="yuv420p", **{**base, "audio_codecs": ["opus"]})
    assert video.audio_args(opus, ".mp4")[:2] == ["-c:a", "aac"]
    pcm = video.VideoInfo(codec="h264", pix_fmt="yuv420p", **{**base, "audio_codecs": ["pcm_s16le"]})
    assert video.audio_args(pcm, ".mov") == ["-c:a", "copy"]
    # Une vidéo H.265 8 bits reste en H.265 (deux fois plus compact que le H.264).
    hevc = video.VideoInfo(codec="hevc", pix_fmt="yuv420p", **{**base, "extension": ".mp4"})
    args = video.video_args(hevc)
    assert "libx265" in args and args[args.index("-pix_fmt") + 1] == "yuv420p"


def test_bitrate_never_exceeds_the_original():
    """La vidéo créée ne pèse pas plus lourd que l'original (4K 60 i/s en
    H.265 à 32 Mbit/s devenait du H.264 à 86 Mbit/s)."""
    base = dict(width=2160, height=3840, duration=60, fps=60, audio_codecs=["aac"], extension=".mp4")
    hevc = video.VideoInfo(codec="hevc", pix_fmt="yuv420p", **base)
    assert video.bitrate_cap(hevc, 32000) == 32000
    args = video.video_args(hevc, None, video.bitrate_cap(hevc, 32000))
    assert args[args.index("-maxrate") + 1] == "32000k" and args[args.index("-bufsize") + 1] == "64000k"
    # Réencodé en H.264, un format plus compact a droit au double.
    vp9 = video.VideoInfo(codec="vp9", pix_fmt="yuv420p", **base)
    assert video.output_codec(vp9) == "h264" and video.bitrate_cap(vp9, 32000) == 64000
    # Vidéo très compressée : un plancher garde des sous-titres nets.
    small = video.VideoInfo(codec="h264", pix_fmt="yuv420p", **{**base, "width": 1080, "height": 1920, "fps": 30})
    assert video.bitrate_cap(small, 500) == int(1080 * 1920 * 30 * 0.04 / 1000)
    # Débit inconnu, ou ProRes : pas de plafond.
    assert video.bitrate_cap(hevc, 0) == 0 and "-maxrate" not in video.video_args(hevc)
    prores = video.VideoInfo(codec="prores", pix_fmt="yuv422p10le", **{**base, "extension": ".mov"})
    assert video.bitrate_cap(prores, 200000) == 0


def test_source_bitrate_is_measured(clip):
    info = video.probe(clip)
    assert video.source_bitrate(clip, info) > 0
    assert video.source_bitrate(clip.with_name("absent.mp4"), info) == 0


def test_ffmpeg_is_available():
    assert shutil.which(video.ffmpeg_exe()) or Path(video.ffmpeg_exe()).exists()


# --------------------------------------------------------------------------
# Mots en couleur à la main, carte graphique
# --------------------------------------------------------------------------


def test_cues_from_json_keeps_word_numbers_and_colours():
    cues = cues_from_json([{"start": 0, "end": 1, "text": "a b", "words": [
        {"id": 4, "start": 0, "end": 0.5, "text": "a", "color": "#ff0000"},
        {"id": "x", "start": 0.5, "end": 1, "text": "b", "color": "rouge"}]}], 10)
    assert [(w.id, w.color) for w in cues[0].words] == [(4, "#FF0000"), (-1, "")]
    words = cue_to_json(cues[0])["words"]
    assert words[0] == {"id": 4, "start": 0.0, "end": 0.5, "text": "a", "color": "#FF0000"}
    assert "color" not in words[1]


def test_hand_coloured_word_keeps_its_colour_even_when_spoken():
    style = SubtitleStyle(highlight="color", highlight_color="#FFE14D", animation="none")
    cue = make_cue()
    cue.words[1].color = "#FF0000"
    lines = dialogues(build_ass([cue], style, 1080, 1920))
    assert all("\\1c&H000000FF" in line for line in lines)  # « À » en rouge à chaque moment
    assert lines[0].count("&H004DE1FF") == 1  # « BONJOUR » prononcé : en jaune
    assert "&H004DE1FF" not in lines[1]  # « À » prononcé : le rouge choisi à la main gagne
    assert lines[2].count("&H004DE1FF") == 1  # « TOUS » prononcé : en jaune
    # Avec le surligneur aussi, le mot redessiné au-dessus garde sa couleur.
    boxed = dialogues(build_ass([cue], SubtitleStyle(highlight="box", animation="none"), 1080, 1920))
    assert all("&H000000FF" in line for line in boxed if "\\p1" not in line)


def test_exact_frame_shows_a_hand_coloured_word(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(highlight="none", color="#FFFFFF", animation="none", position=0.5, size=0.12)
    cue = Cue(0.2, 1.8, "ah oh", [CueWord(0.2, 0.9, "ah"), CueWord(1.0, 1.8, "oh", color="#FF0000")])
    work = tmp_path / "travail"
    work.mkdir()
    image = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 0.5))
    middle = image[image.shape[0] // 2 - 25: image.shape[0] // 2 + 25]
    red = (middle[..., 0] > 180) & (middle[..., 1] < 80) & (middle[..., 2] < 80)
    white = (middle > 200).all(axis=-1)
    assert red.any() and white.any()
    assert np.where(red.any(axis=0))[0].mean() > np.where(white.any(axis=0))[0].mean()  # « OH » rouge, après « AH »


def test_hardware_encoder_args_and_detection():
    base = dict(width=1920, height=1080, duration=1, fps=30, audio_codecs=["aac"], extension=".mp4")
    normal = video.VideoInfo(codec="h264", pix_fmt="yuv420p", **base)
    assert "h264_nvenc" in video.video_args(normal, "nvenc")
    assert "h264_videotoolbox" in video.video_args(normal, "videotoolbox")
    assert "-b:v" in video.video_args(normal, "videotoolbox_bitrate") and "libx264" in video.video_args(normal, "inconnu")
    assert "libx264" in video.video_args(normal, None)
    hdr = video.VideoInfo(codec="hevc", pix_fmt="yuv420p10le", **base)
    assert "libx265" in video.video_args(hdr, "nvenc")  # 10 bits : toujours le processeur
    prores = video.VideoInfo(codec="prores", pix_fmt="yuv422p10le", **{**base, "extension": ".mov"})
    assert "prores_ks" in video.video_args(prores, "nvenc")
    assert video._generous_bitrate(normal) == 12441
    assert video.hardware_name("nvenc") == "NVIDIA (NVENC)" and video.hardware_name(None) == ""
    for profile, encoder in video.HARDWARE_ENCODERS.items():
        assert encoder.args(normal, False, 0)[1] == encoder.codec
        assert encoder.args(normal, True, 0)[1] == encoder.hevc_codec
        capped = encoder.args(normal, True, 30000)
        assert "-maxrate" in capped and capped[capped.index("-maxrate") + 1] == "30000k"
    # Vidéo H.265 8 bits : la carte graphique crée aussi du H.265.
    hevc = video.VideoInfo(codec="hevc", pix_fmt="yuv420p", **base)
    assert "hevc_nvenc" in video.video_args(hevc, "nvenc") and "hvc1" in video.video_args(hevc, "nvenc")
    # Détection par essai réel : sans carte graphique, rien ; le résultat est gardé.
    video._hardware_result.clear()
    found = video.hardware_encoder("linux")
    assert found is None or found in video.HARDWARE_ENCODERS
    assert video.hardware_encoder() == found
    video._hardware_result.clear()


def test_render_falls_back_to_the_processor_when_the_graphics_card_fails(clip, tmp_path, monkeypatch):
    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    # Un « encodeur » absent de FFmpeg : l'essai échoue, le processeur prend le relais.
    monkeypatch.setitem(video.HARDWARE_ENCODERS, "fantome",
                        video.HardwareEncoder("h264_fantome", "hevc_fantome", "Fantôme",
                                              lambda i, hevc, cap: ["-c:v", "h264_fantome"]))
    render = video.Render(work / "sortie.mp4")
    render.start(clip, work, [make_cue(0.2)], SubtitleStyle(), info, hardware="fantome")
    for _ in range(900):
        if render.status in ("termine", "erreur", "annule"):
            break
        time.sleep(0.1)
    assert render.status == "termine", render.error
    assert render.hardware_used is False and "processeur" in render.note
    assert render.to_dict()["note"] == render.note and render.to_dict()["hardware_used"] is False
    assert video.probe(render.output_path).codec == "h264"


# --------------------------------------------------------------------------
# Sous-titres sur plusieurs lignes
# --------------------------------------------------------------------------

from autotranscript.subtitles import cue_lines, line_width, wrap_words  # noqa: E402


def wide_cue(text="bonjour tout le monde comment allez vous"):
    words = text.split()
    return Cue(0.0, 3.0, text, [CueWord(i * 0.4, i * 0.4 + 0.3, w) for i, w in enumerate(words)])


def test_max_lines_is_kept_in_bounds():
    assert SubtitleStyle().max_lines == 2
    assert SubtitleStyle.from_dict({"max_lines": 9}).max_lines == 3
    assert SubtitleStyle.from_dict({"max_lines": 0}).max_lines == 1
    assert SubtitleStyle.from_dict({"max_lines": "2"}).max_lines == 2
    assert SubtitleStyle.from_dict({}).max_lines == 2  # réglage absent (ancien historique)


def test_long_text_goes_on_two_lines_before_being_made_smaller():
    cue = wide_cue()
    one = SubtitleStyle(size=0.05, max_lines=1, highlight="none")
    two = SubtitleStyle(size=0.05, max_lines=2, highlight="none")
    assert len(cue_lines(cue, one)) == 1 and cue_size(cue, one) < 0.05  # une ligne, réduite
    lines = cue_lines(cue, two)
    assert len(lines) == 2 and cue_size(cue, two) == 0.05  # deux lignes, taille normale
    assert [w for line in lines for w in line] == [w.upper() for w in cue.text.split()]
    assert all(line_width(line, two) <= two.usable_width / two.size for line in lines)
    short = Cue(0, 1, "oui", [CueWord(0, 1, "oui")])
    assert cue_lines(short, two) == [["OUI"]]  # un texte court reste sur une ligne


def test_lines_are_the_most_balanced_possible():
    style = SubtitleStyle(size=0.1, max_lines=2, highlight="scale")
    words = "UN DEUX TROIS QUATRE CINQ SIX SEPT".split()
    lines = wrap_words(words, style)
    assert len(lines) == 2
    widest = max(line_width(line, style) for line in lines)
    for k in range(1, len(words)):  # aucune autre coupure ne donne une ligne la plus large plus étroite
        assert max(line_width(words[:k], style), line_width(words[k:], style)) >= widest - 1e-9


def test_three_lines_then_smaller():
    three = SubtitleStyle(size=0.045, max_lines=3, highlight="none")
    two = SubtitleStyle(size=0.045, max_lines=2, highlight="none")
    cue = wide_cue("il était une fois dans un pays très lointain une petite maison")
    assert len(cue_lines(cue, three)) == 3 and cue_size(cue, three) == 0.045  # trois lignes suffisent
    assert len(cue_lines(cue, two)) == 2 and cue_size(cue, two) < 0.045  # deux lignes : texte réduit


def test_ass_file_breaks_the_lines():
    style = SubtitleStyle(size=0.1, max_lines=2, highlight="color", animation="none")
    cue = wide_cue()
    first, second = cue_lines(cue, style)
    line = dialogues(build_ass([cue], style, 1080, 1920))[0]
    text = line.split(",,", 1)[1]
    assert text.count("\\N") == 1
    before, after = text.split("\\N")
    assert before.endswith(first[-1]) and after.split("{")[1].split("}")[1].startswith(second[0])
    assert not before.endswith(" ")  # pas d'espace avant le retour à la ligne : la ligne reste centrée
    # Le surligneur suit la ligne du mot : plus bas pour un mot de la deuxième ligne.
    em = cue_size(cue, style) * 1080
    top_first = word_box([first, second], 0, style, em, 540, 960)[1]
    top_second = word_box([first, second], len(first), style, em, 540, 960)[1]
    assert top_second - top_first == pytest.approx(em * all_fonts()[style.font].line_height, abs=0.01)
    # Sur une seule ligne, le surligneur est au même endroit qu'avant.
    one = SubtitleStyle(size=0.1, max_lines=1, highlight="box")
    assert word_box(["AH", "OH"], 1, one, 100, 500, 500) == word_box([["AH", "OH"]], 1, one, 100, 500, 500)


def test_cutting_keeps_more_words_together_when_two_lines_are_allowed():
    words = [Word(i * 0.3, i * 0.3 + 0.25, w) for i in range(12) for w in ["magnifique"]][:12]
    for i, word in enumerate(words):
        word.start, word.end = i * 0.3, i * 0.3 + 0.25
    transcript = Transcript("v.mp4", "fr", 4, "Test", words)
    style = SubtitleStyle(size=0.1, max_lines=2)
    options = ExportOptions(words_per_subtitle=6)
    one_line = build_cues(transcript, options, measure_for(style), max_text_width(style), 1)
    two_lines = build_cues(transcript, options, measure_for(style), max_text_width(style), 2)
    assert max(len(c.words) for c in two_lines) > max(len(c.words) for c in one_line)
    for cue in two_lines:  # chaque sous-titre tient sur deux lignes sans être réduit
        assert len(cue_lines(cue, style)) <= 2 and cue_size(cue, style) == style.size


def test_two_lines_are_drawn_one_under_the_other(clip, tmp_path):
    info = video.probe(clip)
    style = SubtitleStyle(highlight="none", color="#FFFFFF", outline=0.0, animation="none",
                          position=0.5, size=0.11, max_lines=2)
    cue = wide_cue("ah oh ah oh ah oh ah oh")
    assert len(cue_lines(cue, style)) == 2
    work = tmp_path / "travail"
    work.mkdir()
    image = decode_jpeg(video.render_frame(clip, work, [cue], style, info, 1.0))
    white_rows = np.where((image > 200).all(axis=-1).any(axis=1))[0]
    gaps = np.where(np.diff(white_rows) > 3)[0]
    assert len(gaps) == 1, "deux bandes de texte attendues"
    first, second = white_rows[:gaps[0] + 1], white_rows[gaps[0] + 1:]
    centre = image.shape[0] / 2
    assert first.mean() < centre < second.mean()  # une ligne au-dessus du centre, une en dessous
    assert abs((centre - first.mean()) - (second.mean() - centre)) < 6  # à la même distance
    em = cue_size(cue, style) * 360
    assert second.mean() - first.mean() == pytest.approx(em * all_fonts()[style.font].line_height, abs=4)


def test_cutting_accounts_for_the_enlarged_spoken_word():
    from autotranscript.subtitles import highlight_extra

    words = [Word(i * 0.3, i * 0.3 + 0.25, w) for i, w in enumerate("la transcription automatique des vidéos".split())]
    transcript = Transcript("v.mp4", "fr", 2, "Test", words)
    style = SubtitleStyle(size=0.07, max_lines=2, highlight="scale")
    assert highlight_extra(style) == pytest.approx(0.15) and highlight_extra(SubtitleStyle(highlight="color")) == 0
    limit = style.usable_width / style.size
    assert all(line_width([w.text.upper()], style) <= limit for w in words)  # chaque mot tient seul sur une ligne
    cues = build_cues(transcript, ExportOptions(words_per_subtitle=5), measure_for(style), max_text_width(style),
                      style.max_lines, highlight_extra(style))
    assert len(cues) == 2 and all(len(c.words) > 1 for c in cues)
    for cue in cues:  # un sous-titre découpé par l'application n'a jamais besoin d'être réduit
        assert cue_size(cue, style) == pytest.approx(style.size)
    # Sans tenir compte du mot agrandi, le découpage serait plus gourmand, et le texte réduit.
    greedy = build_cues(transcript, ExportOptions(words_per_subtitle=5), measure_for(style), max_text_width(style),
                        style.max_lines, 0.0)
    assert any(cue_size(c, style) < style.size for c in greedy) or len(greedy) == len(cues)
