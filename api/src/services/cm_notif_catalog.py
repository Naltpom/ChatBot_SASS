"""Catalogue des notifications de Chapote CM : la seule liste des types, avec leurs règles.

Chaque type a une clé (celle des réglages), un libellé et une description (français, anglais), une catégorie
(rangement de la page Notifications), un niveau d'importance par défaut, les plateformes qui le produisent et
les canaux qu'on peut régler. Tout le reste en découle : la page Notifications (web et app) n'affiche que les
types que la personne peut recevoir, le moteur d'envoi (services/cm_push.py) applique les mêmes règles.

Canaux : `phone` (tous les téléphones de la personne, app Chapote CM), `web` (tous ses navigateurs, Web Push),
`email`. La cloche du site reçoit toujours tout (30 jours d'historique) ; sa pastille ne compte que ce que la
personne veut voir (au moins un canal actif pour ce type et ce compte, ou un type « cloche toujours »).

Niveaux (fixés par un admin de la plateforme, l'utilisateur garde le dernier mot) et réglages PAR DÉFAUT :
- critique  : téléphone, navigateur et e-mail activés (si le type a un e-mail) ;
- important : téléphone, navigateur et e-mail activés (si le type a un e-mail) ;
- info      : téléphone et navigateur activés ; pas d'e-mail proposé.
L'e-mail n'existe que pour les alertes qui demandent une action (échec, compte à reconnecter, permissions,
stockage, nouvelle connexion, message de mot-clé non envoyé, automatisation de Chain Maker, invitation à un
groupe — celui-ci écrit par services/cm_share.py, plus complet) : jamais pour les commentaires ni les messages
privés (spam, et le texte d'un message privé n'a rien à faire dans une boîte mail). Exception par compte
« L'important seulement » : les types de niveau critique ou important.

« Un compte doit être reconnecté » : cloche et e-mail toujours actifs (sinon les publications du compte restent
en pause sans que personne ne le sache) ; téléphone et navigateur réglables. « Nouvelle connexion » : de même
(c'est l'alerte quand quelqu'un d'autre ouvre le compte), son e-mail détaillé part de services/login_alerts.py.

Niveaux réglés par l'admin : `levels(db)` part des niveaux du catalogue et applique ceux que rend le chargeur
enregistré par `set_level_loader()` (le chantier admin y branche sa table ; sans chargeur : le catalogue).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

logger = logging.getLogger(__name__)

LEVELS = ("critique", "important", "info")
CHANNELS = ("phone", "web", "email")
CATEGORIES = ("important", "publications", "communaute", "partage", "securite", "clip", "admin")
CATEGORY_LABEL = {
    "important": ("Important", "Important"),
    "publications": ("Publications", "Posts"),
    "communaute": ("Communauté", "Community"),
    "partage": ("Partage", "Sharing"),
    "securite": ("Sécurité", "Security"),
    "clip": ("Clip Maker", "Clip Maker"),
    "admin": ("Administration", "Administration"),
}
LEVEL_LABEL = {"critique": ("Critique", "Critical"), "important": ("Important", "Important"), "info": ("Info", "Info")}


def __getattr__(name: str):
    """`PLATFORMS` (façade de compatibilité) = `platforms.NAMES` du registre, lu à la demande : ce catalogue reste
    sans import lourd au chargement (contrat du registre, règle d'import 6)."""
    if name == "PLATFORMS":
        from src.services import platforms
        return platforms.NAMES
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@dataclass(frozen=True)
class NotifType:
    key: str
    label: str
    label_en: str
    description: str
    description_en: str
    category: str
    level: str                                   # niveau par défaut (avant réglage de l'admin)
    platforms: Optional[tuple[str, ...]] = None  # plateformes qui le produisent (None : toutes, ou sans compte)
    email: bool = False                          # un e-mail existe pour ce type
    always: tuple[str, ...] = ()                 # canaux impossibles à couper (« bell », « email »)
    account: bool = True                         # lié à un compte : exceptions par compte possibles
    instagram_api_only: bool = False             # Instagram : seulement les comptes connectés par l'API officielle
    quiet_when_on_site: bool = True              # pas de téléphone si la personne est sur le site au même moment
    bell_kind: str = ""                          # cm_notifications.kind (stable : lu par les apps déjà installées)
    legacy: Optional[str] = None                 # ancienne clé du réglage par appareil (« draft » …)
    staff_only: bool = False                     # seulement pour l'administration de la plateforme (superadmin)
    feature: Optional[str] = None                # seulement pour qui a cette fonctionnalité (services/cm_features.py)

    def text(self, lang: Optional[str]) -> tuple[str, str]:
        return (self.label_en, self.description_en) if lang == "en" else (self.label, self.description)

    def applies(self, platform: Optional[str], ig_mode: Optional[str] = None) -> bool:
        """Ce type peut-il venir d'un compte de cette plateforme (et de ce mode Instagram) ?"""
        if platform is None or self.platforms is None:
            return True
        if platform not in self.platforms:
            return False
        # Littéral gardé (contrat du registre, cm_notif_catalog:73) : le drapeau `instagram_api_only` ne concerne que
        # les comptes Instagram (mode API officielle ou routine).
        return not (self.instagram_api_only and platform == "instagram" and ig_mode not in (None, "api"))


# Les tuples `platforms=(…)` restent littéraux (contrat du registre, cm_notif_catalog:89) : quelles plateformes
# produisent chaque type, dans un ordre propre au catalogue (différent de celui du registre).
TYPES: dict[str, NotifType] = {t.key: t for t in (
    NotifType("failed", "Une publication a échoué", "A post failed",
              "Vous pouvez la relancer depuis le planning.", "You can retry it from the schedule.",
              "important", "important", email=True, bell_kind="failed", legacy="failed"),
    NotifType("reconnect", "Un compte doit être reconnecté", "An account needs to be reconnected",
              "Sinon les publications de ce compte sont en pause.", "Otherwise posts on this account are on hold.",
              "important", "critique", email=True, always=("bell", "email"), bell_kind="reconnect"),
    NotifType("permissions", "Nouvelles permissions à accorder", "New permissions to grant",
              "Une reconnexion active les commentaires ou les messages du compte.",
              "Reconnecting turns on the account's comments or messages.",
              "important", "important", platforms=("instagram", "youtube", "threads", "facebook"), email=True,
              instagram_api_only=True, bell_kind="reconnect"),
    NotifType("storage", "Stockage presque plein ou plein", "Storage almost full or full",
              "Google Drive ou espace de stockage Chapote à 90 % puis à 100 % : les nouvelles publications sont "
              "bloquées quand il est plein, sauf si des médias publiés anciens peuvent être retirés.",
              "Google Drive or Chapote storage at 90% then 100%: new posts are blocked when it is full, unless old "
              "posted media can be removed.",
              "important", "important", email=True, account=False, bell_kind="storage", legacy="storage"),
    NotifType("published", "Vidéo publiée", "Video posted",
              "Chaque vidéo mise en ligne.", "Every video that goes live.",
              "publications", "info", bell_kind="published", legacy="published"),
    NotifType("tiktok_inbox", "À terminer dans TikTok", "Finish in TikTok",
              "La vidéo attend dans votre boîte TikTok : ouvrez TikTok pour la publier.",
              "The video is waiting in your TikTok inbox: open TikTok to post it.",
              "publications", "important", platforms=("tiktok",), bell_kind="draft", legacy="draft"),
    NotifType("manual_due", "À publier à la main", "Post by hand",
              "C'est l'heure d'une vidéo sur une plateforme sans publication programmée : publiez-la vous-même.",
              "It's time for a video on a platform without scheduled posting: post it yourself.",
              "publications", "important", quiet_when_on_site=False, bell_kind="manual"),
    NotifType("paused", "Publications en pause", "Posts on hold",
              "Un droit retiré à votre compte (réseau ou nature de publication) met en pause des publications "
              "programmées ; elles reprennent s'il revient.",
              "A right removed from your account (network or post type) puts scheduled posts on hold; they resume if "
              "it comes back.",
              "publications", "important", account=False, quiet_when_on_site=False, bell_kind="paused"),
    NotifType("drafts_ready", "Nouvelles vidéos à valider", "New videos to review",
              "Vidéos préparées automatiquement depuis votre Drive.", "Videos prepared automatically from your Drive.",
              "publications", "info", account=False, bell_kind="drafts_ready"),
    NotifType("comments", "Nouveaux commentaires", "New comments",
              "Sur YouTube, Instagram, Threads et Facebook.", "On YouTube, Instagram, Threads and Facebook.",
              "communaute", "info", platforms=("youtube", "instagram", "threads", "facebook"), bell_kind="comments",
              legacy="comments"),
    NotifType("messages", "Messages privés Instagram", "Instagram direct messages",
              "Comptes Instagram connectés officiellement.", "Instagram accounts connected officially.",
              "communaute", "info", platforms=("instagram",), instagram_api_only=True, bell_kind="messages",
              legacy="messages"),
    NotifType("keyword_blocked", "Mot-clé : message non envoyé", "Keyword: message not sent",
              "Une règle de mot-clé n’a pas pu envoyer son message : information manquante ou refus d’Instagram.",
              "A keyword rule couldn't send its message: missing information or refused by Instagram.",
              "communaute", "important", platforms=("instagram",), email=True, instagram_api_only=True,
              bell_kind="keyword_blocked"),
    NotifType("invitation", "Invitation à un groupe", "Invitation to a group",
              "Quelqu’un vous donne accès à ses comptes : acceptez ou refusez dans Partage.",
              "Someone gives you access to their accounts: accept or decline in Sharing.",
              "partage", "important", email=True, account=False, bell_kind="invitation"),
    NotifType("new_login", "Nouvelle connexion", "New sign-in",
              "Une connexion à votre compte depuis un appareil inconnu.", "A sign-in to your account from an unknown device.",
              "securite", "critique", email=True, always=("bell", "email"), account=False, quiet_when_on_site=False,
              bell_kind="new_login"),
    NotifType("beta_signup", "Nouvel inscrit sur la bêta", "New beta sign-up",
              "Quelqu’un rejoint la bêta (où il s’est arrêté dans le questionnaire), ou revient le finir.",
              "Someone joins the beta (and where they stopped in the questions), or comes back to finish.",
              "admin", "info", account=False, quiet_when_on_site=False, staff_only=True, bell_kind="beta_signup"),
    NotifType("meta_tester", "Connexion Instagram ou Threads refusée", "Instagram or Threads connection refused",
              "Meta refuse la connexion d’un compte pendant la phase de test (compte pas encore testeur), ou la "
              "personne envoie son pseudo pour être invitée.",
              "Meta refuses to connect an account during the test phase (account not a tester yet), or the person "
              "sends their username to be invited.",
              "admin", "important", account=False, quiet_when_on_site=False, staff_only=True,
              bell_kind="meta_tester"),
    NotifType("protocut", "Clip Maker : projets", "Clip Maker: projects",
              "Un projet de découpage est lancé, bloqué, repris après un redémarrage, ou ses clips sont prêts.",
              "A clipping project starts, gets stuck, resumes after a restart, or its clips are ready.",
              "clip", "info", account=False, quiet_when_on_site=False, feature="app_clip", bell_kind="protocut"),
    NotifType("chain", "Automatisations (Chain Maker)", "Automations (Chain Maker)",
              "Une exécution échoue, une automatisation s’arrête après plusieurs échecs de suite, "
              "ou une étape « Me prévenir ».",
              "A run fails, an automation stops after several failures in a row, or a “Notify me” step.",
              "admin", "important", email=True, account=False, staff_only=True, bell_kind="chain"),
)}

# Ancienne clé du réglage par appareil (app déjà installée, ancien site) → type du catalogue.
LEGACY_KEYS: dict[str, str] = {t.legacy: t.key for t in TYPES.values() if t.legacy}
# Ligne de la cloche (cm_notifications.kind) → type, pour les lignes écrites avant `data.pref`.
BELL_KINDS: dict[str, str] = {"published": "published", "failed": "failed", "draft": "tiktok_inbox", "manual": "manual_due",
                              "comments": "comments", "messages": "messages", "storage": "storage",
                              "reconnect": "reconnect", "drafts_ready": "drafts_ready", "new_login": "new_login",
                              "invitation": "invitation", "beta_signup": "beta_signup", "protocut": "protocut",
                              "keyword_blocked": "keyword_blocked", "chain": "chain", "paused": "paused",
                              "meta_tester": "meta_tester"}


def reserved_categories() -> set[str]:
    """Rubriques dont tous les types sont réservés (`staff_only`, `feature`) : affichées seulement avec un de leurs
    types."""
    return {c for c in CATEGORIES if all(t.staff_only or t.feature for t in TYPES.values() if t.category == c)}


def email_offered(t: NotifType, level: str) -> bool:
    """Colonne E-mail proposée : type avec e-mail et niveau critique ou important (toujours si imposé)."""
    return "email" in t.always or (t.email and level in ("critique", "important"))


def defaults(t: NotifType, level: str) -> dict[str, bool]:
    """Réglage par défaut de chaque canal pour ce type à ce niveau."""
    return {"phone": True, "web": True, "email": email_offered(t, level)}


def important(level: str) -> bool:
    return level in ("critique", "important")


# --------------------------------------------------------------------------
# Niveaux réglés par l'admin de la plateforme (point d'extension)
# --------------------------------------------------------------------------

LevelLoader = Callable[[object], Awaitable[dict]]
_level_loader: Optional[LevelLoader] = None


def set_level_loader(loader: Optional[LevelLoader]) -> None:
    """Branche la lecture des niveaux choisis par l'admin : `async loader(db) -> {clé: niveau}`.
    Les clés ou niveaux inconnus sont ignorés ; une erreur du chargeur laisse les niveaux du catalogue."""
    global _level_loader
    _level_loader = loader


async def levels(db) -> dict[str, str]:
    """Niveau effectif de chaque type : catalogue, puis réglages de l'admin s'il y en a."""
    out = {k: t.level for k, t in TYPES.items()}
    if _level_loader is None:
        return out
    try:
        overrides = await _level_loader(db) or {}
    except Exception:  # noqa: BLE001 - une table admin absente ou cassée ne bloque jamais les notifications
        logger.exception("cm notifications : niveaux de l'admin illisibles, niveaux du catalogue utilisés")
        return out
    for k, v in overrides.items():
        if k in out and v in LEVELS:
            out[k] = v
    return out


def catalog_out(lang: Optional[str], lvls: dict[str, str]) -> list[dict]:
    """Le catalogue tel que le lit un client (libellés dans sa langue), dans l'ordre d'affichage."""
    out = []
    for t in TYPES.values():
        label, desc = t.text(lang)
        lvl = lvls.get(t.key, t.level)
        out.append({"key": t.key, "label": label, "description": desc, "category": t.category, "level": lvl,
                    "platforms": list(t.platforms) if t.platforms else None, "account_scoped": t.account,
                    "email_offered": email_offered(t, lvl), "always": list(t.always), "defaults": defaults(t, lvl)})
    return out
