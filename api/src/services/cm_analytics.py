"""Suivi d'audience de cm.chapote.fr : les chiffres de 4 outils gratuits réunis en un seul JSON, pour la routine
Claude qui écrit chaque matin un bilan et des suggestions (GET /api/cm/admin/analytics, routers/cm_analytics.py,
docs/ANALYTICS.md).

Sources, chacune indépendante (une source absente ou en panne répond `{"indisponible": "<raison>"}`, jamais une
erreur 500) :
- `posthog` : visiteurs, sessions, pages vues, chemins, web/app, entonnoirs, événements, clics de frustration
  (API query de PostHog, requêtes HogQL) ;
- `clarity` : métriques de Microsoft Clarity (API Data Export : 1 à 3 derniers jours, 10 appels par jour) ;
- `vitesse` : Chrome UX Report (terrain, p75) + historique, et PageSpeed Insights (labo) ;
- `recherche` : Google Search Console (compte de service, jeton OAuth2 fabriqué ici, données en retard de 2-3 j) ;
- `media_storage` : espace du magasin des médias (octets, objets, plafond global, pourcentage), lu en base.

Période : les N derniers jours complets, heure de Paris (de minuit il y a N jours à minuit aujourd'hui), plus un
résumé du jour en cours pour PostHog. Résultat gardé 10 min en mémoire par valeur de N ; Clarity a son propre
cache (3 h) et un plafond d'appels par jour, pour ne jamais dépasser son quota.

Aucun jeton n'est écrit dans un journal ni dans la réponse : les messages d'erreur sont courts et les valeurs
secrètes y sont masquées.
"""
import asyncio
import base64
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from jose import jwt

from src.core.config import settings
from src.core.database import AsyncSessionLocal

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
JOURS_MAX = 28

CACHE_SECONDES = 600
CLARITY_CACHE_SECONDES = 3 * 3600
# Clarity accepte 10 appels par jour et par projet : on en garde 2 pour un essai à la main.
CLARITY_MAX_PAR_JOUR = 8

# Délais (secondes) : PageSpeed lance un vrai Lighthouse, c'est lent.
DELAI_HTTP = 30
DELAI_PAGESPEED = 60
DELAI_SOURCE = 75
DELAI_VITESSE = 110
DELAI_STOCKAGE = 10

CLARITY_URL = "https://www.clarity.ms/export-data/api/v1/project-live-insights"
CRUX_URL = "https://chromeuxreport.googleapis.com/v1/records:queryRecord"
CRUX_HISTORY_URL = "https://chromeuxreport.googleapis.com/v1/records:queryHistoryRecord"
PAGESPEED_URL = "https://pagespeedonline.googleapis.com/pagespeedonline/v5/runPagespeed"
GSC_URL = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

# Transport HTTP remplaçable (tests : httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


class ErreurSource(Exception):
    """Erreur d'une source, avec un message court déjà lisible (sans secret)."""


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=DELAI_HTTP, transport=_transport, follow_redirects=True)


# --------------------------------------------------------------------------
# Messages : courts, sans secret
# --------------------------------------------------------------------------

def _secrets() -> list[str]:
    vals = [settings.POSTHOG_PERSONAL_API_KEY, settings.CLARITY_EXPORT_TOKEN, settings.GOOGLE_API_KEY,
            settings.GSC_SERVICE_ACCOUNT_JSON, _gsc_jeton.get("valeur")]
    return [v for v in vals if v and len(v) >= 6]


def _court(msg: Any, limite: int = 200) -> str:
    texte = " ".join(str(msg).split())
    for s in _secrets():
        texte = texte.replace(s, "***")
    return texte[:limite]


def _message(exc: BaseException) -> str:
    if isinstance(exc, ErreurSource):
        return _court(exc)
    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "délai dépassé"
    if isinstance(exc, httpx.HTTPError):
        return f"erreur réseau ({type(exc).__name__})"
    return f"erreur interne ({type(exc).__name__})"


def _indisponible(msg: str) -> dict:
    return {"indisponible": msg}


def _non_configure(*noms: str) -> dict:
    fin = "manquante" if len(noms) == 1 else "manquantes"
    return _indisponible(f"non configuré ({', '.join(noms)} {fin})")


def _verifie(resp: httpx.Response, nom: str) -> Any:
    """Corps JSON d'une réponse réussie ; sinon ErreurSource « <nom> : HTTP <code> : <message> »."""
    try:
        corps = resp.json()
    except ValueError:
        corps = None
    if resp.status_code >= 400:
        detail = ""
        if isinstance(corps, dict):
            err = corps.get("error")
            if isinstance(err, dict):
                detail = err.get("message") or err.get("status") or ""
            else:
                detail = corps.get("detail") or corps.get("error_description") or err or corps.get("message") or ""
        raise ErreurSource(_court(f"{nom} : HTTP {resp.status_code}" + (f" : {detail}" if detail else ""), 160))
    if corps is None:
        raise ErreurSource(f"{nom} : réponse illisible")
    return corps


async def _protege(coro, delai: float) -> Any:
    """Résultat de `coro`, ou `{"indisponible": ...}` si elle échoue ou dépasse `delai` : une source ne casse
    jamais les autres."""
    try:
        return await asyncio.wait_for(coro, delai)
    except Exception as exc:                                    # noqa: BLE001 — une source ne doit rien casser
        logger.warning("analytics : source en erreur (%s)", type(exc).__name__)
        return _indisponible(_message(exc))


