"""Base de connaissances de l'« Assistant Chapote CM » (scripts/cm_assistant/).

Garde-fous sur le CONTENU envoyé à l'IA :
- chaque question et chaque réponse de la FAQ affichée à « / » y figure mot pour mot (la page fait foi) ;
- aucune adresse e-mail ;
- les faits clés de la page sont présents ; les consignes tiennent dans la borne du system prompt.
"""
import re
from pathlib import Path

import pytest

from src.models.bot import MAX_SYSTEM_PROMPT_CHARS

API_DIR = Path(__file__).resolve().parents[1]
HERE = API_DIR / "scripts" / "cm_assistant"
LANDING = API_DIR.parent / "cm" / "src" / "landing"
# FAQ de « / » : les questions choisies par l'accueil (accueil/accueil-logic.ts), dans landing/faq.ts.
FAQ_SOURCE = LANDING / "faq.ts"
QUESTIONS_SOURCE = LANDING / "accueil" / "accueil-logic.ts"


def _norm(s: str) -> str:
    # Apostrophes typographiques de la page (’) = apostrophes droites de la base.
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip()


def _kb_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((HERE / "kb").glob("*.md")))


def _sent_to_ai() -> str:
    return _kb_text() + "\n" + (HERE / "system_prompt.md").read_text(encoding="utf-8")


def _home_faq() -> list[tuple[str, str]]:
    faq = re.search(r"const FAQ[^=]*=\s*\[(.*?)\n\]", FAQ_SOURCE.read_text(encoding="utf-8"), re.S).group(1)
    answers = dict(re.findall(r"\['([^']+)',\s*'([^']+)'\]", faq))
    chosen = re.search(r"const QUESTIONS = \[(.*?)\] as const", QUESTIONS_SOURCE.read_text(encoding="utf-8"), re.S).group(1)
    return [(q, answers[q]) for q in re.findall(r"'([^']+)'", chosen)]


def test_faq_answers_are_verbatim():
    if not FAQ_SOURCE.exists():
        pytest.skip("cm/ absent (image api seule)")
    pairs = _home_faq()
    assert len(pairs) >= 6
    kb = _norm(_kb_text())
    for question, answer in pairs:
        assert _norm(question) in kb, question
        assert _norm(answer) in kb, question


def test_no_email():
    text = _sent_to_ai()
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text), "aucune adresse e-mail vers l'IA"


def test_key_facts_present():
    kb = _norm(_kb_text()).lower()
    for fact in ("gratuit pendant la bêta", "google drive", "admin, peut publier ou lecture seule",
                 "connexion officielle à chaque réseau", "ton e-mail, avec google ou avec apple",
                 "tu valides la publication", "https://cm.chapote.fr/avis"):
        assert fact in kb, fact


def test_system_prompt_bounds():
    prompt = (HERE / "system_prompt.md").read_text(encoding="utf-8")
    assert len(prompt) < MAX_SYSTEM_PROMPT_CHARS
    assert "vouvoy" in prompt and "https://cm.chapote.fr/avis" in prompt

