"""Processus de travail d'un projet : `python -m src.protocut.worker <id> [full|analyze|render:<clip>]`.

Lancé par `pipeline.launch` (nice 10, session détachée) ; sa sortie va dans jobs/<id>/log.txt.
"""
import sys

from .pipeline import run

if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "full")
