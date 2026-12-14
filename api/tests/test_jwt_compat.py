"""Jetons HS256 : ceux déjà émis restent lisibles, les jetons altérés ou d'un autre algorithme sont refusés."""
from datetime import timedelta

import jwt
import pytest

from src.core import security
from src.core.config import settings

SECRET = "cle-de-test-heritee-de-python-jose-32c"
# Émis par python-jose 3.4.0 : jwt.encode({"sub": "42", "scope": "session", "exp": 4102444800}, SECRET, "HS256").
ISSUED_BY_JOSE = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI0MiIsInNjb3BlIjoic2Vzc2lvbiIsImV4cCI6NDEwMjQ0NDgwMH0"
                  ".9KgrbHJaPcVhJykUxe98Tn_Msc9IrhH_kArcj3sQUk0")


def test_token_issued_before_still_decodes():
    assert jwt.decode(ISSUED_BY_JOSE, SECRET, algorithms=["HS256"]) == {"sub": "42", "scope": "session", "exp": 4102444800}


def test_tampered_or_unsigned_tokens_are_refused(monkeypatch):
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", SECRET)
    token = security.encode_scoped({"sub": "7", "scope": "x"}, timedelta(minutes=5))
    assert jwt.decode(token, SECRET, algorithms=[settings.JWT_ALGORITHM])["sub"] == "7"
    head, body, sig = token.split(".")
    with pytest.raises(jwt.PyJWTError):
        jwt.decode(f"{head}.{body}.{sig[:-2]}AA", SECRET, algorithms=[settings.JWT_ALGORITHM])
    unsigned = jwt.encode({"sub": "7"}, None, algorithm="none")
    with pytest.raises(jwt.PyJWTError):
        jwt.decode(unsigned, SECRET, algorithms=[settings.JWT_ALGORITHM])
