"""Garde anti-robot de l'inscription par e-mail selon le client (services/signup_guard.py) : mode par valeur brute de
X-Chapote-App et variables SIGNUP_GUARD_MOBILE / SIGNUP_GUARD_OTHER, refus en enforce, refus seulement noté en
observe, champs absents rendus à part, jeton Turnstile de Google et Apple jamais bloquant. Turnstile simulé."""
import pytest

from src.core.config import settings
from src.models.user import UserRegister
from src.services import signup_guard
from src.services.signup_guard import CAPTCHA_FAILED, ENFORCE, OBSERVE, REJECTED

GOOD_TOKEN = "jeton-accepte"


def _body(**extra) -> UserRegister:
    return UserRegister(name="Nina", email="nina@test.dev", password="motdepasse-solide", **extra)


HUMAN = {"website": "", "elapsed_ms": 5000}


@pytest.fixture
def siteverify(monkeypatch):
    calls: list[str] = []

    async def verify(token, remote_ip):
        calls.append(token)
        return token == GOOD_TOKEN
    monkeypatch.setattr(signup_guard, "verify_turnstile_token", verify)
    return calls


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "0x-site")
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", "0x-secret")


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", None)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)


@pytest.fixture
def modes(monkeypatch):
    def set_modes(mobile: str = "observe", other: str = "observe") -> None:
        monkeypatch.setattr(settings, "SIGNUP_GUARD_MOBILE", mobile)
        monkeypatch.setattr(settings, "SIGNUP_GUARD_OTHER", other)
    set_modes()
    return set_modes


# ------------------------------------------------------------------ politique ---

@pytest.mark.parametrize("header, mobile, other, expected", [
    ("cm", "observe", "observe", ENFORCE),
    (" CM ", "observe", "observe", ENFORCE),
    ("cm", "enforce", "enforce", ENFORCE),
    ("cm-mobile", "observe", "observe", OBSERVE),
    ("cm-mobile", "enforce", "observe", ENFORCE),
    ("CM-Mobile ", "enforce", "observe", ENFORCE),
    ("cm-mobile", "observe", "enforce", OBSERVE),
    (None, "observe", "observe", OBSERVE),
    ("", "observe", "observe", OBSERVE),
    ("  ", "observe", "observe", OBSERVE),
    (None, "observe", "enforce", ENFORCE),
    (None, "enforce", "observe", OBSERVE),
    ("music", "observe", "observe", OBSERVE),
    (" Music", "observe", "enforce", ENFORCE),
    ("music", "enforce", "observe", OBSERVE),
    ("autre-chose", "observe", "observe", ENFORCE),
    ("chapote", "observe", "observe", ENFORCE),
    ("emails", "observe", "observe", ENFORCE),
])
def test_mode_by_header_and_settings(modes, header, mobile, other, expected):
    modes(mobile, other)
    assert signup_guard.mode_for(header) == expected


@pytest.mark.parametrize("value, expected", [("enforce", ENFORCE), (" ENFORCE ", ENFORCE), ("observe", OBSERVE),
                                             ("", OBSERVE), ("n'importe quoi", OBSERVE)])
def test_setting_other_than_enforce_means_observe(modes, value, expected):
    modes(mobile=value)
    assert signup_guard.mode_for("cm-mobile") == expected


# ------------------------------------------------------------------ enforce ---

@pytest.mark.asyncio
@pytest.mark.parametrize("header", ["cm", "autre-chose"])
@pytest.mark.parametrize("extra", [{}, {"website": ""}, {"website": "", "elapsed_ms": 2999},
                                   {"website": "x", "elapsed_ms": 5000}])
async def test_enforce_rejects_trap_or_missing_or_short_delay_without_turnstile(modes, keys, siteverify, header,
                                                                                extra):
    body = _body(turnstile_token=GOOD_TOKEN, **extra)
    result = await signup_guard.evaluate(body, header, "10.0.0.1")
    assert result.mode == ENFORCE and result.refusal == REJECTED and result.rejected == REJECTED
    assert siteverify == []
    assert await signup_guard.refusal(body, header, "10.0.0.1") == REJECTED


@pytest.mark.asyncio
@pytest.mark.parametrize("token, captcha", [(None, "absent"), ("", "absent"), ("jeton-refuse", "failed")])
async def test_enforce_needs_an_accepted_token_when_configured(modes, keys, siteverify, token, captcha):
    result = await signup_guard.evaluate(_body(turnstile_token=token, **HUMAN), "cm", "10.0.0.1")
    assert (result.rejected, result.captcha) == (CAPTCHA_FAILED, captcha)


