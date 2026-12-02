"""Réponses automatiques par mot-clé (onglet Commentaires → Mot-clé).

Une règle = des mots (BETA, bêta…), des variantes du message privé ({pseudo} = la personne) et de la réponse
publique (facultative), chacune tirée au hasard,
les comptes et groupes de comptes visés (toujours choisis : jamais « tous les comptes ») et un interrupteur « Auto ». Un commentaire correspond quand il contient l'un des mots
en mot entier, sans tenir compte des majuscules ni des accents : « BETA », « beta », « Bêta », « je veux la bêta ! »
correspondent à BETA ; « alphabetaxx » non.

Auto : dès l'arrivée du commentaire (webhook Instagram → ig_live.sync_comments), et à chaque tour de la tâche
planifiée (cm_jobs) en repli, chaque personne qui a écrit le mot dans les 7 derniers jours
(fenêtre de la réponse privée Instagram) reçoit le message, une seule fois par règle (cm_keyword_sends), puis la
réponse publique. Un envoi refusé est noté et n'est pas retenté : la personne reste dans la liste à contacter à la main.

Depuis le 02/12/2026 :
- `match` : « word » (défaut, ci-dessus) ou « exact » : le commentaire, sans @mentions, émojis, ponctuation ni formules
  de politesse (please, pls, plz, svp, stp, por favor, bitte, thanks), EST l'un des mots (« SHEET », « Sheet please »,
  « @compte SHEET » ; pas « what is this sheet music » ni « I have actual sheet, its different ») ;
- `flags` : la règle se déclenche aussi sur un commentaire qui porte l'une de ces étiquettes (mots OU étiquette) ;
- références : les messages citent {url_music}… (services/cm_references) ; sans valeur pour la publication du
  commentaire, la variante n'est pas utilisable ; aucune variante utilisable : rien n'est envoyé, aucun envoi noté
  (la règle enverra dès que la valeur sera posée, dans les 7 jours) ;
- `per_post` : une fois par personne ET par publication ;
- un commentaire dont les étiquettes disent « personne ne répond » (reply_mode never) n'est jamais envoyé ;
- liens music.chapote.fr du message privé : un code de suivi ?b=… propre à la personne, déclaré dans la boutique à
  l'envoi (tracked_message ; l'aperçu et la liste à la main montrent le lien de la vidéo).
"""
import logging
import random
import re
import unicodedata
from datetime import timedelta
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordRule, CmKeywordSend, InstagramAccount
from src.services import cm_inbox as inbox
from src.services import cm_references as refs_svc
from src.services import cm_service as cm

# Fonction propre à Instagram (adaptateur : supports_keywords) : les filtres « instagram » de ce module restent
# littéraux (contrat du registre, cm_keywords:121/170 ; ig.conversation_with est hors interface).

logger = logging.getLogger("cm.keywords")

MAX_RULES = 20
MAX_WORDS = 10
MAX_VARIANTS = 10
SENDS_PER_TICK = 30          # par tour (1 min) et pour toute l'instance : Instagram n'aime pas les rafales
AUTO_SYNC_EVERY = timedelta(minutes=5)
SCAN_CHUNK = 200             # commentaires lus par tranche (les écartés ne comptent pas dans la limite)


def fold(s: str) -> str:
    """Minuscules, sans accents (é → e, œ reste œ), espaces simplifiés."""
    s = unicodedata.normalize("NFKD", s or "").casefold()
    return re.sub(r"\s+", " ", "".join(ch for ch in s if not unicodedata.combining(ch))).strip()


def clean_words(words: Iterable[str]) -> list[str]:
    out, seen = [], set()
    for w in words or []:
        w = re.sub(r"\s+", " ", str(w or "")).strip()
        if len(w) < 2 or fold(w) in seen:
            continue
        seen.add(fold(w))
        out.append(w[:40])
    return out[:MAX_WORDS]


