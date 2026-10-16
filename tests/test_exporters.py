import io
import zipfile

from autotranscript.exporters import ExportOptions, build_cues, clean_subtitle_text, export, srt_time
from autotranscript.transcript import Transcript, Word, assign_speakers, clean_words


def make_words(text, start=0.0, step=0.4, speaker=None, segment=0):
    words = []
    for i, token in enumerate(text.split()):
        words.append(Word(start + i * step, start + i * step + step * 0.9, token, segment, speaker))
    return words


def make_transcript(words, has_speakers=False):
    return Transcript("Mon interview.mp4", "fr", words[-1].end if words else 0, "Test", words, has_speakers)


def test_clean_words_attaches_punctuation():
    raw = [
        (0.0, 0.3, " Bonjour", 0),
        (0.3, 0.4, " !", 0),
        (0.5, 0.6, " «", 0),
        (0.6, 0.9, " Salut", 0),
        (0.9, 1.0, ",", 0),
        (1.0, 1.2, " ça", 0),
        (1.2, 1.4, " va", 0),
        (1.4, 1.5, " ?", 0),
        (1.5, 1.6, " »", 0),
    ]
    words = clean_words(raw)
    assert [w.text for w in words] == ["Bonjour !", "« Salut,", "ça", "va ? »"]


def test_srt_respects_words_per_subtitle_and_balances():
    words = make_words("un deux trois quatre. cinq six sept huit neuf dix.")
    cues = build_cues(make_transcript(words), ExportOptions(format="srt", words_per_subtitle=3))
    # « un deux trois quatre. » (4 mots) → 2 + 2 ; la phrase de 6 mots → 3 + 3
    assert [c.text for c in cues] == ["un deux", "trois quatre.", "cinq six sept", "huit neuf dix."]
    for previous, current in zip(cues, cues[1:]):
        assert previous.end <= current.start
        assert previous.start < previous.end


def test_srt_never_mixes_two_speakers():
    words = make_words("bonjour à vous", speaker=0) + make_words("merci beaucoup", start=1.2, speaker=1)
    cues = build_cues(make_transcript(words, True), ExportOptions(format="srt", words_per_subtitle=5))
    assert [c.text for c in cues] == ["bonjour à vous", "merci beaucoup"]


def test_subtitle_text_cleaning():
    assert clean_subtitle_text("Bonjour, ça coûte 3,5 euros.", True, True) == "BONJOUR ÇA COÛTE 3,5 EUROS"
    assert clean_subtitle_text("« Vraiment ? »", False, True) == "Vraiment ?"


def test_srt_file_format():
    words = make_words("bonjour tout le monde")
    exported = export(make_transcript(words), ExportOptions(format="srt", words_per_subtitle=2))
    text = exported.content.decode("utf-8")
    assert exported.filename == "Mon interview.srt"
    assert text.startswith("1\n00:00:00,000 --> ")
    assert "\n\n2\n" in text
    assert srt_time(3725.5) == "01:02:05,500"


def test_dialogue_and_renaming():
    words = make_words("Bonjour Marie.", speaker=0) + make_words("Salut Paul.", start=2.0, speaker=1)
    transcript = make_transcript(words, True)
    options = ExportOptions(format="dialogue", show_timestamps=True, names={0: "Paul"})
    text = export(transcript, options).content.decode("utf-8")
    assert text == "[00:00:00] Paul : Bonjour Marie.\n\n[00:00:02] Personne 2 : Salut Paul.\n"

    # Même nom pour les deux : les répliques sont fusionnées.
    options = ExportOptions(format="dialogue", names={0: "Paul", 1: "Paul"})
    text = export(transcript, options).content.decode("utf-8")
    assert text == "Paul : Bonjour Marie. Salut Paul.\n"


def test_plain_text_without_names():
    words = make_words("Bonjour Marie.", speaker=0) + make_words("Salut Paul.", start=2.0, speaker=1)
    text = export(make_transcript(words, True), ExportOptions(format="texte", show_speakers=False))
    assert text.content.decode("utf-8") == "Bonjour Marie.\n\nSalut Paul.\n"


def test_word_document_is_valid():
    words = make_words("Bonjour Marie.", speaker=0) + make_words("Salut Paul.", start=2.0, speaker=1)
    exported = export(make_transcript(words, True), ExportOptions(format="word", show_timestamps=True))
    assert exported.filename == "Mon interview.docx"
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "Personne 1" in xml and "Salut Paul." in xml


def test_assign_speakers_smooths_short_flips():
    words = make_words("Alors comment allez vous aujourd'hui ?", step=0.4)
    # La séparation des voix se trompe sur un court instant au milieu de la phrase.
    turns = [(0.0, 0.8, 5), (0.8, 1.1, 7), (1.1, 2.4, 5)]
    assign_speakers(words, turns)
    assert {w.speaker for w in words} == {0}


def test_assign_speakers_numbers_by_first_appearance():
    words = make_words("Bonjour.", speaker=None) + make_words("Salut.", start=2.0)
    assign_speakers(words, [(0.0, 1.0, 3), (1.9, 3.0, 1)])
    assert [w.speaker for w in words] == [0, 1]
