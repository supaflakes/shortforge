"""Tests des sous-titres incrustés : style, fichier .ass, et rendu réel avec FFmpeg."""

import shutil
import subprocess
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
    cues_from_json,
    max_text_width,
    measure_for,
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
        {"start": 2, "end": 5, "text": "deux", "words": [{"start": 2, "end": 3, "text": " deux "}]},
        {"start": 0, "end": 3, "text": "un mot"},
        {"start": 4, "end": 4, "text": "vide"},
        {"start": 6, "end": 7, "text": "   "},
    ], duration=10)
    assert [c.text for c in cues] == ["un mot", "deux"]
    assert cues[0].end == 2  # plus de chevauchement
    assert [w.text for w in cues[0].words] == ["un", "mot"]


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


def test_ffmpeg_is_available():
    assert shutil.which(video.ffmpeg_exe()) or Path(video.ffmpeg_exe()).exists()
