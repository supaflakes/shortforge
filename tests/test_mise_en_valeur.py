"""Tests des nouveautés des sous-titres : mots-clés agrandis, emojis, styles
enregistrés, coupe des blancs et format vertical."""

import subprocess
from pathlib import Path

import av
import numpy as np
import pytest
from starlette.testclient import TestClient

from autotranscript import cuts, emojis, keywords, server, subtitles, video
from autotranscript.exporters import Cue, CueWord
from autotranscript.subtitles import (
    EMPHASIS_SCALE,
    SubtitleStyle,
    build_ass,
    cue_lines,
    cue_size,
    cue_to_json,
    cues_from_json,
    line_width,
    word_box,
)
from autotranscript.transcript import Transcript, Word

HEADERS = {"X-Auto-Transcript": "1"}


def cue_of(text, start=0.0, step=0.4, **extra):
    words = [CueWord(start + i * step, start + i * step + step * 0.8, w) for i, w in enumerate(text.split())]
    return Cue(start, start + len(words) * step, text, words, **extra)


# --------------------------------------------------------------------------
# Mots-clés agrandis
# --------------------------------------------------------------------------


def test_big_words_and_emoji_are_kept_with_the_subtitles():
    data = cue_to_json(Cue(0, 1, "un mot", [CueWord(0, 0.5, "un"), CueWord(0.5, 1, "mot", color="#FF0000", big=True)],
                           emoji="1f525"))
    assert data["words"][1]["big"] is True and "big" not in data["words"][0] and data["emoji"] == "1f525"
    back = cues_from_json([data], 2.0)[0]
    assert back.words[1].big and not back.words[0].big and back.emoji == "1f525"
    # Emoji inconnu, « big » qui n'est pas un booléen : ignorés.
    data.update(emoji="../../secret", words=[{**data["words"][1], "big": "oui"}])
    back = cues_from_json([data], 2.0)[0]
    assert back.emoji == "" and back.words[0].big is False


def test_a_big_word_takes_more_room_and_is_enlarged_in_the_ass_file():
    style = SubtitleStyle(highlight="none", animation="none", uppercase=True)
    plain = cue_of("un exemple")
    big = cue_of("un exemple")
    big.words[1].big = True
    width_plain = line_width(["UN", "EXEMPLE"], style)
    width_big = line_width(["UN", "EXEMPLE"], style, [1.0, EMPHASIS_SCALE])
    assert width_big > width_plain
    assert cue_size(big, style) <= cue_size(plain, style)
    scale = f"\\fscx{EMPHASIS_SCALE * 100:g}"
    text = [line for line in build_ass([big], style, 1080, 1920).splitlines() if line.startswith("Dialogue:")][0]
    assert text.count(scale) == 1 and text.index(scale) > text.index("UN")


def test_a_long_line_with_a_big_word_goes_on_two_lines_sooner():
    style = SubtitleStyle(size=0.1, max_lines=2, highlight="none")
    cue = cue_of("le petit chat")
    assert len(cue_lines(cue, style)) == 1
    for w in cue.words:
        w.big = True
    assert len(cue_lines(cue, style)) == 2


def test_highlighter_follows_the_bigger_word():
    style = SubtitleStyle(highlight="box", size=0.1)
    words = ["AH", "OH", "OUI"]
    normal = word_box(words, 2, style, 50, 180, 320)
    bigger = word_box(words, 2, style, 50, 180, 320, [1.0, EMPHASIS_SCALE, 1.0])
    assert bigger[0] > normal[0]  # « OUI » est poussé à droite par « OH » agrandi
    after = word_box(words, 1, style, 50, 180, 320, [1.0, EMPHASIS_SCALE, 1.0])
    assert after[2] - after[0] > normal[2] - normal[0] - 1 and after[1] < word_box(words, 1, style, 50, 180, 320)[1]


