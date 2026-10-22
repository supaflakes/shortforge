import io
import zipfile

from autotranscript.exporters import ExportOptions, build_cues, clean_subtitle_text, export, srt_time
from autotranscript.transcript import Transcript, Word, assign_speakers, clean_words, fit_words_to_speech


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


def test_pause_hidden_by_whisper_splits_subtitle():
    # « fin » est suivi de 2 secondes de silence, mais Whisper a étiré le mot
    # jusqu'à 12,0 s : sans correction, « fin on continue » formait un seul sous-titre.
    words = [
        Word(9.2, 9.5, "c'est"), Word(9.5, 9.7, "la"), Word(9.7, 9.9, "vraie"),
        Word(9.9, 12.0, "fin"), Word(12.05, 12.4, "on"), Word(12.4, 12.9, "continue"),
    ]
    regions = [(9.1, 10.2), (12.35, 13.0)]  # moments où l'on parle vraiment
    fit_words_to_speech(words, regions)
    assert (words[3].start, words[3].end) == (9.9, 10.2)
    assert words[4].start == 12.35

    transcript = make_transcript(words)
    transcript.speech_regions = regions
    cues = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=3))
    # « c'est | la vraie fin » : un sous-titre ne finit pas par « la ».
    assert [c.text for c in cues] == ["c'est", "la vraie fin", "on continue"]
    # Le sous-titre « la vraie fin » disparaît pendant la pause.
    assert cues[1].end < 11 and cues[2].start >= 12.35


def test_pause_duration_setting():
    words = make_words("un deux trois", step=0.3) + make_words("quatre cinq six", start=1.6, step=0.3)
    transcript = make_transcript(words)
    transcript.speech_regions = [(0.0, 0.9), (1.6, 2.5)]  # 0,7 s de silence
    short = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=6, pause_split=0.5))
    long = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=6, pause_split=1.0))
    assert [c.text for c in short] == ["un deux trois", "quatre cinq six"]
    assert [c.text for c in long] == ["un deux trois quatre cinq six"]


def test_short_gap_inside_speech_is_not_a_pause():
    # Écart entre deux mots dans les horaires de Whisper, mais la personne parle
    # sans s'arrêter : pas de coupure.
    words = [Word(0.0, 0.4, "bonjour"), Word(1.0, 1.4, "Marie")]
    transcript = make_transcript(words)
    transcript.speech_regions = [(0.0, 1.5)]
    cues = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=3))
    assert [c.text for c in cues] == ["bonjour Marie"]


def test_stretched_word_touching_next_speech_is_trimmed():
    # 0,6 s de silence après « débuté », mais le mot est étiré jusqu'à 16,15 s
    # et touche (de 0,05 s) la parole suivante.
    words = [Word(15.1, 16.15, "débuté"), Word(16.17, 16.5, "Oui")]
    regions = [(11.5, 15.5), (16.1, 21.3)]
    fit_words_to_speech(words, regions)
    assert (words[0].start, words[0].end) == (15.1, 15.5)
    transcript = make_transcript(words)
    transcript.speech_regions = regions
    cues = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=3))
    assert [c.text for c in cues] == ["débuté", "Oui"]


def test_first_word_of_whisper_passage_belongs_after_the_pause():
    # 0,8 s de silence entre « semaines » et « pour » : Whisper commence un
    # nouveau passage à « Pour » et étire le mot en arrière jusqu'à 15,12 s.
    # Il recouvre un peu plus la parole d'avant, mais il est dit après.
    words = [
        Word(14.72, 15.12, "semaines", segment=3), Word(15.12, 16.18, "Pour", segment=4),
        Word(16.18, 16.54, "réussir", segment=4),
    ]
    regions = [(11.15, 15.25), (16.08, 19.99)]
    fit_words_to_speech(words, regions)
    assert (words[1].start, words[1].end) == (16.08, 16.18)
    transcript = make_transcript(words)
    transcript.speech_regions = regions
    cues = build_cues(transcript, ExportOptions(format="srt", words_per_subtitle=3, pause_split=0.3))
    assert [c.text for c in cues] == ["semaines", "Pour réussir"]


