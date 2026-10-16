"""Langues proposées dans l'interface (code Whisper, nom affiché)."""

LANGUAGES = (
    ("fr", "Français"),
    ("en", "Anglais"),
    ("es", "Espagnol"),
    ("de", "Allemand"),
    ("it", "Italien"),
    ("pt", "Portugais"),
    ("nl", "Néerlandais"),
    ("ar", "Arabe"),
    ("ru", "Russe"),
    ("zh", "Chinois"),
    ("ja", "Japonais"),
    ("ko", "Coréen"),
    ("tr", "Turc"),
    ("pl", "Polonais"),
    ("uk", "Ukrainien"),
    ("hi", "Hindi"),
)


def language_name(code: str) -> str:
    for value, name in LANGUAGES:
        if value == code:
            return name.lower()
    return code