def test_keywords_prefer_numbers_names_and_long_words():
    cues = [cue_of("Voici mes 3 astuces"), cue_of("pour réussir sur Instagram"),
            cue_of("vraiment beaucoup"), cue_of("une transformation incroyable"), cue_of("déjà en couleur")]
    cues[4].words[0].color = "#FF0000"
    found = dict(keywords.suggest(cues))
    assert found[0] == 2  # « 3 »
    assert found[1] == 3  # « Instagram » (nom propre)
    assert 2 not in found  # mots courants
    assert found[3] == 1  # « transformation » (mot long)
    assert 4 not in found  # déjà un mot mis en valeur
    # Un mot du lexique passe avant un mot long ; un début de phrase n'est pas un nom propre.
    cues = [cue_of("parlons de Kiabi aujourd'hui transformation."), cue_of("Ensuite on mange")]
    found = dict(keywords.suggest(cues, ["kiabi"], {}))
    assert found[0] == 2 and 1 not in found


# --------------------------------------------------------------------------
# Emojis
# --------------------------------------------------------------------------


def test_emoji_catalog_images_exist():
    catalog = emojis.catalog()
    assert len(catalog) >= 50
    for emoji in catalog:
        assert emojis.image_path(emoji["code"]).exists() and emoji["char"] and emoji["mots"]
    assert (emojis.EMOJIS_DIR / "LICENCE-Twemoji.txt").exists()


def test_emoji_for_words():
    assert emojis.emoji_for(["gagner", "de", "l'argent"]) == "1f4b0"
    assert emojis.emoji_for(["MERCI", "à", "tous"]) == "1f64f"
    assert emojis.emoji_for(["les", "idées"]) == "1f4a1"  # pluriel
    assert emojis.emoji_for(["rien", "de", "spécial"]) == ""


def test_suggested_emojis_are_not_too_close():
    cues = [cue_of("merci beaucoup"), cue_of("vraiment merci"), cue_of("une idée"), cue_of("et rien"),
            cue_of("encore une idée"), cue_of("attention danger", emoji="1f525")]
    found = emojis.suggest(cues)
    assert found == [(0, "1f64f"), (4, "1f4a1")]


def test_emoji_is_placed_above_the_text_or_below_at_the_top():
    style = SubtitleStyle(position=0.3)
    cue = cue_of("bonjour", emoji="1f525")
    x, y, size = emojis.emoji_box(cue, style, 1080, 1920)
    assert x + size / 2 == pytest.approx(540, abs=1) and y + size < 1920 * 0.7
    high = SubtitleStyle(position=0.98)
    assert emojis.emoji_box(cue, high, 1080, 1920)[1] > 1920 * 0.02  # sous le texte
    assert emojis.placements([cue, cue_of("rien")], style, 1080, 1920)[0].code == "1f525"


# --------------------------------------------------------------------------
# Mes styles
# --------------------------------------------------------------------------


def test_saved_styles_are_kept_and_replaced_by_name():
    style, mine = subtitles.save_style({"name": " Ma  chaîne ", "style": {"font": "anton", "size": 5, "by_speaker": True}})
    assert style["name"] == "Ma chaîne" and style["style"]["font"] == "anton" and style["style"]["size"] == 0.3
    assert "by_speaker" not in style["style"] and "speaker_colors" not in style["style"]
    again, mine = subtitles.save_style({"name": "MA CHAÎNE", "style": {"font": "poppins"}})
    assert again["id"] == style["id"] and len(mine) == 1 and subtitles.load_styles()[0]["style"]["font"] == "poppins"
    with pytest.raises(ValueError):
        subtitles.save_style({"name": "  ", "style": {}})
    assert subtitles.delete_style(style["id"]) == []


# --------------------------------------------------------------------------
# Coupe des blancs et des hésitations
# --------------------------------------------------------------------------

WORDS = [Word(0.5, 1.0, "Bonjour"), Word(1.1, 1.4, "euh,"), Word(1.5, 2.0, "tout"), Word(4.0, 4.5, "le"),
         Word(4.6, 5.2, "monde.")]


