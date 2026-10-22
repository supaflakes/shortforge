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
    assert len(changes) == 1 and changes[0].ids == [2, 3] and changes[0].after == [new]
    assert [w.text for w in changes[0].before] == ["Hotu", "Ali,"] and changes[0].anchor == 1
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


# --------------------------------------------------------------------------
# Sous-titre corrigé à la main : reporté dans le texte, et annulable
# --------------------------------------------------------------------------


def test_edit_word_for_word_keeps_the_hidden_punctuation():
    transcript = make_transcript("Bonjour, tout le monde.")
    # Les sous-titres étaient affichés sans ponctuation : « monde » pour « monde. ».
    changes = review.edit(transcript, [0, 1, 2, 3], "bonjour tout le Monde", no_punctuation=True)
    assert [w.text for w in transcript.words] == ["bonjour,", "tout", "le", "Monde."]
    assert [w.id for w in transcript.words] == [0, 1, 2, 3]  # mot pour mot : mêmes numéros
    assert all(w.checked for w in transcript.words)  # relus par l'utilisateur
    change = changes[0]
    assert [w.text for w in change.before] == ["Bonjour,", "tout", "le", "monde."]
    assert change.after == transcript.words and change.anchor is None
    # Ponctuation tapée par l'utilisateur : gardée telle quelle.
    review.edit(transcript, [3], "monde !", no_punctuation=True)
    assert [w.text for w in transcript.words] == ["bonjour,", "tout", "le", "monde !"]
    # Sous-titres affichés avec la ponctuation : le texte tapé est pris tel quel.
    review.edit(transcript, [0], "Salut", no_punctuation=False)
    assert transcript.words[0].text == "Salut"


def test_edit_with_another_word_count_replaces_the_passage():
    transcript = make_transcript("on va le le faire.")
    change = review.edit(transcript, [2, 3], "le", no_punctuation=True)[0]
    assert [w.text for w in transcript.words] == ["on", "va", "le", "faire."]
    assert transcript.words[2].id == 5 and transcript.words[2].checked  # nouveau numéro
    assert change.ids == [2, 3] and change.anchor == 1 and change.after == [transcript.words[2]]
    change = review.edit(transcript, [4], "faire vite", no_punctuation=True)[0]
    assert [w.text for w in transcript.words] == ["on", "va", "le", "faire", "vite."]  # le point reste au bout
    assert [w.id for w in change.after] == [6, 7]
    with pytest.raises(review.PassageChanged):
        review.edit(transcript, [4], "encore")  # ce mot n'existe plus


def test_restore_undoes_and_redoes_an_edit():
    transcript = make_transcript("un deux trois")
    change = review.edit(transcript, [1], "DEUX QUATRE")[0]
    assert [w.text for w in transcript.words] == ["un", "DEUX", "QUATRE", "trois"]
    before = [review.word_record(w) for w in change.before]
    after = [review.word_record(w) for w in change.after]
    assert before[0]["id"] == 1 and [r["id"] for r in after] == [3, 4]
    review.restore(transcript, [w.id for w in change.after], before, change.anchor)  # annuler
    assert [(w.text, w.id) for w in transcript.words] == [("un", 0), ("deux", 1), ("trois", 2)]
    review.restore(transcript, [1], after, change.anchor)  # rétablir
    assert [(w.text, w.id) for w in transcript.words] == [("un", 0), ("DEUX", 3), ("QUATRE", 4), ("trois", 2)]
    assert transcript.next_id == 5
    # Des mots supprimés reviennent à leur place (après le mot « un »).
    change = review.edit(transcript, [3, 4], "")[0]
    assert [w.text for w in transcript.words] == ["un", "trois"] and change.anchor == 0
    review.restore(transcript, [], [review.word_record(w) for w in change.before], change.anchor)
    assert [w.text for w in transcript.words] == ["un", "DEUX", "QUATRE", "trois"]
    with pytest.raises(review.PassageChanged):
        review.restore(transcript, [99], before)  # ce mot n'existe pas
    with pytest.raises(review.PassageChanged):
        review.restore(transcript, [0], [{"id": 2, "text": "x"}])  # numéro déjà pris ailleurs
    with pytest.raises(ValueError):
        review.word_from_record({"id": -1, "text": "x"})


def test_edit_word_for_word_works_even_when_the_words_do_not_follow_each_other():
    # Deux sous-titres fusionnés après la suppression de celui du milieu : les
    # mots 0, 1 et 4 ne se suivent pas dans le texte.
    transcript = make_transcript("un deux trois quatre cinq")
    change = review.edit(transcript, [0, 1, 4], "UN DEUX CINQ")[0]
    assert [w.text for w in transcript.words] == ["UN", "DEUX", "trois", "quatre", "CINQ"]
    assert change.ids == [0, 1, 4] and change.anchor is None
    review.restore(transcript, [0, 1, 4], [review.word_record(w) for w in change.before])  # annuler
    assert [w.text for w in transcript.words] == ["un", "deux", "trois", "quatre", "cinq"]
    # Avec un autre nombre de mots, il faudrait remplacer un passage continu : refusé, clairement.
    with pytest.raises(review.PassageChanged, match="ne se suivent pas"):
        review.edit(transcript, [0, 1, 4], "un seul")
    assert [w.text for w in transcript.words] == ["un", "deux", "trois", "quatre", "cinq"]  # rien n'a bougé
