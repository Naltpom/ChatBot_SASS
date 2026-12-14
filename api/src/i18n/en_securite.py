"""Sécurité et connexion (sessions, appareils de confiance, clés d'accès, alerte de nouvelle connexion), en anglais.

Clé = texte français exact du code (core/security.py, services/auth_sessions.py, services/login_alerts.py,
routers/auth.py, routers/twofa.py) ; ``{}`` = une valeur, dans l'ordre du français.
"""
EN = {
    # ---- Sessions (services/auth_sessions.py)
    "Session expirée : reconnectez-vous.": "Session expired. Please sign in again.",
    "Appareil inconnu": "Unknown device",
    "Application": "App",
    "Application · {}": "App · {}",

    # ---- Origine des requêtes (core/security.py)
    "Origine de la requête refusée": "Request origin refused",

    # ---- Clé d'accès sans mot de passe (routers/twofa.py)
    "Clé d'accès non reconnue.": "Passkey not recognized.",

    # ---- Alerte « Nouvelle connexion » (services/login_alerts.py)
    "Nouvelle connexion à Chapote": "New sign-in to Chapote",
    "Votre compte Chapote vient d'être ouvert sur un nouvel appareil.":
        "Your Chapote account was just signed in on a new device.",
    "Appareil : {}": "Device: {}",
    "Date : {}": "Date: {}",
    "Si c'est vous, il n'y a rien à faire.": "If this was you, there's nothing to do.",
    "Sinon, déconnectez cet appareil et changez votre mot de passe :":
        "If not, sign this device out and change your password:",
    "Vérifier mes appareils": "Review my devices",
    "Ce réglage ne peut pas être coupé : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.":
        "This setting can't be turned off: it's your alert if someone else signs in to your account.",
}