def test_long_silences_and_fillers_are_removed():
    assert cuts.removed_spans(WORDS, 6.0) == []
    removed = cuts.removed_spans(WORDS, 6.0, silence=0.7, fillers=True)
    assert removed == [(1.1, 1.4), (2.12, 3.88), (5.32, 6.0)]
    assert cuts.kept_spans(removed, 6.0) == [(0.0, 1.1), (1.4, 2.12), (3.88, 5.32)]
    # Le début de la vidéo, s'il est trop long, est coupé jusqu'à la parole (moins la marge).
    late = [Word(2.0, 2.5, "Salut")]
    assert cuts.removed_spans(late, 3.0, silence=1.0) == [(0.0, 1.88)]
    assert cuts.removed_spans(WORDS, 6.0, fillers=True) == [(1.1, 1.4)]


def test_subtitles_follow_the_cuts():
    removed = cuts.removed_spans(WORDS, 6.0, silence=0.7, fillers=True)
    shift = cuts.TimeMap(removed)
    assert shift(0.8) == 0.8 and shift(1.2) == pytest.approx(1.1) and shift(4.0) == pytest.approx(4.0 - 0.3 - 1.76)
    cue = Cue(0.5, 2.0, "bonjour euh tout", [CueWord(0.5, 1.0, "bonjour"), CueWord(1.1, 1.4, "euh"),
                                             CueWord(1.5, 2.0, "tout")])
    only_filler = Cue(1.1, 1.4, "euh", [CueWord(1.1, 1.4, "euh")])
    result = cuts.remap_cues([cue, only_filler], removed)
    assert len(result) == 1 and result[0].text == "bonjour tout"
    assert result[0].words[1].start == pytest.approx(1.2)


def test_ffmpeg_expressions():
    kept = [(0.0, 1.1), (1.4, 2.12)]
    assert cuts.select_expression(kept).count("between(t,") == 2
    assert cuts.shift_expression(kept) == "PTS-(0.3000*gte(T,1.400))/TB"
    assert cuts.shift_expression([(0.0, 5.0)]) == "PTS"


# --------------------------------------------------------------------------
# Rendu réel : format vertical, coupes et emojis
# --------------------------------------------------------------------------


def make_landscape(path: Path, seconds=6.0) -> Path:
    subprocess.run([
        video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=0x404040:size=640x360:rate=25:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


def decode(data: bytes) -> np.ndarray:
    import io

    with av.open(io.BytesIO(data)) as container:
        return next(container.decode(video=0)).to_ndarray(format="rgb24")


def test_vertical_crop():
    info = video.VideoInfo(1920, 1080, 10, 30, "h264", "yuv420p", ["aac"], ".mp4")
    assert video.vertical_crop(info, 0.5) == (656, 0, 606, 1080)
    assert video.vertical_crop(info, 0) == (0, 0, 606, 1080)
    assert video.vertical_crop(info, 1) == (1314, 0, 606, 1080)
    portrait = video.VideoInfo(1080, 1920, 10, 30, "h264", "yuv420p", ["aac"], ".mp4")
    assert video.vertical_crop(portrait) is None


def test_burn_crops_cuts_and_draws_emojis(tmp_path):
    clip = make_landscape(tmp_path / "large.mp4")
    info = video.probe(clip)
    removed = tuple(cuts.removed_spans(WORDS, info.duration, silence=0.7, fillers=True))
    edit = video.Edit(video.vertical_crop(info, 0.5), removed)
    style = SubtitleStyle(position=0.5)
    cue = Cue(0.5, 2.0, "bonjour euh tout", [CueWord(0.5, 1.0, "bonjour"), CueWord(1.1, 1.4, "euh"),
                                             CueWord(1.5, 2.0, "tout", big=True)], emoji="1f525")
    work = tmp_path / "travail"
    output = work / "sortie.mp4"
    progress = []
    video.burn(clip, output, work, [cue], style, info, progress.append, edit=edit)
    result = video.probe(output)
    assert (result.width, result.height) == (202, 360)
    assert result.duration == pytest.approx(6.0 - cuts.removed_total(list(removed)), abs=0.15)
    assert result.audio_codecs == ["aac"] and progress[-1] == 1.0
    # L'emoji (orange) est posé au-dessus du texte, au centre.
    frame = subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-ss", "1.0", "-i", str(output),
                            "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"], capture_output=True).stdout
    image = decode(frame)
    orange = (image[..., 0] > 200) & (image[..., 1] > 80) & (image[..., 1] < 200) & (image[..., 2] < 80)
    rows, columns = np.where(orange)
    assert len(rows) > 20 and rows.mean() < 180 and abs(columns.mean() - 101) < 20