def _pattern(words: Iterable[str]) -> Optional[re.Pattern]:
    parts = [re.escape(fold(w)) for w in words if fold(w)]
    if not parts:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(parts, key=len, reverse=True)) + r")(?!\w)")


def matches(text: Optional[str], words: Iterable[str]) -> bool:
    p = _pattern(words)
    return bool(p and text and p.search(fold(text)))


MATCH_MODES = ("word", "exact")
POLITE = ("please", "pls", "plz", "svp", "stp", "por favor", "bitte", "thanks")
_POLITE_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(POLITE, key=len, reverse=True)) + r")(?!\w)")


def bare(text: Optional[str]) -> str:
    """Texte réduit pour la correspondance exacte : replié (casse, accents), sans @mentions, émojis, ponctuation ni
    formules de politesse."""
    t = fold(text or "")
    t = re.sub(r"@[\w.]+", " ", t)
    t = re.sub(r"[^\w\s]|_", " ", t)
    t = _POLITE_RE.sub(" ", re.sub(r"\s+", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def matches_exact(text: Optional[str], words: Iterable[str]) -> bool:
    t = bare(text)
    return bool(t) and t in {bare(w) for w in words or [] if bare(w)}


def matches_rule(text: Optional[str], r: CmKeywordRule) -> bool:
    """Les mots de la règle, selon son mode (word : mot entier ; exact : tout le commentaire)."""
    words = r.words or []
    if not words:
        return False
    return matches_exact(text, words) if (r.match or "word") == "exact" else matches(text, words)


def sql_prefilter(words: Iterable[str]):
    """Filtre SQL large (contient l'un des mots, sans accents ni casse) ; `matches` fait le tri fin (mot entier)."""
    from src.services import cm_paging as paging
    conds = [func.unaccent(CmComment.text).ilike(func.unaccent(paging.like(w)), escape="\\") for w in words]
    return or_(*conds) if conds else None


def render(template: Optional[str], author: Optional[str], refs: Optional[dict] = None) -> Optional[str]:
    """{pseudo} = la personne (sans @) ; {cle} = référence de la publication (None si elle manque)."""
    return refs_svc.render(template, author, refs)


def clean_variants(items: Iterable[str], size: int) -> list[str]:
    out = []
    for x in items or []:
        x = str(x or "").strip()[:size]
        if x and x not in out:
            out.append(x)
    return out[:MAX_VARIANTS]


DM_MAX, PUBLIC_MAX = 1000, 300


def usable(variants: Optional[list[str]], author: Optional[str], refs: Optional[dict] = None,
           size: Optional[int] = None) -> list[str]:
    """Variantes rendues utilisables : toutes leurs références ont une valeur, et pas trop longues une fois rendues."""
    out = []
    for x in variants or []:
        if not x:
            continue
        t = render(x, author, refs)
        if t and (size is None or len(t) <= size):
            out.append(t)
    return out


def pick(variants: Optional[list[str]], author: Optional[str], refs: Optional[dict] = None,
         size: Optional[int] = None) -> Optional[str]:
    """Une variante utilisable tirée au hasard (None : aucune)."""
    v = usable(variants, author, refs, size)
    return random.choice(v) if v else None


def missing_refs(variants: Optional[list[str]], refs: Optional[dict]) -> list[str]:
    """Références citées par les variantes et sans valeur (dans l'ordre)."""
    out: list[str] = []
    for x in variants or []:
        for k in refs_svc.missing_in(x, refs):
            if k not in out:
                out.append(k)
    return out


def author_key(c: CmComment) -> str:
    return str(c.author_id or (c.author or "").lower() or f"c{c.id}")[:150]


def scope_key(r: CmKeywordRule, c: CmComment) -> str:
    """Portée d'un envoi : '' (une fois par personne) ; règle par publication : le média du commentaire."""
    return (c.media_id or "")[:100] if r.per_post else ""


def rule_keys(r: CmKeywordRule) -> list[str]:
    """Références citées par les messages de la règle."""
    return refs_svc.ref_keys_of([*(r.messages or []), *(r.public_replies or []), *(r.public_replies_new or [])])


def rule_out(r: CmKeywordRule, stats: Optional[dict] = None) -> dict:
    s = stats or {}
    return {"id": r.id, "words": r.words or [], "match": r.match or "word", "flags": r.flags or [],
            "per_post": bool(r.per_post), "references": rule_keys(r),
            "messages": r.messages or [], "public_replies": r.public_replies or [],
            "public_replies_new": r.public_replies_new or [],
            "accounts": r.accounts or [], "groups": r.groups or [], "auto": bool(r.auto), "sent": s.get("sent", 0), "failed": s.get("failed", 0),
            "last_sent_at": s.get("last"), "created_at": cm.iso(r.created_at)}


async def stats(db: AsyncSession, rule_ids: list[int]) -> dict[int, dict]:
    if not rule_ids:
        return {}
    rows = (await db.execute(select(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None), func.count(), func.max(CmKeywordSend.sent_at))
                             .where(CmKeywordSend.rule_id.in_(rule_ids))
                             .group_by(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None)))).all()
    out: dict[int, dict] = {}
    for rid, ok, n, last in rows:
        d = out.setdefault(rid, {"sent": 0, "failed": 0, "last": None})
        d["sent" if ok else "failed"] += n
        if ok and last:
            d["last"] = cm.iso(last)
    return out


