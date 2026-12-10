"""Écran de consentement du MCP utilisateur de cm : pages HTML rendues par l'API (français ou anglais selon
Accept-Language), demande d'autorisation signée, choix des apps et du niveau (docs/CM_MCP_UTILISATEUR.md).

- La demande validée par /oauth/authorize est signée 10 min et liée à la personne (`sign_request`) ; le formulaire
  la renvoie à /oauth/consent, qui exige aussi l'en-tête Origin de cm (`origin_ok`).
- La page montre le nom déclaré du client (non vérifié), l'hôte de retour (« une application de cet ordinateur »
  pour la boucle locale et un schéma privé), les apps ouvertes à la personne au canal mcp parmi celles demandées, et
  le niveau.
- Après le choix, une page 200 renvoie vers le client (`meta refresh` + lien) : le nginx de cm pose
  `form-action 'self'`, que Chrome applique aussi à une redirection qui suit un formulaire.
"""
from __future__ import annotations

from datetime import timedelta
from html import escape
from typing import Iterable, Optional
from urllib.parse import urlparse

from fastapi import HTTPException

from src.core.config import settings
from src.core.security import decode_token, encode_scoped
from src.i18n import tr, trf
from src.services import cm_ai_connections as connections
from src.services.mcp_oauth import LOOPBACK_HOSTS

REQUEST_SCOPE = "cm_user_mcp_authz"
REQUEST_TTL = timedelta(minutes=10)
AUTHORIZE_PATH = "/oauth/authorize"
CONSENT_PATH = "/oauth/consent"
LOGIN_PATH = "/connexion"
# Pages sans script ni ressource externe ; le formulaire ne part que vers cm.
CSP = ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; "
       "base-uri 'none'")
APP_LABELS = {
    "content": "Content : planning, publications, bibliothèque, statistiques",
    "community": "Community : commentaires, messages privés, étiquettes, mots-clés",
}


class ConsentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def sign_request(user_id: int, client_id: str, redirect_uri: str, challenge: str, state: Optional[str], scope: str,
                 resource: Optional[str]) -> str:
    return encode_scoped({"scope": REQUEST_SCOPE, "sub": str(user_id), "cid": client_id, "ru": redirect_uri,
                         "cc": challenge, "st": state, "sc": scope, "rs": resource}, REQUEST_TTL)


def read_request(token: str, user_id: int) -> dict:
    try:
        claims = decode_token(token or "", expected_scope=REQUEST_SCOPE)
    except HTTPException:
        raise ConsentError("Demande expirée : relancez la connexion depuis votre assistant IA.")
    if claims.get("sub") != str(user_id):
        raise ConsentError("Demande ouverte par un autre compte.", 403)
    return claims


def origin_ok(origin: Optional[str]) -> bool:
    """L'en-tête Origin du formulaire est-il celui de cm ?"""
    want = urlparse(settings.CM_URL)
    got = urlparse(origin or "")
    return bool(got.scheme and got.netloc) and (got.scheme, got.netloc.lower()) == (want.scheme, want.netloc.lower())


def offered(requested_scope: str, apps_open: Iterable[str]) -> tuple[list[str], bool]:
    """(apps proposées, écriture proposable) : apps demandées et ouvertes au canal mcp ; l'écriture seulement si le
    client l'a demandée pour l'une d'elles."""
    asked = set(requested_scope.split())
    apps = [a for a in connections.APPS if a in apps_open
            and (f"{a}:{connections.READ}" in asked or f"{a}:{connections.WRITE}" in asked)]
    return apps, any(f"{a}:{connections.WRITE}" in asked for a in apps)


def chosen_scope(requested_scope: str, apps_open: Iterable[str], chosen_apps: Iterable[str], write: bool) -> str:
    """Scope accordé : apps cochées parmi celles proposées, lecture, plus l'écriture si choisie et demandée."""
    asked = set(requested_scope.split())
    apps, _ = offered(requested_scope, apps_open)
    picked = [a for a in apps if a in set(chosen_apps)]
    out = []
    for a in picked:
        out.append(f"{a}:{connections.READ}")
        if write and f"{a}:{connections.WRITE}" in asked:
            out.append(f"{a}:{connections.WRITE}")
    return " ".join(out)


