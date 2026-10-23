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