async def rule_accounts(db: AsyncSession, r: CmKeywordRule) -> list[InstagramAccount]:
    """Comptes Instagram actifs visés par la règle : ceux qu'elle coche, plus ceux de ses groupes (lus à chaque fois :
    un compte ajouté au groupe est visé, un compte retiré ne l'est plus). Rien de coché : aucun compte."""
    keep = {str(k) for k in (r.accounts or [])}
    gids = [int(g) for g in (r.groups or []) if str(g).isdigit()]
    if gids:
        from src.models.cm import CmGroup, CmGroupAccount
        rows = (await db.execute(select(CmGroupAccount.account_id).join(CmGroup, CmGroup.id == CmGroupAccount.group_id).where(
            CmGroupAccount.group_id.in_(gids), CmGroupAccount.platform == "instagram",
            CmGroup.organization_id == r.organization_id if r.organization_id else CmGroup.owner_user_id == r.owner_user_id))).scalars().all()
        keep |= {f"instagram:{a}" for a in rows}
    if not keep:
        return []
    q = select(InstagramAccount).where(InstagramAccount.revoked_at.is_(None),
                                       InstagramAccount.organization_id == r.organization_id if r.organization_id
                                       else InstagramAccount.owner_user_id == r.owner_user_id)
    return [a for a in (await db.execute(q)).scalars().all() if f"instagram:{a.id}" in keep]


def sql_trigger(r: CmKeywordRule):
    """Filtre SQL large du déclencheur : contient l'un des mots, OU porte l'une des étiquettes de la règle."""
    from src.services import cm_flags
    conds = []
    pre = sql_prefilter(r.words or [])
    if pre is not None:
        conds.append(pre)
    if r.flags:
        conds.append(cm_flags.has_flags(list(r.flags)))
    return or_(*conds) if conds else None


class Scan:
    """Résultat d'un passage d'une règle : `ok` = [(commentaire, compte, références, message)] à envoyer maintenant ;
    `skipped` = [(commentaire, raison)] : missing_reference:<clé> | reply_never | already_sent."""

    def __init__(self):
        self.ok: list[tuple] = []
        self.skipped: list[tuple] = []


