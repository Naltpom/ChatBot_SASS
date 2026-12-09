"""Administration de la plateforme (niveaux des notifications, textes légaux versionnés, « Quoi de neuf »), en anglais.

Clé = texte français exact du code (routers/cm_admin.py, routers/cm_admin_public.py, services/cm_legal.py,
services/cm_changelog.py, services/cm_admin_levels.py, services/cm_user_stories.py, services/cm_vision.py,
services/cm_ai_connections.py) ; ``{}`` = une valeur, dans l'ordre du français.
"""
EN = {
    # ---- Erreurs (routers/cm_admin*.py)
    "Type de notification inconnu.": "Unknown notification type.",
    "Texte inconnu.": "Unknown document.",
    "Pas de brouillon.": "No draft.",
    "Pas de brouillon à publier.": "No draft to publish.",
    "Le texte est vide.": "The text is empty.",
    "Texte trop long.": "Text too long.",
    "Titre trop long.": "Title too long.",
    "Titre obligatoire.": "Title required.",
    "Texte obligatoire.": "Text required.",
    "Date d’entrée en vigueur invalide.": "Invalid effective date.",
    "La date d’entrée en vigueur est passée.": "The effective date is in the past.",
    "Résumez ce qui change : il figure dans l’e-mail et le bandeau.":
        "Summarize what changes: it appears in the email and the banner.",
    "Aucune version à accepter.": "No version to accept.",
    "Version introuvable.": "Version not found.",
    "Pas de version publiée.": "No published version.",
    "Nouveauté introuvable.": "Update not found.",
    "Plateforme inconnue.": "Unknown platform.",
    "Date invalide.": "Invalid date.",
    # ---- Interrupteur global du MCP utilisateur (services/cm_ai_connections.py)
    "CM_URL doit être en https:// en production pour allumer le MCP.":
        "CM_URL must use https:// in production to switch the MCP on.",
    # ---- User stories (services/cm_user_stories.py)
    "User story introuvable.": "User story not found.",
    "Récit obligatoire.": "Story required.",
    "Récit trop long.": "Story too long.",
    "Détail trop long.": "Details too long.",
    "Domaine trop long.": "Area too long.",
    "État inconnu.": "Unknown status.",
    "Priorité inconnue.": "Unknown priority.",
    # ---- Tickets des user stories : commentaires, fichiers, historique (services/cm_user_stories.py)
    "Commentaire obligatoire.": "Comment required.",
    "Commentaire trop long.": "Comment too long.",
    "Commentaire introuvable.": "Comment not found.",
    "Légende trop longue.": "Caption too long.",
    "Fichier introuvable.": "File not found.",
    "Fichier vide.": "Empty file.",
    "Fichier trop lourd (10 Mo au plus).": "File too large (10 MB max).",
    "Type de fichier refusé : PNG, JPEG, WebP, GIF, SVG, PDF ou Mermaid (.mmd, .txt).":
        "File type not allowed: PNG, JPEG, WebP, GIF, SVG, PDF or Mermaid (.mmd, .txt).",
    "Le contenu du fichier ne correspond pas à son type.": "The file content does not match its type.",
    "L'espace réservé aux fichiers des user stories est plein : retirez des fichiers.":
        "The storage reserved for user story files is full: remove some files.",
    "Claude (jeton de service · {})": "Claude (service token · {})",
    "Personne supprimée": "Deleted user",

    # ---- Textes légaux (services/cm_legal.py)
    "Conditions d’utilisation": "Terms of use",
    "Politique de confidentialité": "Privacy policy",
    "Conditions de vente": "Terms of sale",

    # ---- E-mail d'une nouvelle version (services/cm_legal.py)
    "Nos conditions d’utilisation évoluent": "Our terms of use are changing",
    "Notre politique de confidentialité évolue": "Our privacy policy is changing",
    "Nos conditions de vente évoluent": "Our terms of sale are changing",
    "Les conditions d’utilisation de Chapote CM changent le {}.": "The Chapote CM terms of use change on {}.",
    "La politique de confidentialité de Chapote CM change le {}.": "The Chapote CM privacy policy changes on {}.",
    "Les conditions de vente de Chapote CM changent le {}.": "The Chapote CM terms of sale change on {}.",
    "Ce qui change :": "What changes:",
    "Un bandeau vous demandera votre accord dans Chapote CM (site ou application).":
        "A banner will ask for your agreement in Chapote CM (website or app).",
    "Vous n’avez rien à faire.": "You don't need to do anything.",
    "Lire la nouvelle version": "Read the new version",

    # ---- « Notre vision » : feuille de route des réseaux (services/cm_vision.py)
    "Réseau introuvable dans la feuille de route.": "Network not found in the roadmap.",
    "Ordre invalide : donnez chaque ligne de la feuille de route une seule fois.":
        "Invalid order: give each roadmap row exactly once.",
    "La feuille de route est pleine (200 lignes au plus).": "The roadmap is full (200 rows at most).",
    "Numéro de user story invalide.": "Invalid user story number.",
    "Réseau obligatoire.": "Network required.",
    "Réseau : {} caractères au plus.": "Network: {} characters at most.",
    "Précision : {} caractères au plus.": "Detail: {} characters at most.",
    "Audience : {} caractères au plus.": "Audience: {} characters at most.",
    "Concurrents : {} caractères au plus.": "Competitors: {} characters at most.",
    "Accès à l’API : {} caractères au plus.": "API access: {} characters at most.",
    "Effort : {} caractères au plus.": "Effort: {} characters at most.",
    "Note : {} caractères au plus.": "Note: {} characters at most.",
}