def _nombre(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        try:
            f = float(v)
        except ValueError:
            return None
        return int(f) if f.is_integer() and "." not in v else f
    return None


def _taux(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return round(a / b, 3) if a is not None and b else None


# --------------------------------------------------------------------------
# Période
# --------------------------------------------------------------------------

def periode(jours: int, maintenant: Optional[datetime] = None) -> tuple[datetime, datetime, datetime]:
    """(début, fin, maintenant) en heure de Paris : les `jours` derniers jours complets."""
    now = (maintenant or datetime.now(timezone.utc)).astimezone(PARIS)
    minuit = now.replace(hour=0, minute=0, second=0, microsecond=0)
    debut = (minuit.replace(tzinfo=None) - timedelta(days=jours)).replace(tzinfo=PARIS)
    return debut, minuit, now


def _utc(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------
# Chemins : les segments d'id (nombres, UUID) deviennent « :id »
# --------------------------------------------------------------------------

ID_SEGMENT = r"^([0-9]+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$"
_ID_RE = re.compile(ID_SEGMENT)


def normalise_chemin(chemin: Optional[str]) -> str:
    """/brouillon/123/lancer -> /brouillon/:id/lancer ; requête et ancre retirées ; vide -> « (inconnu) »."""
    if not chemin:
        return "(inconnu)"
    chemin = str(chemin).split("?", 1)[0].split("#", 1)[0]
    return "/".join(":id" if _ID_RE.match(s) else s for s in chemin.split("/")) or "/"


def _fusionne(lignes: list[dict], cle: str, sommes: tuple[str, ...]) -> list[dict]:
    """Regroupe des lignes dont `cle` est un chemin normalisé (sommes des champs donnés), triées par le 1er."""
    par: dict[str, dict] = {}
    for l in lignes:
        c = normalise_chemin(l.get(cle))
        cible = par.setdefault(c, {cle: c, **{s: 0 for s in sommes}})
        for s in sommes:
            cible[s] += _nombre(l.get(s)) or 0
    return sorted(par.values(), key=lambda l: -l[sommes[0]])


# --------------------------------------------------------------------------
# PostHog (API query, HogQL)
# --------------------------------------------------------------------------

# Chemin normalisé dans la requête (visiteurs uniques exacts par chemin regroupé).
_CHEMIN_SQL = ("arrayStringConcat(arrayMap(s -> if(match(s, '" + ID_SEGMENT + "'), ':id', s), "
               "splitByChar('/', ifNull(toString(properties.$pathname), ''))), '/')")

PAGE = "event = '$pageview'"
LISTE_ATTENTE_ECRANS = ("role", "accounts", "networks", "price", "tests", "message")


def _fenetre(debut: datetime, fin: datetime) -> str:
    return f"timestamp >= toDateTime('{_utc(debut)}', 'UTC') AND timestamp < toDateTime('{_utc(fin)}', 'UTC')"


def _sql_resume(w: str) -> str:
    return ("SELECT count(DISTINCT distinct_id) AS visiteurs, count(DISTINCT properties.$session_id) AS sessions, "
            "countIf(event = '$pageview') AS pages_vues, countIf(event = '$screen') AS ecrans_app, "
            f"count() AS evenements FROM events WHERE {w}")


def _sql_par_jour(w: str) -> str:
    return ("SELECT toString(toDate(toTimeZone(timestamp, 'Europe/Paris'))) AS jour, "
            "count(DISTINCT distinct_id) AS visiteurs, count(DISTINCT properties.$session_id) AS sessions, "
            "countIf(event = '$pageview') AS pages_vues, countIf(event = '$screen') AS ecrans_app "
            f"FROM events WHERE {w} GROUP BY jour ORDER BY jour")


def _sql_chemins(w: str, normalise: bool = True) -> str:
    chemin = _CHEMIN_SQL if normalise else "toString(properties.$pathname)"
    limite = 20 if normalise else 300
    return (f"SELECT {chemin} AS chemin, count() AS pages_vues, count(DISTINCT distinct_id) AS visiteurs "
            f"FROM events WHERE {PAGE} AND {w} GROUP BY chemin ORDER BY pages_vues DESC LIMIT {limite}")


def _sql_plateformes(w: str) -> str:
    return ("SELECT multiIf(properties.$lib = 'web', 'web', properties.$lib = 'posthog-react-native', 'app', "
            "'autre') AS plateforme, count(DISTINCT distinct_id) AS visiteurs, "
            "count(DISTINCT properties.$session_id) AS sessions, countIf(event = '$pageview') AS pages_vues, "
            "countIf(event = '$screen') AS ecrans_app, count() AS evenements "
            f"FROM events WHERE {w} GROUP BY plateforme ORDER BY visiteurs DESC")


def _sql_entonnoir(w: str, etapes: list[tuple[str, str]], par: Optional[str] = None) -> str:
    cols = ", ".join(f"count(DISTINCT if({cond}, distinct_id, NULL)) AS {nom}" for nom, cond in etapes)
    conds = " OR ".join(f"({cond})" for _, cond in etapes)
    if par:
        return (f"SELECT toString({par}) AS groupe, {cols} FROM events WHERE {w} AND ({conds}) "
                "GROUP BY groupe ORDER BY groupe")
    return f"SELECT {cols} FROM events WHERE {w} AND ({conds})"


def _sql_actions_intro(w: str) -> str:
    return ("SELECT toString(properties.action) AS action, count(DISTINCT distinct_id) AS visiteurs, "
            f"count() AS evenements FROM events WHERE event = 'liste_attente_intro' AND {w} "
            "GROUP BY action ORDER BY visiteurs DESC")


def _sql_evenements(w: str) -> str:
    return ("SELECT event AS evenement, count() AS nombre, count(DISTINCT distinct_id) AS visiteurs "
            f"FROM events WHERE {w} AND NOT startsWith(event, '$') "
            "GROUP BY evenement ORDER BY nombre DESC LIMIT 15")


def _sql_frustration(w: str) -> str:
    return ("SELECT event AS evenement, toString(properties.$pathname) AS chemin, count() AS nombre "
            f"FROM events WHERE {w} AND event IN ('$rageclick', '$dead_click', '$exception') "
            "GROUP BY evenement, chemin ORDER BY nombre DESC LIMIT 500")


WEB_VITALS = (("LCP", "lcp_ms"), ("INP", "inp_ms"), ("CLS", "cls"), ("FCP", "fcp_ms"))


def _sql_web_vitals(w: str, par_chemin: bool = False) -> str:
    """p75 des mesures `$web_vitals` envoyées par posthog-js (capture_performance.web_vitals)."""
    cols = ", ".join(f"quantile(0.75)(toFloat(properties.$web_vitals_{m}_value)) AS {cle}, "
                     f"countIf(properties.$web_vitals_{m}_value IS NOT NULL) AS mesures_{cle.split('_')[0]}"
                     for m, cle in WEB_VITALS)
    base = f"FROM events WHERE event = '$web_vitals' AND {w}"
    if par_chemin:
        return f"SELECT {_CHEMIN_SQL} AS chemin, count() AS mesures, {cols} {base} GROUP BY chemin ORDER BY mesures DESC LIMIT 10"
    return f"SELECT count() AS mesures, {cols} {base}"


def _sql_repartition(w: str, evenement: str, propriete: str) -> str:
    return (f"SELECT toString(properties.{propriete}) AS valeur, count() AS nombre, "
            f"count(DISTINCT distinct_id) AS visiteurs FROM events WHERE event = '{evenement}' AND {w} "
            "GROUP BY valeur ORDER BY nombre DESC LIMIT 20")


def _sql_erreurs_api(w: str) -> str:
    return ("SELECT toString(properties.chemin) AS chemin, toString(properties.statut) AS statut, count() AS nombre "
            f"FROM events WHERE event = 'erreur_api' AND {w} GROUP BY chemin, statut ORDER BY nombre DESC LIMIT 300")


def _sql_compte(w: str, evenement: str) -> str:
    return (f"SELECT count() AS nombre, count(DISTINCT distinct_id) AS visiteurs FROM events "
            f"WHERE event = '{evenement}' AND {w}")


def fusionne_erreurs_api(lignes: list[dict]) -> list[dict]:
    """Top 10 (chemin regroupé :id, statut) des `erreur_api`."""
    par: dict[tuple, dict] = {}
    for l in lignes:
        c, st = normalise_chemin(l.get("chemin")), l.get("statut")
        cible = par.setdefault((c, st), {"chemin": c, "statut": st, "nombre": 0})
        cible["nombre"] += _nombre(l.get("nombre")) or 0
    return sorted(par.values(), key=lambda l: -l["nombre"])[:10]


def _arrondit_vitals(l: dict) -> dict:
    return {k: (round(v, 3) if k == "cls" else round(v)) if isinstance(v, float) else v for k, v in l.items()}


def _sql_duree_mediane(w: str) -> str:
    return ("SELECT median(duree) AS mediane_s, count() AS sessions FROM ("
            "SELECT properties.$session_id AS session, dateDiff('second', min(timestamp), max(timestamp)) AS duree "
            f"FROM events WHERE {w} AND properties.$session_id IS NOT NULL GROUP BY session)")


ETAPES_LISTE_ATTENTE = ([("intro", "event = 'liste_attente_intro'")]
                        + [(f"ecran_{e}", f"event = 'liste_attente_question' AND properties.ecran = '{e}'")
                           for e in LISTE_ATTENTE_ECRANS]
                        + [("ticket", "event = 'liste_attente_ticket'")])
ETAPES_INSCRIPTION = [("page_inscription", f"{PAGE} AND properties.$pathname = '/inscription'"),
                      ("inscription_terminee", "event = 'inscription_terminee'")]
ETAPES_RESEAUX = [("debut", "event = 'compte_connexion_debut'"), ("connecte", "event = 'compte_connecte'"),
                  ("echec", "event = 'compte_connexion_echec'")]
ETAPES_PUBLICATION = [("page_nouvelle", f"{PAGE} AND properties.$pathname = '/nouvelle'"),
                      ("video_programmee", "event = 'video_programmee'")]


def _etapes(ligne: dict, noms: list[str]) -> list[dict]:
    premier = _nombre(ligne.get(noms[0])) if ligne else None
    out, precedent = [], None
    for nom in noms:
        n = _nombre(ligne.get(nom)) or 0 if ligne else 0
        out.append({"etape": nom, "visiteurs": n, "part_du_debut": _taux(n, premier),
                    "part_de_la_precedente": _taux(n, precedent) if precedent is not None else None})
        precedent = n
    return out


class _PostHog:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.url = f"{settings.POSTHOG_HOST.rstrip('/')}/api/projects/{settings.POSTHOG_PROJECT_ID}/query/"
        self.entetes = {"Authorization": f"Bearer {settings.POSTHOG_PERSONAL_API_KEY}"}
        self.limite = asyncio.Semaphore(3)              # PostHog limite les requêtes simultanées par projet

    async def requete(self, sql: str) -> list[dict]:
        async with self.limite:
            resp = await self.client.post(self.url, headers=self.entetes, json={
                "query": {"kind": "HogQLQuery", "query": sql}, "name": "cm-analytics"})
        corps = _verifie(resp, "PostHog")
        cols = corps.get("columns") or []
        return [dict(zip(cols, r)) for r in corps.get("results") or []]


async def _bloc(coro) -> Any:
    """Un bloc PostHog : son résultat, ou `{"erreur": ...}` sans casser les autres blocs."""
    try:
        return await coro
    except Exception as exc:                                    # noqa: BLE001
        return {"erreur": _message(exc)}


async def collecte_posthog(client: httpx.AsyncClient, debut: datetime, fin: datetime, now: datetime) -> dict:
    manque = [n for n in ("POSTHOG_PROJECT_ID", "POSTHOG_PERSONAL_API_KEY") if not getattr(settings, n)]
    if manque:
        return _non_configure(*manque)
    if not re.fullmatch(r"\d+", str(settings.POSTHOG_PROJECT_ID).strip()):
        return _indisponible("POSTHOG_PROJECT_ID invalide (un nombre attendu)")
    ph = _PostHog(client)
    w = _fenetre(debut, fin)

    async def resume(fenetre: str) -> dict:
        lignes = await ph.requete(_sql_resume(fenetre))
        return lignes[0] if lignes else {}

    async def chemins() -> dict:
        try:
            return {"top": await ph.requete(_sql_chemins(w))}
        except ErreurSource:
            # Repli : chemins bruts regroupés ici (visiteurs additionnés : un majorant).
            lignes = _fusionne(await ph.requete(_sql_chemins(w, normalise=False)), "chemin", ("pages_vues", "visiteurs"))
            return {"top": lignes[:20], "note": "visiteurs additionnés par chemin regroupé (majorant)"}

    async def entonnoir(etapes) -> dict:
        lignes = await ph.requete(_sql_entonnoir(w, etapes))
        return {"etapes": _etapes(lignes[0] if lignes else {}, [n for n, _ in etapes])}

    async def liste_attente() -> dict:
        bloc, actions = await asyncio.gather(entonnoir(ETAPES_LISTE_ATTENTE), ph.requete(_sql_actions_intro(w)))
        bloc["actions_intro"] = actions
        return bloc

    async def reseaux() -> dict:
        lignes = await ph.requete(_sql_entonnoir(w, ETAPES_RESEAUX, par="properties.plateforme"))
        par = [{"plateforme": l.get("groupe") or "(inconnue)", "debut": l.get("debut") or 0,
                "connecte": l.get("connecte") or 0, "echec": l.get("echec") or 0,
                "part_connecte": _taux(_nombre(l.get("connecte")), _nombre(l.get("debut")))} for l in lignes]
        return {"par_plateforme": par}

    async def frustration() -> dict:
        lignes = await ph.requete(_sql_frustration(w))
        out = {}
        for ev, cle in (("$rageclick", "clics_rageurs"), ("$dead_click", "clics_morts"), ("$exception", "exceptions")):
            siennes = [l for l in lignes if l.get("evenement") == ev]
            out[cle] = {"total": sum(_nombre(l.get("nombre")) or 0 for l in siennes),
                        "chemins": _fusionne(siennes, "chemin", ("nombre",))[:10]}
        return out

    async def duree() -> dict:
        lignes = await ph.requete(_sql_duree_mediane(w))
        l = lignes[0] if lignes else {}
        m = _nombre(l.get("mediane_s"))
        return {"mediane_s": round(m) if m is not None else None, "sessions": l.get("sessions")}

    async def vitesse_reelle() -> dict:
        tout, chemins_ = await asyncio.gather(ph.requete(_sql_web_vitals(w)), ph.requete(_sql_web_vitals(w, True)))
        return {"global": _arrondit_vitals(tout[0] if tout else {}),
                "par_chemin": [_arrondit_vitals(l) for l in chemins_]}

    async def site() -> dict:
        consentement, connexion, commentaires, brouillons, erreurs = await asyncio.gather(
            _bloc(ph.requete(_sql_repartition(w, "consentement", "choix"))),
            _bloc(ph.requete(_sql_repartition(w, "connexion", "methode"))),
            _bloc(ph.requete(_sql_repartition(w, "commentaire_action", "action"))),
            _bloc(ph.requete(_sql_compte(w, "brouillon_cree"))),
            _bloc(ph.requete(_sql_erreurs_api(w))))
        return {"consentement": consentement, "connexion_methodes": connexion, "commentaire_actions": commentaires,
                "brouillons_crees": brouillons[0] if isinstance(brouillons, list) and brouillons else brouillons,
                "erreurs_api": fusionne_erreurs_api(erreurs) if isinstance(erreurs, list) else erreurs}

    noms = ["total", "aujourd_hui", "par_jour", "chemins", "plateformes", "liste_attente", "inscription", "reseaux",
            "publication", "evenements", "frustration", "duree_session", "vitesse_reelle", "site"]
    resultats = await asyncio.gather(*(_bloc(c) for c in (
        resume(w), resume(_fenetre(fin, now)), ph.requete(_sql_par_jour(w)), chemins(),
        ph.requete(_sql_plateformes(w)), liste_attente(), entonnoir(ETAPES_INSCRIPTION), reseaux(),
        entonnoir(ETAPES_PUBLICATION), ph.requete(_sql_evenements(w)), frustration(), duree(), vitesse_reelle(),
        site())))
    out = dict(zip(noms, resultats))
    out["entonnoirs"] = {k: out.pop(k) for k in ("liste_attente", "inscription", "reseaux", "publication")}
    # Le bloc « site » rassemble ses propres erreurs : il ne compte pas ici.
    erreurs = [v for v in resultats[:-1] if isinstance(v, dict) and set(v) == {"erreur"}]
    if len(erreurs) == len(resultats) - 1:
        # Tout a échoué (clé refusée, hôte injoignable…) : la source entière est indisponible.
        return _indisponible(erreurs[0]["erreur"])
    return out


# --------------------------------------------------------------------------
# Microsoft Clarity (API Data Export)
# --------------------------------------------------------------------------

# Nom de la métrique (sans espaces ni casse) -> clé rendue.
CLARITY_METRIQUES = {
    "traffic": "sessions", "deadclickcount": "clics_morts", "rageclickcount": "clics_rageurs",
    "errorclickcount": "clics_en_erreur", "excessivescroll": "defilement_excessif",
    "quickbackclick": "retours_rapides", "scrolldepth": "profondeur_defilement",
    "scripterrorcount": "erreurs_js", "engagementtime": "temps_engagement",
}
# Champ principal d'une ligne (tri des URL), par ordre de préférence.
CLARITY_PRINCIPAUX = ("subTotal", "totalSessionCount", "sessionsCount", "averageScrollDepth", "activeTime",
                      "totalTime")

_clarity_cache: dict[int, tuple[float, dict]] = {}
_clarity_appels: dict[str, Any] = {"jour": None, "n": 0}


def _moyenne(champ: str) -> bool:
    c = champ.lower()
    return any(m in c for m in ("percentage", "average", "depth", "time"))


def compacte_metrique(info: list) -> dict:
    """Une métrique Clarity : total (sommes, ou moyennes pour les pourcentages, profondeurs et durées) + 10 URL
    les plus touchées."""
    lignes = []
    for row in info or []:
        if not isinstance(row, dict):
            continue
        url = next((v for k, v in row.items() if k.lower() == "url"), None)
        nums = {k: n for k, v in row.items() if k.lower() != "url" and (n := _nombre(v)) is not None}
        lignes.append((url, nums))
    champs = list(dict.fromkeys(k for _, nums in lignes for k in nums))
    principal = next((c for c in CLARITY_PRINCIPAUX if c in champs), champs[0] if champs else None)
    total = {}
    for c in champs:
        vals = [nums[c] for _, nums in lignes if c in nums]
        total[c] = round(sum(vals) / len(vals), 2) if _moyenne(c) else sum(vals)
    par_url = sorted((dict(url=u, **nums) for u, nums in lignes if u),
                     key=lambda l: -(l.get(principal) or 0) if principal else 0)[:10]
    return {"champ_principal": principal, "total": total, "par_url": par_url}


def compacte_clarity(corps: list) -> dict:
    out: dict[str, Any] = {}
    autres = []
    for m in corps or []:
        if not isinstance(m, dict):
            continue
        nom = str(m.get("metricName") or "")
        cle = CLARITY_METRIQUES.get(re.sub(r"[^a-z]", "", nom.lower()))
        if cle:
            out[cle] = compacte_metrique(m.get("information") or [])
        elif nom:
            autres.append(nom)
    if autres:
        out["autres_metriques"] = autres
    return out


async def collecte_clarity(client: httpx.AsyncClient, jours: int) -> dict:
    if not settings.CLARITY_EXPORT_TOKEN:
        return _non_configure("CLARITY_EXPORT_TOKEN")
    n = min(max(jours, 1), 3)
    deja = _clarity_cache.get(n)
    if deja and deja[0] > time.monotonic():
        return deja[1]
    aujourdhui = datetime.now(timezone.utc).date().isoformat()
    if _clarity_appels["jour"] != aujourdhui:
        _clarity_appels.update(jour=aujourdhui, n=0)
    if _clarity_appels["n"] >= CLARITY_MAX_PAR_JOUR:
        return _indisponible(f"quota Clarity du jour gardé en réserve ({CLARITY_MAX_PAR_JOUR} appels déjà faits)")
    _clarity_appels["n"] += 1
    resp = await client.get(CLARITY_URL, params={"numOfDays": n, "dimension1": "URL"},
                            headers={"Authorization": f"Bearer {settings.CLARITY_EXPORT_TOKEN}"})
    if resp.status_code == 429:
        raise ErreurSource("Clarity : quota du jour dépassé (HTTP 429)")
    corps = _verifie(resp, "Clarity")
    out = {"jours": n, "note": f"Clarity ne donne que les {24 * n} dernières heures (UTC)",
           "metriques": compacte_clarity(corps if isinstance(corps, list) else [])}
    _clarity_cache[n] = (time.monotonic() + CLARITY_CACHE_SECONDES, out)
    return out


# --------------------------------------------------------------------------
# Vitesse : Chrome UX Report (terrain) et PageSpeed Insights (labo)
# --------------------------------------------------------------------------

CRUX_METRIQUES = {
    "largest_contentful_paint": "lcp_ms", "interaction_to_next_paint": "inp_ms",
    "cumulative_layout_shift": "cls", "first_contentful_paint": "fcp_ms",
    "experimental_time_to_first_byte": "ttfb_ms", "time_to_first_byte": "ttfb_ms",
}
CRUX_HISTORIQUE = {"largest_contentful_paint": "lcp_ms", "interaction_to_next_paint": "inp_ms",
                   "cumulative_layout_shift": "cls"}
PAS_ASSEZ = {"note": "pas assez de trafic (CrUX n'a pas de données)"}

# Pages publiques (mesurables en labo par PageSpeed ; les autres demandent une connexion).
PAGES_PUBLIQUES = {"/", "/inscription", "/connexion", "/register", "/mot-de-passe-oublie", "/cgv",
                   "/mentions-legales", "/politique-ia", "/privacy", "/terms"}
PREFIXES_PUBLICS = ("/promo/", "/legal/", "/aide/blog")
REPLI_PUBLIQUES = ["/inscription", "/connexion"]


def _site() -> str:
    return settings.ANALYTICS_SITE_URL.rstrip("/")


def _google_entetes() -> dict:
    return {"X-Goog-Api-Key": settings.GOOGLE_API_KEY or ""}


def _date_crux(d: Optional[dict]) -> Optional[str]:
    try:
        return date(d["year"], d["month"], d["day"]).isoformat()
    except (TypeError, KeyError, ValueError):
        return None


def crux_metriques(record: dict) -> dict:
    out: dict[str, Any] = {}
    for nom, m in (record.get("metrics") or {}).items():
        cle = CRUX_METRIQUES.get(nom)
        if not cle or not isinstance(m, dict):
            continue
        hist = m.get("histogram") or []
        bon = _nombre(hist[0].get("density")) if hist and isinstance(hist[0], dict) else None
        out[cle] = {"p75": _nombre((m.get("percentiles") or {}).get("p75")),
                    "part_bon": round(bon, 3) if bon is not None else None}
    p = record.get("collectionPeriod") or {}
    out["periode"] = {"debut": _date_crux(p.get("firstDate")), "fin": _date_crux(p.get("lastDate"))}
    return out


async def _crux(client: httpx.AsyncClient, cible: dict) -> dict:
    resp = await client.post(CRUX_URL, headers=_google_entetes(), json=cible)
    if resp.status_code == 404:
        return dict(PAS_ASSEZ)
    return crux_metriques(_verifie(resp, "CrUX").get("record") or {})


async def _crux_historique(client: httpx.AsyncClient) -> dict:
    resp = await client.post(CRUX_HISTORY_URL, headers=_google_entetes(),
                             json={"origin": _site(), "metrics": list(CRUX_HISTORIQUE)})
    if resp.status_code == 404:
        return dict(PAS_ASSEZ)
    record = _verifie(resp, "CrUX historique").get("record") or {}
    periodes = [_date_crux((p or {}).get("lastDate")) for p in record.get("collectionPeriods") or []]
    series = {cle: ((record.get("metrics") or {}).get(nom) or {}).get("percentilesTimeseries", {}).get("p75s") or []
              for nom, cle in CRUX_HISTORIQUE.items()}
    semaines = []
    for i, fin in enumerate(periodes):
        semaines.append({"fin": fin, **{cle: _nombre(v[i]) if i < len(v) else None for cle, v in series.items()}})
    return {"formFactor": "tous", "semaines": semaines[-8:]}


def pagespeed_resume(corps: dict) -> dict:
    lr = corps.get("lighthouseResult") or {}
    audits = lr.get("audits") or {}
    score = ((lr.get("categories") or {}).get("performance") or {}).get("score")

    def val(aid):
        v = _nombre((audits.get(aid) or {}).get("numericValue"))
        return round(v, 3 if aid == "cumulative-layout-shift" else 0) if v is not None else None

    opportunites = []
    for aid, a in audits.items():
        if not isinstance(a, dict):
            continue
        details = a.get("details") or {}
        gain = _nombre(details.get("overallSavingsMs"))
        if gain is None:
            economies = a.get("metricSavings") or {}
            gain = max([_nombre(economies.get(k)) or 0 for k in ("LCP", "FCP", "TBT")] or [0])
        sc = a.get("score")
        if gain and gain > 0 and (sc is None or (_nombre(sc) or 0) < 0.9):
            opportunites.append({"id": aid, "titre": a.get("title"), "gain_ms": round(gain)})
    opportunites.sort(key=lambda o: -o["gain_ms"])
    return {"score": round(score * 100) if isinstance(score, (int, float)) else None,
            "lcp_ms": val("largest-contentful-paint"), "tbt_ms": val("total-blocking-time"),
            "cls": val("cumulative-layout-shift"), "opportunites": opportunites[:5]}


async def _pagespeed(client: httpx.AsyncClient, url: str) -> dict:
    resp = await client.get(PAGESPEED_URL, headers=_google_entetes(), timeout=DELAI_PAGESPEED,
                            params={"url": url, "strategy": "mobile", "category": "performance"})
    return pagespeed_resume(_verifie(resp, "PageSpeed"))


def _public(chemin: str) -> bool:
    return chemin in PAGES_PUBLIQUES or chemin.startswith(PREFIXES_PUBLICS)


async def _chemins_populaires(posthog: "asyncio.Future") -> list[str]:
    """Chemins les plus vus d'après PostHog, sans ceux à id ni ceux d'administration."""
    try:
        res = await posthog
        top = res.get("chemins", {}).get("top") or []
    except Exception:                                           # noqa: BLE001
        return []
    out = []
    for l in top if isinstance(top, list) else []:
        c = l.get("chemin") if isinstance(l, dict) else None
        if not c or not c.startswith("/") or ":id" in c or c.startswith("/admin") or c in out:
            continue
        out.append(c)
    return out


async def _sous(coro) -> dict:
    try:
        return await coro
    except Exception as exc:                                    # noqa: BLE001
        return {"erreur": _message(exc)}


async def collecte_vitesse(client: httpx.AsyncClient, posthog: "asyncio.Future") -> dict:
    if not settings.GOOGLE_API_KEY:
        return _non_configure("GOOGLE_API_KEY")
    site = _site()

    async def par_pages() -> tuple[list, list]:
        chemins = await _chemins_populaires(posthog)
        crux_urls = chemins[:5]
        publiques = [c for c in chemins if c != "/" and _public(c)][:2]
        if not chemins:
            publiques = REPLI_PUBLIQUES
        crux = await asyncio.gather(*(_sous(_crux(client, {"url": site + c})) for c in crux_urls))
        labo = await asyncio.gather(*(_sous(_pagespeed(client, site + c)) for c in publiques))
        return ([{"chemin": c, **r} for c, r in zip(crux_urls, crux)],
                [{"chemin": c, **r} for c, r in zip(publiques, labo)])

    phone, desktop, historique, accueil, (pages, labo_pages) = await asyncio.gather(
        _sous(_crux(client, {"origin": site, "formFactor": "PHONE"})),
        _sous(_crux(client, {"origin": site, "formFactor": "DESKTOP"})),
        _sous(_crux_historique(client)),
        _sous(_pagespeed(client, site + "/")),
        par_pages())
    labo = [{"chemin": "/", **accueil}, *labo_pages]
    tous = [phone, desktop, historique, *pages, *labo]
    if all(set(r) - {"chemin"} == {"erreur"} for r in tous):
        return _indisponible(phone.get("erreur") or "erreur")
    return {"origine": {"url": site, "telephone": phone, "ordinateur": desktop, "historique": historique},
            "pages": pages, "labo": labo}


# --------------------------------------------------------------------------
# Google Search Console (compte de service)
# --------------------------------------------------------------------------

_gsc_jeton: dict[str, Any] = {}
_gsc_verrou: Optional[asyncio.Lock] = None


def _gsc_cle() -> Optional[dict]:
    """Clé du compte de service : GSC_SERVICE_ACCOUNT_JSON (base64, ou JSON brut) sinon GSC_SERVICE_ACCOUNT_FILE."""
    brut = settings.GSC_SERVICE_ACCOUNT_JSON
    if brut:
        brut = brut.strip()
        try:
            data = json.loads(brut if brut.startswith("{") else base64.b64decode(brut))
        except (ValueError, TypeError):
            raise ErreurSource("GSC_SERVICE_ACCOUNT_JSON illisible (base64 d'un JSON de compte de service attendu)")
    elif settings.GSC_SERVICE_ACCOUNT_FILE:
        try:
            data = json.loads(Path(settings.GSC_SERVICE_ACCOUNT_FILE).read_text())
        except (OSError, ValueError):
            raise ErreurSource("GSC_SERVICE_ACCOUNT_FILE illisible")
    else:
        return None
    if not isinstance(data, dict) or not data.get("client_email") or not data.get("private_key"):
        raise ErreurSource("la clé Search Console n'est pas une clé de compte de service")
    return data


async def _gsc_acces(client: httpx.AsyncClient, cle: dict) -> str:
    global _gsc_verrou
    if _gsc_verrou is None:
        _gsc_verrou = asyncio.Lock()
    async with _gsc_verrou:
        if (_gsc_jeton.get("valeur") and _gsc_jeton.get("email") == cle["client_email"]
                and _gsc_jeton.get("exp", 0) - 120 > time.time()):
            return _gsc_jeton["valeur"]
        now = int(time.time())
        try:
            assertion = jwt.encode({"iss": cle["client_email"], "scope": GSC_SCOPE, "aud": GOOGLE_TOKEN_URL,
                                    "iat": now, "exp": now + 3600}, cle["private_key"], algorithm="RS256",
                                   headers={"kid": cle["private_key_id"]} if cle.get("private_key_id") else None)
        except Exception:                                       # noqa: BLE001 — ne jamais montrer la clé
            raise ErreurSource("clé privée du compte de service illisible")
        resp = await client.post(GOOGLE_TOKEN_URL, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        corps = _verifie(resp, "Google OAuth")
        if not corps.get("access_token"):
            raise ErreurSource("Google OAuth : pas de jeton dans la réponse")
        _gsc_jeton.update(valeur=corps["access_token"], email=cle["client_email"],
                          exp=now + int(corps.get("expires_in") or 3600))
        return _gsc_jeton["valeur"]


def _gsc_ligne(r: dict) -> dict:
    return {"cle": (r.get("keys") or [None])[0], "clics": r.get("clicks", 0), "impressions": r.get("impressions", 0),
            "ctr": round(r.get("ctr") or 0, 4), "position": round(r.get("position") or 0, 1)}


async def collecte_recherche(client: httpx.AsyncClient, jours: int, now: datetime) -> dict:
    cle = _gsc_cle()
    if cle is None:
        return _non_configure("GSC_SERVICE_ACCOUNT_JSON ou GSC_SERVICE_ACCOUNT_FILE")
    jeton = await _gsc_acces(client, cle)
    n = max(jours, 7)
    fin = now.astimezone(PARIS).date() - timedelta(days=2)
    debut = fin - timedelta(days=n - 1)
    url = GSC_URL.format(site=quote(settings.GSC_SITE_URL, safe=""))
    filtre = [{"filters": [{"dimension": "page", "operator": "includingRegex",
                            "expression": "^" + re.escape(_site() + "/")}]}]

    async def requete(dimensions: list[str], limite: int) -> list[dict]:
        corps = {"startDate": debut.isoformat(), "endDate": fin.isoformat(), "dimensions": dimensions,
                 "rowLimit": limite, "dimensionFilterGroups": filtre}
        resp = await client.post(url, headers={"Authorization": f"Bearer {jeton}"}, json=corps)
        return _verifie(resp, "Search Console").get("rows") or []

    totaux, requetes, pages, pays, appareils = await asyncio.gather(
        requete([], 1), requete(["query"], 20), requete(["page"], 20), requete(["country"], 10),
        requete(["device"], 5))
    t = totaux[0] if totaux else {}
    return {"periode": {"debut": debut.isoformat(), "fin": fin.isoformat(), "jours": n},
            "note": "Search Console a 2 à 3 jours de retard : période décalée, 7 jours au moins",
            "total": {"clics": t.get("clicks", 0), "impressions": t.get("impressions", 0),
                      "ctr": round(t.get("ctr") or 0, 4), "position": round(t.get("position") or 0, 1)},
            "requetes": [_gsc_ligne(r) for r in requetes], "pages": [_gsc_ligne(r) for r in pages],
            "pays": [_gsc_ligne(r) for r in pays], "appareils": [_gsc_ligne(r) for r in appareils]}


# --------------------------------------------------------------------------
# Assemblage et cache
# --------------------------------------------------------------------------

_cache: dict[int, tuple[float, dict]] = {}
_verrous: dict[int, asyncio.Lock] = {}


def vide_cache() -> None:
    """Oublie les résultats gardés (tests)."""
    _cache.clear()
    _verrous.clear()
    _clarity_cache.clear()
    _clarity_appels.update(jour=None, n=0)
    _gsc_jeton.clear()


session_factory = AsyncSessionLocal


async def collecte_stockage() -> dict:
    from src.services import cm_media_quota
    if not cm_media_quota.enabled():          # magasin local : aucun objet au registre
        return cm_media_quota.storage_summary(0, 0)
    async with session_factory() as db:
        return await cm_media_quota.media_storage(db)


async def collecte(jours: int, maintenant: Optional[datetime] = None) -> dict:
    debut, fin, now = periode(jours, maintenant)
    async with _client() as client:
        posthog = asyncio.ensure_future(_protege(collecte_posthog(client, debut, fin, now), DELAI_SOURCE))
        clarity, vitesse, recherche, stockage = await asyncio.gather(
            _protege(collecte_clarity(client, jours), DELAI_SOURCE),
            _protege(collecte_vitesse(client, posthog), DELAI_VITESSE),
            _protege(collecte_recherche(client, jours, now), DELAI_SOURCE),
            _protege(collecte_stockage(), DELAI_STOCKAGE))
        posthog_res = await posthog
    return {"periode": {"debut": debut.isoformat(), "fin": fin.isoformat(), "jours": jours},
            "posthog": posthog_res, "clarity": clarity, "vitesse": vitesse, "recherche": recherche,
            "media_storage": stockage, "genere_le": now.isoformat(timespec="seconds")}


async def analytics(jours: int) -> dict:
    """Le bilan des `jours` derniers jours (1 à 28), gardé 10 min."""
    jours = max(1, min(JOURS_MAX, int(jours)))
    deja = _cache.get(jours)
    if deja and deja[0] > time.monotonic():
        return deja[1]
    verrou = _verrous.setdefault(jours, asyncio.Lock())
    async with verrou:
        deja = _cache.get(jours)
        if deja and deja[0] > time.monotonic():
            return deja[1]
        res = await collecte(jours)
        _cache[jours] = (time.monotonic() + CACHE_SECONDES, res)
        return res
