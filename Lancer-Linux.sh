#!/bin/bash
# Double-cliquez sur ce fichier pour lancer Auto Transcript.
cd "$(dirname "$0")" || exit 1

PY=""
for candidate in python3.12 python3.13 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done

if [ -z "$PY" ]; then
  echo
  echo "  Python 3.10 (ou plus récent) est introuvable sur cet ordinateur."
  echo "  Installez Python 3.12 depuis https://www.python.org/downloads/"
  echo "  puis relancez ce fichier."
  echo
  read -r -p "Appuyez sur Entrée pour fermer."
  exit 1
fi

"$PY" lancer.py "$@"
status=$?
if [ $status -ne 0 ]; then
  read -r -p "Appuyez sur Entrée pour fermer."
fi
exit $status