async def scan(db: AsyncSession, r: CmKeywordRule, limit: int = 100, *,
               comment_ids: Optional[list[int]] = None) -> Scan:
    """Commentaires pas encore traités, de moins de 7 jours, qui déclenchent la règle (mots selon son mode, ou étiquette),
    une ligne par personne (et par publication si per_post), personnes déjà contactées exclues, commentaires « never »
    exclus, message rendu avec les références de la publication (sans valeur : écarté AVANT de compter dans `limit`,
    pour ne pas affamer les autres). `comment_ids` : seulement ceux-là (état d'une page de commentaires)."""
    from src.services import cm_flags
    out = Scan()
    accs = {a.id: a for a in await rule_accounts(db, r)}
    trigger = sql_trigger(r)
    if not accs or trigger is None:
        return out
    since = utcnow() - timedelta(days=inbox.PRIVATE_REPLY_DAYS) + timedelta(minutes=5)
    base = select(CmComment).where(
        CmComment.platform == "instagram", CmComment.account_id.in_(list(accs)), CmComment.parent_external_id.is_(None),
        CmComment.status == "new", CmComment.private_replied_at.is_(None), _no_pending(),
        # Déjà traité sur la plateforme par un agent (jeton de service : le statut reste « new ») : masqué, répondu.
        CmComment.replied_at.is_(None),
        or_(CmComment.agent_action.is_(None), CmComment.agent_action.not_in(inbox.AGENT_STRONG)),
        CmComment.published_at >= since, trigger)
    if comment_ids is not None:
        base = base.where(CmComment.id.in_(comment_ids or [-1]))
    done = await _done_keys(db, r)
    keys = rule_keys(r)
    seen: set = set()
    after = None
    while True:
        stmt = base
        if after is not None:
            stmt = stmt.where(tuple_(CmComment.published_at, CmComment.id) > tuple_(*after))
        stmt = stmt.order_by(CmComment.published_at.asc(), CmComment.id.asc())
        if comment_ids is None:
            stmt = stmt.limit(SCAN_CHUNK)
        rows = (await db.execute(stmt)).scalars().all()
        if not rows:
            return out
        after = (rows[-1].published_at, rows[-1].id)
        ids = [c.id for c in rows]
        flagged = await cm_flags.flagged_with(db, ids, r.flags or [])
        modes = await cm_flags.reply_modes(db, ids)
        values = await refs_svc.resolve(db, rows, keys) if keys else {}
        for c in rows:
            acc = accs[c.account_id]
            if not (c.id in flagged or matches_rule(c.text, r)):
                continue
            if (c.author or "").lstrip("@").lower() == (acc.username or "").lstrip("@").lower():
                continue                                   # le compte lui-même
            k = (c.account_id, author_key(c), scope_key(r, c))
            if k in done:
                out.skipped.append((c, "already_sent"))
                continue
            if k in seen:
                continue
            if modes.get(c.id) == "never":
                out.skipped.append((c, "reply_never"))
                continue
            vals = values.get(c.id, {})
            msg = pick(r.messages, c.author, vals, DM_MAX)
            if msg is None:
                miss = missing_refs(r.messages, vals)
                out.skipped.append((c, f"missing_reference:{miss[0]}" if miss else "message_too_long"))
                continue
            seen.add(k)
            out.ok.append((c, acc, vals, msg))
            if comment_ids is None and len(out.ok) >= limit:
                return out
        if comment_ids is not None or len(rows) < SCAN_CHUNK:
            return out


async def _done_keys(db: AsyncSession, r: CmKeywordRule) -> set[tuple]:
    """Envois déjà notés pour cette règle, dans la portée ACTUELLE de la règle (per_post a pu changer depuis) :
    une fois par personne → (compte, personne, '') pour tout envoi, quelle que soit sa portée ; par publication →
    (compte, personne, média), le média d'un ancien envoi « une fois par personne » étant celui de son commentaire."""
    from src.models.cm import CmComment as C
    rows = (await db.execute(
        select(CmKeywordSend.account_id, CmKeywordSend.author_key, CmKeywordSend.scope_key, C.media_id)
        .outerjoin(C, C.id == CmKeywordSend.comment_id).where(CmKeywordSend.rule_id == r.id))).all()
    if not r.per_post:
        return {(a, k, "") for a, k, _sk, _m in rows}
    return {(a, k, sk or (m or "")[:100]) for a, k, sk, m in rows}


