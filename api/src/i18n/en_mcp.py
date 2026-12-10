"""MCP utilisateur de cm (services/cm_user_mcp*.py, services/cm_ai_connections.py, routers/cm_user_mcp_oauth.py,
routers/cm_ai_connections.py), en anglais : messages des outils, pages de consentement, connexions IA.

Clé = texte français exact du code ; ``{}`` = une valeur, dans l'ordre du français, remplie par ``trf()``.
"""
EN = {
    # ---- Contrôles de la personne
    "Le MCP de Chapote CM est temporairement coupé.": "The Chapote CM MCP is temporarily switched off.",
    "Ce compte Chapote CM est désactivé.": "This Chapote CM account is deactivated.",
    "Chapote CM n'est pas encore ouvert à votre âge.": "Chapote CM is not yet open at your age.",
    "L'accès des assistants IA (MCP) n'est pas ouvert pour votre compte Chapote CM. Votre connexion est gardée : elle "
    "refonctionnera dès qu'il sera rouvert.":
        "AI assistant access (MCP) is not open for your Chapote CM account. Your connection is kept: it will work "
        "again as soon as access is reopened.",

    # ---- Outils
    "Action non accordée : cette connexion est en lecture seule pour cette app.":
        "Action not granted: this connection is read-only for this app.",
    "Cette app n'a pas été confiée à cette connexion.": "This app was not granted to this connection.",
    "Cette app n'est pas ouverte aux assistants IA pour votre compte.":
        "This app is not open to AI assistants for your account.",
    "Erreur interne de Chapote CM. Réessayez plus tard.": "Chapote CM internal error. Please try again later.",
    "Action non permise pour cet outil.": "Action not allowed for this tool.",
    "Réponse trop volumineuse : affinez la demande.": "Response too large: narrow down the request.",
    "Réponse illisible.": "Unreadable response.",
    "Personne inconnue.": "Unknown person.",
    "Une publication ne vise que des comptes d'un même propriétaire : faites une publication par propriétaire.":
        "A post can only target accounts of the same owner: make one post per owner.",
    "Une vidéo se programme ici depuis la bibliothèque (`asset_id`, content_list_assets) ; un fichier de "
    "l'assistant ou d'une adresse : content_create_media_post.":
        "Here a video is scheduled from the library (`asset_id`, content_list_assets); for a file from the assistant "
        "or from an address: content_create_media_post.",
    "Ce brouillon a déjà été programmé ou écarté.": "This draft has already been scheduled or dismissed.",
    "Ce brouillon ne vise aucun compte : ouvrez-le pour choisir.":
        "This draft targets no account: open it to choose.",
    "Les étiquettes ne sont pas ouvertes aux assistants IA pour votre compte.":
        "Labels are not open to AI assistants for your account.",
    "Donnez une seule source du fichier : `file`, `items` (carrousel) ou `media_url`.":
        "Give a single source for the file: `file`, `items` (carousel) or `media_url`.",
    "Un carrousel se décrit par `items` : un élément par image ou vidéo, dans l'ordre.":
        "A carousel is described by `items`: one element per image or video, in order.",
    "`items` sert au carrousel seulement : pour une vidéo, une image ou une story, donnez `file`.":
        "`items` is for carousels only: for a video, an image or a story, give `file`.",
    "Rien n'a été créé. Montrez ces publications à la personne : avec son accord explicite, refaites le même appel "
    "avec `confirm_rotation` = `candidate_ids` ; sinon, un fichier plus petit ou de la place libérée dans l'app.":
        "Nothing was created. Show these posts to the person: with their explicit consent, make the same call again "
        "with `confirm_rotation` = `candidate_ids`; otherwise, use a smaller file or free up space in the app.",
    "Image de couverture refusée ({}).": "Cover image refused ({}).",
    "Image de couverture non récupérée ({}).": "Cover image not retrieved ({}).",
    "{} La publication est annulée : créez-en une nouvelle avec un fichier accepté.":
        "{} The post is cancelled: create a new one with an accepted file.",

    # ---- Pages de consentement
    "Connexion d'un assistant IA": "Connect an AI assistant",
    "Client sans nom": "Unnamed client",
    "« {} » demande l'accès à votre compte Chapote CM.": "“{}” is asking for access to your Chapote CM account.",
    "Nom déclaré par l'application, non vérifié par Chapote.": "Name declared by the application, not verified by Chapote.",
    "Retour vers : {}": "Returns to: {}",
    "une application de cet ordinateur ({})": "an application on this computer ({})",
    "Connecté en tant que {}": "Signed in as {}",
    "Apps confiées": "Apps granted",
    "Content : planning, publications, bibliothèque, statistiques": "Content: planning, posts, library, statistics",
    "Community : commentaires, messages privés, étiquettes, mots-clés": "Community: comments, direct messages, labels, keywords",
    "Niveau": "Level",
    "Lecture et actions (publier, répondre, modifier, supprimer)": "Read and act (publish, reply, edit, delete)",
    "Niveau : lecture seule.": "Level: read only.",
    "Vous pourrez couper cette connexion à tout moment depuis Chapote CM.":
        "You can cut this connection at any time from Chapote CM.",
    "Refuser": "Deny",
    "Connectez-vous à Chapote CM pour autoriser cet assistant IA.": "Sign in to Chapote CM to allow this AI assistant.",
    "Se connecter à Chapote CM": "Sign in to Chapote CM",
    "Continuer": "Continue",
    "Déjà connecté dans un autre onglet ? Choisissez « Continuer ».": "Already signed in in another tab? Choose “Continue”.",
    "Retour vers votre assistant IA": "Back to your AI assistant",
    "Trop de requêtes, patientez une minute.": "Too many requests, please wait a minute.",
    "Application inconnue ou révoquée : relancez la connexion depuis votre assistant IA.":
        "Unknown or revoked application: start the connection again from your AI assistant.",
    "Adresse de retour non inscrite par cette application.": "Return address not registered by this application.",
    "Aucune des apps demandées n'est ouverte aux assistants IA pour votre compte.":
        "None of the requested apps is open to AI assistants for your account.",
    "Requête refusée.": "Request refused.",
    "Session expirée : relancez la connexion depuis votre assistant IA.":
        "Session expired: start the connection again from your AI assistant.",
    "Demande expirée : relancez la connexion depuis votre assistant IA.":
        "Request expired: start the connection again from your AI assistant.",
    "Demande ouverte par un autre compte.": "Request opened by another account.",
    "Application inconnue ou révoquée.": "Unknown or revoked application.",
    "Choisissez au moins une app à confier.": "Choose at least one app to grant.",
    "Trop de connexions actives : révoquez-en une avant d'en ouvrir une autre.":
        "Too many active connections: revoke one before opening another.",

    # ---- Connexions IA
    "Réservé à une session Chapote CM.": "Reserved for a Chapote CM session.",
    "Connexion introuvable.": "Connection not found.",
}