def test_character_limit_keeps_long_words_apart():
    words = make_words("pour les faits anticonstitutionnellement anticonstitutionnellement")
    cues = build_cues(make_transcript(words), ExportOptions(format="srt", words_per_subtitle=3, max_chars=20))
    assert [c.text for c in cues] == [
        "pour les faits", "anticonstitutionnellement", "anticonstitutionnellement",
    ]


def test_character_limit_is_respected_and_balanced():
    words = make_words("aujourd'hui nous allons parler de montage vidéo sur ordinateur")
    options = ExportOptions(format="srt", words_per_subtitle=4, max_chars=16)
    cues = build_cues(make_transcript(words), options)
    assert all(len(c.text) <= 16 for c in cues)
    assert all(len(c.text.split()) <= 4 for c in cues)
    # 61 caractères : il faut au moins 4 sous-titres de 16 caractères maximum.
    assert len(cues) == 4


def test_character_limit_counts_displayed_text():
    # « Bonjour, » compte 7 caractères une fois la ponctuation retirée.
    words = make_words("Bonjour, Marie.")
    without = ExportOptions(format="srt", words_per_subtitle=3, max_chars=13, remove_punctuation=True)
    with_punct = ExportOptions(format="srt", words_per_subtitle=3, max_chars=13)
    assert [c.text for c in build_cues(make_transcript(words), without)] == ["Bonjour Marie"]
    assert [c.text for c in build_cues(make_transcript(words), with_punct)] == ["Bonjour,", "Marie."]


def test_words_cut_by_whisper_are_glued_back():
    # Whisper coupe les mots à l'apostrophe et au trait d'union.
    raw = [
        (0.0, 0.2, " Il", 0), (0.2, 0.3, " s", 0), (0.3, 0.5, "'est", 0), (0.5, 1.0, " concentré", 0),
        (1.0, 1.3, " aujourd", 0), (1.3, 1.5, "'hui", 0), (1.6, 1.8, " peut", 0), (1.8, 2.0, "-être", 0),
        (2.0, 2.1, " l", 0), (2.1, 2.5, "'école", 0), (2.5, 2.6, " J", 0), (2.6, 2.8, "’ai", 0),
    ]
    words = clean_words(raw)
    assert [w.text for w in words] == ["Il", "s'est", "concentré", "aujourd'hui", "peut-être", "l'école", "J’ai"]
    assert (words[1].start, words[1].end) == (0.2, 0.5)


def test_subtitle_avoids_ending_with_a_small_word():
    words = make_words("il parle de la maison")
    cues = build_cues(make_transcript(words), ExportOptions(format="srt", words_per_subtitle=3))
    # Sans cette règle : « il parle de | la maison » (longueurs plus régulières).
    assert [c.text for c in cues] == ["il parle", "de la maison"]
    english = make_transcript(make_words("we love the big house"))
    english.language = "en"
    cues = build_cues(english, ExportOptions(format="srt", words_per_subtitle=3))
    assert [c.text for c in cues] == ["we love", "the big house"]


def test_exports_follow_the_interface_language():
    words = make_words("Hello there. Nice to meet you.", speaker=0) + make_words("Same here.", start=5.0, speaker=1)
    transcript = make_transcript(words, has_speakers=True)
    transcript.language, transcript.translated_from = "en", "fr"
    text = export(transcript, ExportOptions(format="dialogue", names={1: "Marie"}, language="en")).content.decode()
    assert text == "Speaker 1: Hello there. Nice to meet you.\n\nMarie: Same here.\n"
    text = export(transcript, ExportOptions(format="dialogue", language="fr")).content.decode()
    assert text.startswith("Personne 1 : Hello")
    document = export(transcript, ExportOptions(format="word", language="en")).content
    xml = zipfile.ZipFile(io.BytesIO(document)).read("word/document.xml").decode()
    assert "Language: French → English" in xml and "Speakers: Speaker 1, Speaker 2" in xml
    document = export(transcript, ExportOptions(format="word")).content
    xml = zipfile.ZipFile(io.BytesIO(document)).read("word/document.xml").decode()
    assert "Langue : français → anglais" in xml