def test_exact_frame_with_crop_and_emoji(tmp_path):
    clip = make_landscape(tmp_path / "large.mp4", seconds=2.0)
    info = video.probe(clip)
    cue = Cue(0.0, 2.0, "salut", [CueWord(0.0, 2.0, "salut")], emoji="1f525")
    image = decode(video.render_frame(clip, tmp_path / "travail", [cue], SubtitleStyle(), info, 1.0,
                                      crop=video.vertical_crop(info)))
    assert image.shape[:2] == (360, 202)
    assert ((image[..., 0] > 200) & (image[..., 2] < 80)).sum() > 20  # l'emoji est là


# --------------------------------------------------------------------------
# Serveur
# --------------------------------------------------------------------------


@pytest.fixture
def client():
    with TestClient(server.app, base_url="http://127.0.0.1") as client:
        yield client


def test_server_endpoints(client, tmp_path):
    from autotranscript.jobs import Job, JobOptions

    clip = make_landscape(tmp_path / "large.mp4")
    job = Job("large.mp4", JobOptions(model_id="base"))
    job.transcript = Transcript("large.mp4", "fr", 6.0, "Test", WORDS)
    job.input_path = clip
    job.video = video.probe(clip)
    job.status = "termine"
    server.jobs._jobs[job.id] = job
    try:
        data = client.post(f"/api/jobs/{job.id}/cuts", json={"silence": 0.7, "fillers": True}, headers=HEADERS).json()
        assert data["removed"] == [[1.1, 1.4], [2.12, 3.88], [5.32, 6.0]] and data["removed_total"] == pytest.approx(2.74)
        assert client.post(f"/api/jobs/{job.id}/cuts", json={"silence": True}, headers=HEADERS).status_code == 400
        cues = [cue_to_json(c) for c in (cue_of("merci à tous", 0.5), cue_of("voici 3 idées", 3.0))]
        found = client.post(f"/api/jobs/{job.id}/suggest", json={"kind": "keywords", "cues": cues}, headers=HEADERS).json()
        assert found == {"keywords": [[1, 1]]}
        found = client.post(f"/api/jobs/{job.id}/suggest", json={"kind": "emojis", "cues": cues}, headers=HEADERS).json()
        assert found == {"emojis": [[0, "1f64f"]]}
        assert client.post(f"/api/jobs/{job.id}/suggest", json={"kind": "?"}, headers=HEADERS).status_code == 400
        fonts = client.get("/api/fonts", headers=HEADERS).json()
        assert fonts["emojis"][0]["code"] and fonts["constants"]["emphasis_scale"] == EMPHASIS_SCALE
    finally:
        server.jobs.discard(job)
    saved = client.post("/api/subtitle-styles", json={"name": "Test", "style": {"font": "anton"}}, headers=HEADERS).json()
    assert client.get("/api/subtitle-styles", headers=HEADERS).json()["mine"][0]["id"] == saved["style"]["id"]
    assert client.post("/api/subtitle-styles", json={"name": ""}, headers=HEADERS).status_code == 400
    assert client.delete(f"/api/subtitle-styles/{saved['style']['id']}", headers=HEADERS).json() == {"mine": []}
