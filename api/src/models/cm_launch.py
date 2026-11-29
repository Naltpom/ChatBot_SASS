"""Lancement de cm.chapote.fr : liste d'attente et bêta (services/cm_launch.py).

`CmWaitlist` : la place d'une personne sur la liste d'attente (une ligne par compte, créée dès sa première
visite pendant la bêta privée : elle a tout de suite son numéro) et son formulaire « bêta » (`filled_at`).
Ses pseudos sur les réseaux, l'adresse de son compte Google (celle que Google Play demande pour le test
fermé Android), et ce qu'elle accepte : être prévenue à l'ouverture, tester l'app Android. Supprimée avec
le compte. L'accès lui-même est sur `users.cm_access`.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, text

from src.core.database import Base
from src.core.time import utcnow

ROLES = ("cm", "createur", "agence", "marque", "autre")
ACCOUNTS = ("1", "2-5", "6-20", "20+")
# Prix prêt à payer par mois : seulement gratuit, fourchettes en euros, ne sait pas.
PRICES = ("gratuit", "0-5", "5-10", "10-20", "20-50", "50+", "nsp")


class CmWaitlist(Base):
    __tablename__ = "cm_waitlist"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role = Column(String(20), nullable=True)                 # ROLES
    accounts = Column(String(10), nullable=True)             # ACCOUNTS : nombre de comptes gérés
    price = Column(String(10), nullable=True)                # PRICES : prix prêt à payer par mois
    instagram = Column(String(60), nullable=True)            # pseudo sans @
    tiktok = Column(String(60), nullable=True)
    youtube = Column(String(120), nullable=True)             # @pseudo ou lien de chaîne
    android = Column(Boolean, nullable=False, default=False, server_default=text("false"))  # veut tester l'app Android
    play_email = Column(String(254), nullable=True)          # compte Google du téléphone (test fermé)
    notify = Column(Boolean, nullable=False, default=True, server_default=text("true"))    # prévenu à l'ouverture
    message = Column(Text, nullable=True)                    # « ce que j'attends de l'app », 1000 caractères
    lang = Column(String(5), nullable=True)                  # fr | en (e-mails)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    filled_at = Column(DateTime, nullable=True)              # profil bêta rempli (NULL = seulement inscrit)
    welcomed_at = Column(DateTime, nullable=True)            # e-mail « vous êtes sur la liste » envoyé (une fois)
    invited_at = Column(DateTime, nullable=True)             # accès bêta donné (e-mail envoyé)
    notified_at = Column(DateTime, nullable=True)            # e-mail d'ouverture envoyé
