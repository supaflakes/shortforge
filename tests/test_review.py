"""Tests de la relecture : mots à vérifier, corrections et lexique."""

import pytest

from autotranscript import review
from autotranscript.exporters import ExportOptions, build_cues
from autotranscript.transcript import Transcript, Word, clean_words


def make_transcript(text, low=(), probability=0.3, step=0.4):
    """Une transcription dont les mots aux positions `low` sont peu sûrs."""
    words = [
        Word(i * step, i * step + step * 0.9, token, probability=probability if i in low else 0.99)
        for i, token in enumerate(text.split())
    ]
    return Transcript("Ma vidéo.mp4", "fr", len(words) * step, "Test", words)


def doubts(transcript, lexicon=()):
    return [
        (" ".join(w.text for w in transcript.words[d.first:d.last]), d.reason, d.suggestion)
        for d in review.find_doubts(transcript.words, list(lexicon))
    ]


@pytest.fixture
def lexicon_file(tmp_path, monkeypatch):
    path = tmp_path / "lexique.json"
    monkeypatch.setattr(review, "lexicon_path", lambda: path)
    return path


def test_words_keep_whisper_confidence():
    raw = [(0.0, 0.3, " s", 0, 0.9), (0.3, 0.5, "'est", 0, 0.4), (0.5, 0.8, " bien", 0, 0.8),
           (0.8, 0.9, ".", 0, 0.1)]
    words = clean_words(raw)
    assert [w.text for w in words] == ["s'est", "bien."]
    assert [w.probability for w in words] == [0.4, 0.8]  # la ponctuation ne compte pas
    assert [w.probability for w in clean_words([(0, 1, " oui", 0)])] == [1.0]


def test_words_get_a_number_that_never_changes():
    transcript = make_transcript("un deux trois")
    assert [w.id for w in transcript.words] == [0, 1, 2]
    cues = build_cues(transcript, ExportOptions(words_per_subtitle=2))
    assert [w.id for c in cues for w in c.words] == [0, 1, 2]


def test_unsure_words_are_flagged():
    transcript = make_transcript("je suis allé au marché", low=[3])
    assert doubts(transcript) == [("au", "incertain", "au")]


def test_unsure_name_is_flagged_with_its_neighbours():
    # « Ali » est peu sûr : « Hotu », juste avant, fait partie du même nom.
    transcript = make_transcript("demain avec Hotu Ali pour la fête", low=[3], probability=0.7)
    assert doubts(transcript) == [("Hotu Ali", "nom", "Hotu Ali")]
    # Un mot courant à 0,7 n'est pas signalé, ni une majuscule en début de phrase.
    assert doubts(make_transcript("demain avec lui. Pour la fête", low=[2, 3], probability=0.7)) == []


def test_lexicon_look_alikes_are_flagged_with_a_suggestion():
    lexicon = ["Hotuarii", "Papeete", "Moana"]
    transcript = make_transcript("on part à Papeté avec Hotu Ali, mon ami et Moana.")
    assert doubts(transcript, lexicon) == [
        ("Papeté", "lexique", "Papeete"),
        ("Hotu Ali,", "lexique", "Hotuarii,"),  # la virgule est gardée
    ]
    # « mon » ressemble à « Moana », mais c'est un mot courant : jamais signalé.
    # « Moana. » est écrit comme dans le lexique : jamais signalé, même peu sûr.
    transcript = make_transcript("avec Moana.", low=[1])
    assert doubts(transcript, lexicon) == []


def test_repeated_words_are_flagged():
    transcript = make_transcript("on va le le faire, non, non merci merci merci.")
    assert doubts(transcript) == [("le le", "repetition", "le"), ("merci merci merci.", "repetition", "merci.")]


def test_checked_words_are_never_flagged_again():
    transcript = make_transcript("je suis allé au marché", low=[3])
    review.check(transcript, [3])
    assert doubts(transcript) == []


def test_fix_replaces_the_words_and_keeps_the_timing():
    transcript = make_transcript("demain avec Hotu Ali, pour la fête")
    changes = review.fix(transcript, [2, 3], "Hotuarii,")
    assert [w.text for w in transcript.words] == ["demain", "avec", "Hotuarii,", "pour", "la", "fête"]
    new = transcript.words[2]
    assert new.checked and new.id == 7  # nouveau numéro
    assert (new.start, new.end) == (pytest.approx(0.8), pytest.approx(1.56))
    assert changes == [([2, 3], [new])]
    with pytest.raises(review.PassageChanged):
        review.fix(transcript, [2, 3], "encore")  # ces mots n'existent plus


def test_fix_everywhere_keeps_each_punctuation_and_skips_checked_words():
    transcript = make_transcript("Hotu Ali, bonjour. Je vois hotu ali. Et Hotu Ali ?")
    review.check(transcript, [8, 9])  # l'utilisateur a dit que le dernier était juste
    review.fix(transcript, [0, 1], "Hotuarii,", everywhere=True)
    assert " ".join(w.text for w in transcript.words) == "Hotuarii, bonjour. Je vois Hotuarii. Et Hotu Ali ?"


def test_fix_with_empty_text_removes_the_words():
    transcript = make_transcript("on va le le faire")
    review.fix(transcript, [2, 3], "")
    assert [w.text for w in transcript.words] == ["on", "va", "faire"]


def test_check_everywhere():
    transcript = make_transcript("Teiva est là, Teiva aussi", low=[0, 3])
    review.check(transcript, [0], everywhere=True)
    assert doubts(transcript) == []


def test_describe_counts_identical_passages_and_gives_context():
    transcript = make_transcript("avec Hotu Ali puis Hotu Ali encore", low=[2, 5], probability=0.6)
    described = review.describe(transcript.words, [])
    assert [d["text"] for d in described] == ["Hotu Ali", "Hotu Ali"]
    first = described[0]
    assert first["ids"] == [1, 2] and first["count"] == 2
    assert first["before"] == "avec" and first["after"] == "puis Hotu Ali encore"


def test_lexicon_is_saved_cleaned_and_most_recent_first(lexicon_file):
    assert review.load_lexicon() == []
    assert review.save_lexicon(["  Hotuarii ", "", "Papeete", "hotuarii", "Fare   Ute"]) == [
        "Hotuarii", "Papeete", "Fare Ute"]
    assert review.add_to_lexicon("« Moana, ") == ["Moana", "Hotuarii", "Papeete", "Fare Ute"]
    assert review.add_to_lexicon("papeete") == ["Moana", "Hotuarii", "Papeete", "Fare Ute"]
    assert review.load_lexicon() == ["Moana", "Hotuarii", "Papeete", "Fare Ute"]
    assert review.hotwords(review.load_lexicon()) == "Moana, Hotuarii, Papeete, Fare Ute"
    lexicon_file.write_text("pas du json", encoding="utf-8")
    assert review.load_lexicon() == []