@pytest.mark.asyncio
async def test_enforce_accepts_a_human_with_an_accepted_token(modes, keys, siteverify):
    result = await signup_guard.evaluate(_body(turnstile_token=GOOD_TOKEN, website="", elapsed_ms=5000.7), "cm",
                                         "10.0.0.1")
    assert result.rejected is None and result.refusal is None
    assert (result.captcha, result.elapsed_ms, result.missing) == ("verified", 5000, ())
    assert siteverify == [GOOD_TOKEN]


@pytest.mark.asyncio
async def test_enforce_without_keys_passes_and_warns(modes, no_keys, siteverify, caplog):
    result = await signup_guard.evaluate(_body(**HUMAN), "cm", "10.0.0.1")
    assert result.rejected is None and result.captcha == "unconfigured" and siteverify == []
    assert [r.getMessage() for r in caplog.records if r.name == "src.services.signup_guard"] == [
        "Turnstile non configuré : inscription cm acceptée sans vérification anti-robot"]


@pytest.mark.asyncio
@pytest.mark.parametrize("header, mobile, other", [("cm-mobile", "enforce", "observe"), (None, "observe", "enforce"),
                                                   ("music", "observe", "enforce")])
async def test_settings_put_a_client_in_enforce(modes, no_keys, siteverify, header, mobile, other):
    modes(mobile, other)
    assert await signup_guard.refusal(_body(), header, "10.0.0.1") == REJECTED
    assert await signup_guard.refusal(_body(**HUMAN), header, "10.0.0.1") is None


# ------------------------------------------------------------------ observe ---

@pytest.mark.asyncio
@pytest.mark.parametrize("header", [None, "music", "cm-mobile"])
@pytest.mark.parametrize("extra", [{"website": "https://spam.example", "elapsed_ms": 5000},
                                   {"website": "", "elapsed_ms": 1200}])
async def test_observe_notes_the_refusal_without_rejecting(modes, keys, siteverify, header, extra):
    result = await signup_guard.evaluate(_body(**extra), header, "10.0.0.1")
    assert result.mode == OBSERVE and result.refusal == REJECTED and result.rejected is None
    assert await signup_guard.refusal(_body(**extra), header, "10.0.0.1") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("header", [None, "music", "cm-mobile"])
async def test_observe_missing_fields_are_not_a_refusal(modes, keys, siteverify, header):
    result = await signup_guard.evaluate(_body(), header, "10.0.0.1")
    assert result.refusal is None and result.missing == ("website", "elapsed_ms")
    assert result.captcha == "absent" and siteverify == []
    only_trap = await signup_guard.evaluate(_body(website=""), header, "10.0.0.1")
    assert only_trap.refusal is None and only_trap.missing == ("elapsed_ms",)


@pytest.mark.asyncio
async def test_observe_checks_a_sent_token(modes, keys, siteverify):
    refused = await signup_guard.evaluate(_body(turnstile_token="jeton-refuse", **HUMAN), "cm-mobile", "10.0.0.1")
    assert (refused.refusal, refused.rejected, refused.captcha) == (CAPTCHA_FAILED, None, "failed")
    ok = await signup_guard.evaluate(_body(turnstile_token=GOOD_TOKEN, **HUMAN), "cm-mobile", "10.0.0.1")
    assert (ok.refusal, ok.captcha, ok.missing) == (None, "verified", ())


@pytest.mark.asyncio
async def test_observe_without_keys_is_unconfigured_and_silent(modes, no_keys, siteverify, caplog):
    result = await signup_guard.evaluate(_body(turnstile_token=GOOD_TOKEN, **HUMAN), None, "10.0.0.1")
    assert (result.refusal, result.captcha) == (None, "unconfigured") and siteverify == []
    assert not [r for r in caplog.records if r.name == "src.services.signup_guard"]


# ------------------------------------------------------------------ Google et Apple ---

@pytest.mark.asyncio
@pytest.mark.parametrize("token, captcha, refusal", [(None, "absent", None), ("", "absent", None),
                                                     ("jeton-refuse", "failed", CAPTCHA_FAILED),
                                                     (GOOD_TOKEN, "verified", None)])
async def test_sso_token_is_checked_never_blocking(keys, siteverify, token, captcha, refusal):
    result = await signup_guard.check_sso(token, "10.0.0.1")
    assert (result.mode, result.captcha, result.refusal, result.rejected) == (OBSERVE, captcha, refusal, None)
    assert result.missing == () and result.elapsed_ms is None


@pytest.mark.asyncio
async def test_sso_without_keys_is_unconfigured(no_keys, siteverify):
    result = await signup_guard.check_sso(GOOD_TOKEN, "10.0.0.1")
    assert (result.captcha, result.refusal) == ("unconfigured", None) and siteverify == []