def _page(lang: str, title: str, body: str, head: str = "") -> str:
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">{head}'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex">'
            f"<title>{escape(title)}</title><style>"
            "body{font-family:system-ui,sans-serif;margin:0;padding:24px 16px;line-height:1.5}"
            "main{max-width:34rem;margin-inline:auto}fieldset{border:1px solid #8886;border-radius:8px;"
            "margin-block:16px;padding:8px 16px}label{display:block;margin-block:6px}.who,.note{opacity:.8}"
            ".actions{display:flex;gap:12px;flex-wrap:wrap;margin-block-start:20px}"
            "button,.button{font:inherit;padding:10px 18px;border-radius:8px;border:1px solid #8888;"
            "background:none;color:inherit;text-decoration:none;cursor:pointer}"
            ".primary{background:#c93f17;border-color:#c93f17;color:#fff}"
            f"</style></head><body><main>{body}</main></body></html>")


def _host_label(lang: str, redirect_uri: str) -> str:
    p = urlparse(redirect_uri)
    if p.scheme not in ("http", "https"):
        return trf("une application de cet ordinateur ({})", lang, escape(f"{p.scheme}://{p.netloc}"))
    host = escape(p.netloc)
    if (p.hostname or "").lower() in LOOPBACK_HOSTS:
        return trf("une application de cet ordinateur ({})", lang, host)
    return host


def consent_html(lang: str, *, client_name: Optional[str], redirect_uri: str, user_label: str, apps: list[str],
                 allow_write: bool, req: str) -> str:
    name = escape(client_name or tr("Client sans nom", lang))
    title = tr("Connexion d'un assistant IA", lang)
    boxes = "".join(f'<label><input type="checkbox" name="apps" value="{a}" checked> '
                    f"{escape(tr(APP_LABELS[a], lang))}</label>" for a in apps)
    level = (f'<fieldset><legend>{tr("Niveau", lang)}</legend>'
             f'<label><input type="radio" name="level" value="read" checked> {tr("Lecture seule", lang)}</label>'
             f'<label><input type="radio" name="level" value="write"> '
             f'{tr("Lecture et actions (publier, répondre, modifier, supprimer)", lang)}</label></fieldset>'
             if allow_write else f'<p>{tr("Niveau : lecture seule.", lang)}</p>')
    asks = trf("« {} » demande l'accès à votre compte Chapote CM.", lang, name)
    declared = tr("Nom déclaré par l'application, non vérifié par Chapote.", lang)
    body = (f"<h1>{escape(title)}</h1><p>{asks}</p><p class=\"note\">{declared}</p>"
            f'<p>{trf("Retour vers : {}", lang, _host_label(lang, redirect_uri))}</p>'
            f'<p class="who">{trf("Connecté en tant que {}", lang, escape(user_label))}</p>'
            f'<form method="post" action="{CONSENT_PATH}"><input type="hidden" name="req" value="{escape(req)}">'
            f'<fieldset><legend>{tr("Apps confiées", lang)}</legend>{boxes}</fieldset>{level}'
            f'<p class="note">{tr("Vous pourrez couper cette connexion à tout moment depuis Chapote CM.", lang)}</p>'
            f'<div class="actions"><button class="primary" name="decision" value="allow">{tr("Autoriser", lang)}'
            f'</button><button name="decision" value="deny">{tr("Refuser", lang)}</button></div></form>')
    return _page(lang, title, body)


def login_html(lang: str, login_url: str, continue_url: str) -> str:
    title = tr("Connexion d'un assistant IA", lang)
    body = (f"<h1>{escape(title)}</h1>"
            f'<p>{tr("Connectez-vous à Chapote CM pour autoriser cet assistant IA.", lang)}</p>'
            f'<div class="actions"><a class="button primary" href="{escape(login_url)}">'
            f'{tr("Se connecter à Chapote CM", lang)}</a>'
            f'<a class="button" href="{escape(continue_url)}">{tr("Continuer", lang)}</a></div>'
            f'<p class="note">{tr("Déjà connecté dans un autre onglet ? Choisissez « Continuer ».", lang)}</p>')
    return _page(lang, title, body)


def message_html(lang: str, message: str) -> str:
    title = tr("Connexion d'un assistant IA", lang)
    return _page(lang, title, f"<h1>{escape(title)}</h1><p>{escape(tr(message, lang))}</p>")


def return_html(lang: str, url: str) -> str:
    title = tr("Retour vers votre assistant IA", lang)
    target = escape(url)
    return _page(lang, title, f'<h1>{escape(title)}</h1><p><a class="button primary" href="{target}">'
                              f'{tr("Continuer", lang)}</a></p>',
                 head=f'<meta http-equiv="refresh" content="0;url={target}">')