def _no_pending():
    """Pas d'action en file pour la routine (colonne JSON : NULL SQL ou null JSON, posé quand l'action est faite)."""
    from sqlalchemy import Text, cast
    return func.coalesce(cast(CmComment.pending_action, Text), "null") == "null"


async def candidates(db: AsyncSession, r: CmKeywordRule, limit: int = 100) -> list[tuple[CmComment, InstagramAccount]]:
    """Commentaires à envoyer maintenant pour cette règle (voir scan)."""
    return [(c, acc) for c, acc, _v, _m in (await scan(db, r, limit)).ok]


async def first_contact(db: AsyncSession, acc: InstagramAccount, c: CmComment) -> Optional[bool]:
    """True : la personne n'a jamais écrit au compte (le message privé arrivera dans ses « demandes de messages ») ;
    False : elle lui a déjà écrit (conversation acceptée) ; None : on ne sait pas (routine, API indisponible)."""
    if not c.author_id or getattr(acc, "mode", None) != "api" or not inbox.capabilities("instagram", acc).get("messages"):
        return None
    try:
        from src.services import instagram_service as ig
        convs = await ig.conversation_with(await ig.valid_token(db, acc), acc.ig_user_id, c.author_id)
    except Exception as e:                          # réseau, permission… : on ne sait pas
        logger.info("cm : conversation avec %s non lue (%s)", c.author_id, type(e).__name__)
        return None
    me = {str(acc.ig_user_id), str(getattr(acc, "ig_app_user_id", "") or "")}
    for cv in convs:
        for m in ((cv.get("messages") or {}).get("data") or []):
            if str((m.get("from") or {}).get("id")) not in me:
                return False                        # la personne a déjà écrit au compte : la conversation est acceptée
    return True


def public_for(r: CmKeywordRule, first: Optional[bool]) -> list[str]:
    """Premier contact (ou inconnu) : les variantes « demandes de messages » si la règle en a ; sinon les autres."""
    if first is not False and r.public_replies_new:
        return r.public_replies_new
    return r.public_replies or []


# --------------------------------------------------------------------------
# Liens music.chapote.fr : un code de suivi par personne (?b=…), déclaré dans la boutique
# --------------------------------------------------------------------------

TRACK_SOURCE = "cm_rule"
_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_URL_TRAIL = ".,;:!?)]}»…'\""


def music_host() -> str:
    """Hôte du site de partitions (settings.MUSIC_URL), en minuscules ; '' si non configuré."""
    from urllib.parse import urlsplit
    from src.core.config import settings
    try:
        return (urlsplit(settings.MUSIC_URL or "").netloc or "").lower()
    except ValueError:
        return ""


def _music_urls(text: Optional[str]) -> list[tuple[int, int]]:
    """Positions (début, fin) des liens du site de partitions dans le texte (ponctuation finale exclue)."""
    from urllib.parse import urlsplit
    host = music_host()
    out = []
    if not host or not text:
        return out
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(_URL_TRAIL)
        try:
            if (urlsplit(url).netloc or "").lower() == host:
                out.append((m.start(), m.start() + len(url)))
        except ValueError:
            continue
    return out


def with_track_code(url: str, code: str) -> str:
    """Le lien avec ?b=<code> (le b= existant remplacé, sinon ajouté) ; les autres paramètres (code=…, i=…) et le
    fragment restent tels quels."""
    base, hash_, frag = url.partition("#")
    path, q, query = base.partition("?")
    parts = [x for x in query.split("&") if x] if q else []
    done, out = False, []
    for x in parts:
        if x == "b" or x.startswith("b="):
            if not done:
                out.append(f"b={code}")
                done = True
            continue
        out.append(x)
    if not done:
        out.append(f"b={code}")
    return f"{path}?{'&'.join(out)}" + (hash_ + frag if hash_ else "")


