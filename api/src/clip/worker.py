import sys

from .pipeline import run, run_review

if __name__ == "__main__":
    mode = sys.argv[2] if len(sys.argv) > 2 else "full"
    if mode == "review-render":
        run_review(sys.argv[1])
    else:
        run(sys.argv[1], mode)
