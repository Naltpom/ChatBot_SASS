"""services/safe_fetch : check_download_url, contrôle sans réseau de l'URL d'un fichier à télécharger. Toute
résolution DNS échoue et est notée : le contrôle n'en fait aucune."""
import socket

import pytest

from src.services import safe_fetch


@pytest.fixture
def lookups(monkeypatch):
    """Noms que le contrôle aurait tenté de résoudre ; la boucle asyncio passe aussi par socket.getaddrinfo."""
    seen = []

    def refuse(host, *a, **k):
        seen.append(host)
        raise socket.gaierror(socket.EAI_NONAME, "aucune résolution DNS attendue")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return seen


@pytest.mark.parametrize("url, reason", [
    ("https://exemple.fr/v.mp4", None),
    ("https://93.184.216.34:8443/x", None),
    ("http://exemple.fr/", "scheme"),
    ("https://u:p@exemple.fr/", "credentials"),
    ("https://exemple.fr:0/", "url"),
    ("https://exemple.fr:99999/", "url"),
    ("https:///x", "url"),
    (None, "url"),
    (42, "url"),
    ("https://localhost/", "not_public"),
    ("https://a.localhost/", "not_public"),
    ("https://127.0.0.1/", "not_public"),
    ("https://10.0.0.1/", "not_public"),
    ("https://169.254.169.254/", "not_public"),
    ("https://[::ffff:10.0.0.1]/", "not_public"),
    ("https://[64:ff9b::a9fe:a9fe]/", "not_public"),
    ("https://2130706433/", "not_public"),
    ("https://0x7f000001/", "not_public"),
    ("https://127.1/", "not_public"),
    ("https://127.1./", "not_public"),
    ("https://0177.1/", "not_public"),
    ("https://0177.0.0.1/", "url"),
    ("https://0/", "not_public"),
    ("https://1.2.3/", "url"),
    ("https://16909060/", "url"),
    ("https://010.0.0.1/", "url"),
    ("https://123.fr/", None),
    ("https://exemple.fr./v.mp4", None),
    ("https://xn--exmple-cva.fr/v.mp4", None),
    ("https://a..b/", "url"),
    ("https://.a/", "url"),
    ("https://a../", "url"),
    (f"https://{'a' * 64}.fr/", "url"),
    (f"https://{'a' * 63}.fr/", None),
    (f"https://{'a.' * 126}fr/", "url"),
    (f"https://{'a.' * 125}fr/", None),
    ("https://\u2603.fr/", "url"),
    ("https://exemple.fr/\x01", "url"),
    ("https://exemple.fr/a\x7fb", "url"),
    pytest.param(f"https://exemple.fr/{'a' * 65536}", "url", id="trop-longue"),
])
def test_reason_matches_download_without_any_dns_lookup(lookups, url, reason):
    assert safe_fetch.check_download_url(url) == reason
    assert lookups == []


@pytest.mark.asyncio
async def test_resolver_rejecting_the_name_is_a_refused_url(monkeypatch):
    """Le getaddrinfo du système encode le nom en IDNA avant toute requête DNS : une étiquette de 64 caractères y
    lève UnicodeError."""
    def idna_then_nothing(host, *a, **k):
        host.encode("idna")
        raise socket.gaierror(socket.EAI_NONAME, "aucune résolution DNS attendue")

    monkeypatch.setattr(socket, "getaddrinfo", idna_then_nothing)
    with pytest.raises(safe_fetch.UrlRefused) as e:
        await safe_fetch.resolve_public_ip(f"https://{'a' * 64}.fr/")
    assert e.value.reason == "url" and not e.value.retryable