def track_music_links(text: Optional[str], code: str) -> Optional[str]:
    """Le texte avec ce code de suivi dans chaque lien du site de partitions (les autres liens ne changent pas)."""
    spans = _music_urls(text)
    if not spans:
        return text
    out, last = [], 0
    for a, b in spans:
        out.append(text[last:a])
        out.append(with_track_code(text[a:b], code))
        last = b
    out.append(text[last:])
    return "".join(out)


async def sheet_ref_of(db: AsyncSession, c: CmComment) -> Optional[str]:
    """Référence (« compte/id ») de la publication cm du commentaire, celle de la publication principale pour une
    version d'essai (= source_ref de la partition) ; None pour un média sans publication cm."""
    if not c.media_id:
        return None
    from src.models.cm import CmPost
    pid = (await refs_svc.posts_of_media(db, {(c.platform, c.account_id, c.media_id)})).get(
        (c.platform, c.account_id, c.media_id))
    if pid is None:
        return None
    ref, parent = (await db.execute(select(CmPost.ref, CmPost.variant_of).where(CmPost.id == pid))).one()
    if parent is not None:
        ref = (await db.execute(select(CmPost.ref).where(CmPost.id == parent))).scalar_one_or_none() or ref
    return (ref or "")[:120] or None


async def shop_drawer(db: AsyncSession, r: CmKeywordRule) -> bool:
    """La règle est dans un tiroir de la boutique (music.chapote.fr n'a qu'un propriétaire) : tiroir personnel d'un
    super-admin, ou organisation de settings.MUSIC_CM_ORG_IDS. Les autres tiroirs (autres clients de cm, accès
    partagés) n'écrivent jamais dans music_track_links."""
    from src.core.config import settings
    from src.models.user import User
    if r.owner_user_id is not None:
        u = await db.get(User, r.owner_user_id)
        return bool(u is not None and u.is_superadmin)
    orgs = {x.strip() for x in (settings.MUSIC_CM_ORG_IDS or "").split(",") if x.strip()}
    return r.organization_id is not None and str(r.organization_id) in orgs


async def _reload(db: AsyncSession, *objs) -> None:
    """Après un rollback (qui expire tout) : les objets relus, pour que l'appelant puisse encore envoyer."""
    for o in objs:
        await db.refresh(o)


async def tracked_message(db: AsyncSession, r: CmKeywordRule, send: CmKeywordSend, c: CmComment,
                          acc: InstagramAccount, message: str) -> str:
    """Message privé dont les liens music.chapote.fr portent un code de suivi propre à la personne (?b=…), déclaré
    dans la boutique comme POST /api/music/ingest/links (pseudo, source « cm_rule », référence de la publication) et
    gardé sur la ligne d'envoi (un envoi repris réutilise son code). Message inchangé (lien de la vidéo) : sans lien
    de la boutique, règle hors tiroir de la boutique (shop_drawer), message qui dépasserait DM_MAX avec le code, ou
    déclaration impossible (le message n'est jamais bloqué). Après un échec en base, r, c et acc sont relus."""
    if not _music_urls(message):
        return message
    rule_id = send.rule_id
    from src.models.music import MusicTrackLink
    from src.services import music_service as ms
    try:
        if not await shop_drawer(db, r):
            return message
        # Le code a toujours la même longueur : la limite d'Instagram se vérifie avant de déclarer quoi que ce soit.
        if len(track_music_links(message, "0" * len(send.tracking_code or ms.new_track_code()))) > DM_MAX:
            logger.info("cm : mot-clé %s, message trop long avec le code de suivi ; lien de la vidéo envoyé", rule_id)
            return message
        # SAVEPOINT : un échec n'annule que la déclaration, pas les objets déjà lus par l'appelant.
        async with db.begin_nested():
            code = send.tracking_code
            if not code:
                code = ms.new_track_code()
                for _ in range(5):                   # déjà pris (très rare) : un autre
                    if await db.get(MusicTrackLink, code) is None:
                        break
                    code = ms.new_track_code()
            if await ms.register_track_link(db, code, (c.author or "").lstrip("@") or None, TRACK_SOURCE,
                                            await sheet_ref_of(db, c)) is None:
                raise ValueError("code de suivi invalide")
            send.tracking_code = code
        await db.commit()                            # déclaré avant d'envoyer
    except Exception as e:
        logger.warning("cm : code de suivi du mot-clé %s non déclaré (%s) ; lien de la vidéo envoyé",
                       rule_id, type(e).__name__)
        try:
            await db.commit()                        # savepoint annulé : termine la transaction (rien d'écrit)
        except Exception:
            await db.rollback()
            await _reload(db, r, c, acc)
        return message
    return track_music_links(message, code)


