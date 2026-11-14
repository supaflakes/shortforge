"""Scripts de la page : ils partagent les mêmes noms ; deux fonctions du même nom,
et la dernière chargée remplace l'autre sans prévenir."""

import re
from collections import defaultdict
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "autotranscript" / "static"
TOP_LEVEL = re.compile(r"^(?:async\s+)?(?:function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)", re.MULTILINE)


def test_no_two_scripts_use_the_same_name():
    files = defaultdict(list)
    for path in sorted(STATIC.glob("*.js")):
        for name in set(TOP_LEVEL.findall(path.read_text(encoding="utf-8"))):
            files[name].append(path.name)
    shared = {name: where for name, where in files.items() if len(where) > 1}
    assert not shared, f"Noms utilisés dans plusieurs scripts : {shared}"


def test_no_two_elements_of_the_page_share_an_id():
    """Deux éléments du même nom : les scripts ne trouveraient que le premier."""
    ids = re.findall(r'\bid="([^"]+)"', (STATIC / "index.html").read_text(encoding="utf-8"))
    twice = sorted({name for name in ids if ids.count(name) > 1})
    assert not twice, f"Identifiants en double dans index.html : {twice}"
