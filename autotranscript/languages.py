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

# Les mêmes en anglais, pour les fichiers exportés quand l'interface est en anglais.
ENGLISH_NAMES = {
    "fr": "French", "en": "English", "es": "Spanish", "de": "German", "it": "Italian",
    "pt": "Portuguese", "nl": "Dutch", "ar": "Arabic", "ru": "Russian", "zh": "Chinese",
    "ja": "Japanese", "ko": "Korean", "tr": "Turkish", "pl": "Polish", "uk": "Ukrainian", "hi": "Hindi",
}


def language_name(code: str, lang: str = "fr") -> str:
    """Nom de la langue `code` (« français »), en anglais si `lang` vaut « en »."""
    if lang == "en":
        return ENGLISH_NAMES.get(code, code)
    for value, name in LANGUAGES:
        if value == code:
            return name.lower()
    return code