async def send_one(db: AsyncSession, r: CmKeywordRule, c: CmComment, acc: InstagramAccount,
                   refs: Optional[dict] = None) -> Optional[str]:
    """Réponse privée puis réponse publique ; l'envoi est noté (une fois par personne, et par publication si
    per_post). `refs` : références de la publication (relues si absentes). Renvoie l'erreur, sinon None. Message
    impossible (référence sans valeur) : rien n'est envoyé ni noté."""
    if refs is None:
        keys = rule_keys(r)
        refs = (await refs_svc.resolve(db, [c], keys)).get(c.id, {}) if keys else {}
    message = pick(r.messages, c.author, refs, DM_MAX)
    if message is None:
        return "missing_reference"
    send = CmKeywordSend(rule_id=r.id, comment_id=c.id, platform=c.platform, account_id=c.account_id,
                         author_key=author_key(c), author=c.author, scope_key=scope_key(r, c), sent_at=utcnow())
    db.add(send)
    try:
        await db.commit()                           # réservé avant d'envoyer : jamais deux messages à la même personne
    except IntegrityError:                          # webhook et tâche planifiée en même temps : l'autre envoie
        await db.rollback()
        return None
    send_id = send.id
    message = await tracked_message(db, r, send, c, acc, message)   # lien music.chapote.fr : code propre à la personne
    err = None
    first = await first_contact(db, acc, c)          # avant l'envoi : après, la conversation existe
    try:
        await inbox.act(db, c, acc, "private_reply", message, r.created_by_user_id, via=f"rule:{r.id}")
    except HTTPException as e:
        d = e.detail
        err = (d.get("message") if isinstance(d, dict) else str(d))[:500]
    except Exception as e:                          # réseau, jeton… : noté, pas retenté
        err = type(e).__name__
    public = pick(public_for(r, first), c.author, refs, PUBLIC_MAX)
    if err is None and public and not c.pending_action:
        # Compte « routine » : une seule action en file par commentaire (la réponse privée) ; sinon réponse publique.
        try:
            await inbox.act(db, c, acc, "reply", public, r.created_by_user_id, via=f"rule:{r.id}")
        except Exception as e:
            logger.info("cm : réponse publique du mot-clé %s non envoyée (%s)", r.id, type(e).__name__)
            await db.rollback()
    await db.rollback()
    row = await db.get(CmKeywordSend, send_id)
    if row is not None:
        row.error, row.first_contact = err, first
    await db.commit()
    return err


async def auto_due(db: AsyncSession, account_ids: Optional[set[int]] = None) -> None:
    """Envoie les réponses des règles « Auto » : à l'arrivée d'un commentaire (webhook Instagram, `account_ids` = les
    comptes concernés) et à chaque tour de la tâche planifiée (chaque minute, repli si le webhook n'arrive pas)."""
    rules = (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)).order_by(CmKeywordRule.id))).scalars().all()
    budget = SENDS_PER_TICK
    for r in rules:
        if budget <= 0:
            return
        for c, acc, vals, _msg in (await scan(db, r, limit=budget)).ok:
            if account_ids is not None and acc.id not in account_ids:
                continue
            if not can_auto_send(acc):
                continue
            await send_one(db, r, c, acc, vals)
            budget -= 1


