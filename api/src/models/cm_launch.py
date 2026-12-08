"""Lancement de cm.chapote.fr : liste d'attente et bêta (services/cm_launch.py).

`CmWaitlist` : la place d'une personne sur la liste d'attente (une ligne par compte, créée dès sa première
visite pendant la bêta privée : elle a tout de suite son numéro) et son formulaire « bêta » (`filled_at`).
Ses pseudos sur les réseaux, l'adresse de son compte Google (celle que Google Play demande pour le test
fermé Android), et ce qu'elle accepte : être prévenue à l'ouverture, tester l'app Android. Supprimée avec
le compte. L'accès lui-même est sur `users.cm_access`.
"""
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, text

from src.core.database import Base
from src.core.time import utcnow

ROLES = ("cm", "createur", "agence", "marque", "autre")
ACCOUNTS = ("1", "2-5", "6-20", "20+")
# Prix prêt à payer par mois : seulement gratuit, fourchettes en euros, ne sait pas.
PRICES = ("gratuit", "0-5", "5-10", "10-20", "20-50", "50+", "nsp")
NETWORKS = ("instagram", "tiktok", "youtube", "threads", "facebook")
# Réseaux qui ont aussi leur colonne (premier compte de chacun) : export, recherche, champs fixes de l'app mobile.
COLUMN_NETWORKS = ("instagram", "tiktok", "youtube")
MAX_NETWORKS = 30
# Questionnaire de la liste d'attente (cm/src/pages/Waitlist.tsx), une étape par écran. `step` = dernière étape
# franchie : 0 compte créé, 1 bienvenue (prénom), 2 profil, 3 comptes, 4 réseaux, 5 budget, 6 tests des apps,
# 7 demande finalisée (= `filled_at` posé).
STEP_DONE = 7
# Écrans du questionnaire, dans l'ordre (temps passé sur chacun : `timing`).
SCREENS = ("intro", "role", "accounts", "networks", "price", "tests", "message")


class CmWaitlist(Base):
    __tablename__ = "cm_waitlist"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role = Column(String(20), nullable=True)                 # ROLES
    accounts = Column(String(10), nullable=True)             # ACCOUNTS : nombre de comptes gérés
    price = Column(String(10), nullable=True)                # PRICES : prix prêt à payer par mois
    instagram = Column(String(60), nullable=True)            # pseudo sans @
    tiktok = Column(String(60), nullable=True)
    youtube = Column(String(120), nullable=True)             # @pseudo ou lien de chaîne
    # Tous les comptes indiqués, dans l'ordre : [{"p": un de NETWORKS, "h": "pseudo"}].
    # instagram / tiktok / youtube ci-dessus = le premier de chaque réseau (export, recherche, app mobile).
    networks = Column(JSON, nullable=True)
    android = Column(Boolean, nullable=False, default=False, server_default=text("false"))  # veut tester l'app Android
    ios = Column(Boolean, nullable=False, default=False, server_default=text("false"))      # veut tester l'app iPhone
    step = Column(Integer, nullable=False, default=0, server_default=text("0"))            # dernière étape franchie
    play_email = Column(String(254), nullable=True)          # compte Google du téléphone (test fermé)
    notify = Column(Boolean, nullable=False, default=True, server_default=text("true"))    # prévenu à l'ouverture
    message = Column(Text, nullable=True)                    # « ce que j'attends de l'app », 1000 caractères
    lang = Column(String(5), nullable=True)                  # fr | en (e-mails)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    filled_at = Column(DateTime, nullable=True)              # profil bêta rempli (NULL = seulement inscrit)
    welcomed_at = Column(DateTime, nullable=True)            # e-mail « ton ticket » envoyé à la finalisation (une fois)
    reminded_at = Column(DateTime, nullable=True)            # relance « il te reste deux ou trois réponses » (une fois)
    # Le chrono du questionnaire (une minute annoncée) et la façon de répondre : temps actif (onglet visible) en
    # tout et par écran, temps avant le premier choix, retours en arrière, pauses. Tenu par l'API : chaque envoi
    # est borné par le temps réellement écoulé depuis le précédent (routers/cm_launch.py, _merge_timing).
    # {"started_at", "last_at", "active_ms", "steps": {écran: {"ms", "first_ms", "visits"}}, "backs", "resumes",
    #  "edits", "finished_at"}
    timing = Column(JSON, nullable=True)
    active_ms = Column(Integer, nullable=True)               # temps total à la finalisation (classement « plus rapide que »)
    # Notification aux superadmins, 5 minutes après la dernière action : « first » (arrivée, avec où la personne
    # s'est arrêtée), puis « done » (questionnaire terminé, tout de suite ou à son retour). NULL : rien d'envoyé.
    admin_notice = Column(String(10), nullable=True)
    invited_at = Column(DateTime, nullable=True)             # accès bêta donné (e-mail envoyé)
    notified_at = Column(DateTime, nullable=True)            # e-mail d'ouverture envoyé
    # Compte e-mail non confirmé : purgé passé cette date. NULL : 7 jours après la plus récente des deux créations, du
    # compte et de cette ligne.
    confirm_deadline = Column(DateTime, nullable=True)
    confirm_reminded_at = Column(DateTime, nullable=True)    # rappel avant purge envoyé (une fois)
