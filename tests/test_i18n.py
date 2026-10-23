"""Interface en anglais : chaque texte français de la page a sa traduction."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

from autotranscript import i18n

STATIC = Path(__file__).resolve().parent.parent / "autotranscript" / "static"
STRING = r'"((?:[^"\\]|\\.)*)"'
# Textes identiques en anglais : noms de marques, de formats, de logiciels.
SAME_IN_ENGLISH = {
    "Auto Transcript", "ShortForge", "Auto", "Style", "Format", "Word", "Dialogue", "Menu", "Edit", "Media Pool", "Inspector",
    "File › Import › Subtitle…", "TikTok", "Instagram Reels", "Facebook Reels", "YouTube Shorts",
    "Hotuarii Papeete Fare Ute", "1 s", ".srt",
}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def unquote(text: str) -> str:
    return json.loads(f'"{text}"')


def dictionary() -> dict[str, str]:
    entries = {}
    for path in sorted(STATIC.glob("i18n-en*.js")):
        lines = path.read_text(encoding="utf-8").splitlines()
        source = "\n".join(line for line in lines if not line.strip().startswith("//"))
        for key, value in re.findall(STRING + r"\s*:\s*" + STRING, source):
            entries[norm(unquote(key))] = unquote(value)
    return entries


def keys_in_scripts():
    """Textes français passés à tr(), trn() et trc() dans les scripts de la page."""
    for path in sorted(STATIC.glob("*.js")):
        if path.name.startswith("i18n"):
            continue
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\btr\(\s*" + STRING, source):
            yield path.name, [unquote(match.group(1))]
        for match in re.finditer(r"\btrn\([^,()]+,\s*" + STRING + r"\s*,\s*" + STRING, source):
            yield path.name, [unquote(match.group(1))]
            yield path.name, [unquote(match.group(2))]
        for match in re.finditer(r"\btrc\(\s*" + STRING + r"\s*,\s*" + STRING, source):
            context, text = unquote(match.group(1)), unquote(match.group(2))
            yield path.name, [f"{context}|{text}", text]  # l'une ou l'autre


class PageTexts(HTMLParser):
    """Textes et bulles d'aide de index.html (traduits au démarrage par translateDocument)."""

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs) -> None:
        if tag in ("script", "style"):
            self.skip += 1
        for name, value in attrs:
            if name in ("title", "aria-label", "placeholder", "alt") and value and norm(value):
                self.texts.append(norm(value))

    def handle_endtag(self, tag) -> None:
        if tag in ("script", "style"):
            self.skip -= 1

    def handle_data(self, data) -> None:
        if not self.skip and norm(data):
            self.texts.append(norm(data))


def test_every_text_of_the_page_is_translated():
    english = dictionary()
    assert len(english) > 400
    missing = []
    for file, choices in keys_in_scripts():
        if not any(norm(choice) in english for choice in choices):
            missing.append(f"{file} : {choices[0]}")
    page = PageTexts()
    page.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    for text in page.texts:
        if text in english or text in SAME_IN_ENGLISH or re.fullmatch(r"[\d\s·.,%:/←→+−-]*|[A-Z0-9 ·.]+", text):
            continue
        missing.append(f"index.html : {text}")
    assert not missing, "Textes sans traduction anglaise :\n" + "\n".join(missing)


def test_translations_keep_their_placeholders():
    for french, english in dictionary().items():
        assert set(re.findall(r"\{(\w+)\}", french)) == set(re.findall(r"\{(\w+)\}", english)), french
        assert "«" not in english and "»" not in english, english


def test_python_texts_and_saved_language():
    assert i18n.language() == "fr"
    assert i18n.tr("Personne {n}", n=2) == "Personne 2"
    assert i18n.tr("Personne {n}", "en", n=2) == "Speaker 2"
    assert i18n.tr("{name} : {text}", "en", name="Marie", text="Bonjour") == "Marie: Bonjour"
    assert i18n.tr("Texte inconnu", "en") == "Texte inconnu"  # pas de traduction : le français reste
    i18n.set_language("de")  # langue inconnue : ignorée
    assert i18n.language() == "fr" and not i18n.settings_path().exists()
    i18n.set_language("en")
    assert i18n.language() == "en" and i18n.settings_path().read_text() == "en"
    i18n._current = None  # prochain démarrage
    assert i18n.language() == "en"
