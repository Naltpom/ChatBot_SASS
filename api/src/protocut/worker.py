"""Processus de travail d'un projet : `python -m src.protocut.worker <id> [full|analyze|render:<clip>|review-render]`.

Lancé par `pipeline.launch` (nice 10, session détachée) ; sa sortie va dans jobs/<id>/log.txt.
"""
import sys

from .pipeline import run, run_review

if __name__ == "__main__":
    mode = sys.argv[2] if len(sys.argv) > 2 else "full"
    if mode == "review-render":
        run_review(sys.argv[1])
    else:
        run(sys.argv[1], mode)