def can_auto_send(acc: InstagramAccount) -> bool:
    """La règle peut envoyer elle-même la réponse privée : par l'API (permission « messages »), ou par la routine quand
    c'est elle qui remonte les commentaires de ce compte (compte « routine », ou Instagram officiel sans la permission
    de lire les commentaires : inbox.effective_caps le confie alors à la routine, comme inbox.act). Un compte dont cm lit
    lui-même les commentaires sans pouvoir écrire en privé n'a pas forcément de routine : rien n'est tenté (l'envoi
    unique n'est pas consommé), la personne reste dans la liste à contacter à la main."""
    caps = inbox.capabilities("instagram", acc)
    if caps.get("private_reply"):
        return True
    return not caps.get("read") and bool(inbox.effective_caps("instagram", acc, "private_reply").get("private_reply"))


async def auto_accounts(db: AsyncSession) -> set[int]:
    """Comptes Instagram concernés par une règle « Auto » : leurs commentaires sont relus plus souvent."""
    out: set[int] = set()
    for r in (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)))).scalars().all():
        out |= {a.id for a in await rule_accounts(db, r)}
    return out


# État d'une règle pour une page de commentaires (GET /inbox/comments → keyword) : la routine sait, sans recopier les
# règles d'éligibilité de cm, si un commentaire va recevoir le message de la règle (et ne doit donc pas y répondre).
STATE_RANK = {"queued": 0, "sent": 1, "failed": 2, "will_send": 3, "missing_reference": 4, "reply_never": 5,
              "already_sent": 6, "message_too_long": 7, "manual": 8}


def _rank(state: str) -> int:
    return STATE_RANK.get(state.partition(":")[0], 99)


async def states(db: AsyncSession, comments: list[CmComment]) -> dict[int, dict]:
    """{commentaire: {rule_id, state}} pour les commentaires Instagram concernés par une règle de leur tiroir.
    state : will_send (règle « Auto », partira au prochain tour) | manual (règle sans « Auto ») |
    missing_reference:<clé> | reply_never | already_sent | queued (en file pour la routine) | sent | failed:<erreur>.
    Plusieurs règles : la plus parlante (envoi existant d'abord)."""
    ig = [c for c in comments or [] if c.platform == "instagram"]
    out: dict[int, dict] = {}
    if not ig:
        return out
    ids = [c.id for c in ig]
    sends: dict[tuple, CmKeywordSend] = {}
    for x in (await db.execute(select(CmKeywordSend).where(CmKeywordSend.comment_id.in_(ids)))).scalars().all():
        sends[(x.rule_id, x.comment_id)] = x
    drawers: dict[tuple, list[CmComment]] = {}
    for c in ig:
        drawers.setdefault((c.owner_user_id, None) if c.owner_user_id is not None else (None, c.organization_id), []).append(c)

    def put(cid: int, rid: int, state: str) -> None:
        cur = out.get(cid)
        if cur is None or _rank(state) < _rank(cur["state"]):
            out[cid] = {"rule_id": rid, "state": state}
    for (owner, org), group in drawers.items():
        cond = CmKeywordRule.owner_user_id == owner if owner is not None else CmKeywordRule.organization_id == org
        for r in (await db.execute(select(CmKeywordRule).where(cond).order_by(CmKeywordRule.id))).scalars().all():
            aimed = {a.id for a in await rule_accounts(db, r)}
            mine = [c for c in group if c.account_id in aimed]
            if not mine:
                continue
            rest = []
            for c in mine:
                x = sends.get((r.id, c.id))
                if x is None:
                    rest.append(c.id)
                elif x.error:
                    put(c.id, r.id, f"failed:{x.error[:120]}")
                elif str((c.pending_action or {}).get("via") or "") == f"rule:{r.id}":
                    put(c.id, r.id, "queued")
                else:
                    put(c.id, r.id, "sent")
            if not rest:
                continue
            res = await scan(db, r, comment_ids=rest)
            for c, _a, _v, _m in res.ok:
                put(c.id, r.id, "will_send" if r.auto else "manual")
            for c, why in res.skipped:
                put(c.id, r.id, why)
    return out
