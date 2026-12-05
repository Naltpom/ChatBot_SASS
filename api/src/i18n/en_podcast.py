"""Messages des podcasts (routers/cm_podcast.py, services/cm_podcast.py, services/cm_podcast_feed.py,
services/platforms/podcast.py), en anglais.

Clé = texte français exact produit par le code ; ``{}`` = une valeur (f-string), dans l'ordre du français.
"""
EN = {
    # Accès et routes
    "Émission introuvable": "Show not found",
    "Épisode introuvable": "Episode not found",
    "Podcast introuvable": "Podcast not found",
    "Image introuvable": "Image not found",
    "Transcription introuvable": "Transcript not found",
    "Son pas encore prêt": "Audio not ready yet",
    "Créez l'émission dans votre propre espace.": "Create the show in your own space.",
    "{} émissions au plus par espace.": "Up to {} shows per space.",
    "Cette adresse de flux est déjà prise : choisissez-en une autre.": "This feed URL is already taken: choose another one.",
    "L'adresse du flux ne change plus après la première publication : les plateformes la suivent.":
        "The feed URL can no longer change after the first release: platforms follow it.",
    "Date de publication : un an à l'avance au plus.": "Release date: one year ahead at most.",
    "Fichier trop lourd.": "File too large.",
    "Choisissez le son : un fichier, ou une vidéo.": "Choose the audio: a file, or a video.",
    "Fichier : nom et taille obligatoires.": "File: name and size required.",
    "Vidéo de la bibliothèque : id obligatoire.": "Library video: id required.",
    "Publication : id obligatoire.": "Post: id required.",
    "Cette publication n'a pas de vidéo.": "This post has no video.",
    "Un épisode porte déjà la référence « {} ».": "An episode already has the reference “{}”.",
    "Le son d'un épisode ne change pas : créez un autre épisode.": "An episode’s audio doesn’t change: create another episode.",
    "Cet épisode n'attend plus de fichier.": "This episode is no longer waiting for a file.",
    "Morceau hors limites.": "Part out of range.",
    "Taille du morceau {} incorrecte ({} octets, {} attendus).": "Wrong size for part {} ({} bytes, {} expected).",
    "Morceaux reçus dans le désordre : relancez l'envoi.": "Parts received out of order: restart the upload.",
    "Fichier incomplet ({} octets reçus sur {}).": "Incomplete file ({} of {} bytes received).",
    "Rien à relancer : le son est prêt ou en préparation.": "Nothing to retry: the audio is ready or being prepared.",
    "Le fichier envoyé n'est plus sur le serveur : créez un autre épisode.":
        "The uploaded file is no longer on the server: create another episode.",

    # Règles d'une émission et d'un épisode
    "{} : texte attendu.": "{}: text expected.",
    "{} : obligatoire.": "{}: required.",
    "{} : {} caractères au plus.": "{}: {} characters max.",
    "{} : adresse web invalide (https://…).": "{}: invalid web address (https://…).",
    "{} : nombre entier de 1 à 100 000.": "{}: whole number from 1 to 100,000.",
    "Catégories : de 1 à {}, dans la liste d'Apple Podcasts.": "Categories: 1 to {}, from the Apple Podcasts list.",
    "Catégorie invalide.": "Invalid category.",
    "Catégorie inconnue d'Apple Podcasts : « {} ».": "Unknown Apple Podcasts category: “{}”.",
    "Sous-catégorie inconnue pour « {} » : « {} ».": "Unknown subcategory for “{}”: “{}”.",
    "E-mail du propriétaire : obligatoire et valide (Spotify et Apple y envoient leur code de vérification).":
        "Owner email: required and valid (Spotify and Apple send their verification code to it).",
    "Langue invalide (ex. fr, en, fr-CA).": "Invalid language (e.g. fr, en, fr-CA).",
    "Type d'émission : episodic ou serial.": "Show type: episodic or serial.",
    "Type d'épisode : full, trailer ou bonus.": "Episode type: full, trailer or bonus.",
    "Adresses des plateformes : objet attendu.": "Platform URLs: object expected.",
    "Plateforme inconnue : « {} ».": "Unknown platform: “{}”.",
    "Adresse de l'émission : https:// obligatoire.": "Show URL: https:// required.",
    "Adresse du flux : 3 à 60 lettres minuscules, chiffres ou tirets (ex. contes-d-automne).":
        "Feed URL: 3 to 60 lowercase letters, digits or hyphens (e.g. autumn-tales).",
    "Description HTML : {} caractères au plus.": "HTML description: {} characters max.",
    "Référence : « compte/id » attendu.": "Reference: “account/id” expected.",

    # Fichiers
    "Choisissez une image.": "Choose an image.",
    "Image trop lourde (8 Mo au plus).": "Image too large (8 MB max).",
    "Image illisible : JPEG ou PNG attendu.": "Unreadable image: JPEG or PNG expected.",
    "Image : JPEG ou PNG seulement.": "Image: JPEG or PNG only.",
    "Image carrée obligatoire ({} × {} px reçue).": "Square image required ({} × {} px received).",
    "Image de {} à {} px de côté ({} px reçue).": "Image must be {} to {} px per side ({} px received).",
    "Transcription : vtt, srt, txt ou json.": "Transcript: vtt, srt, txt or json.",
    "Transcription vide.": "Empty transcript.",
    "Transcription trop lourde (2 Mo au plus).": "Transcript too large (2 MB max).",
    "Transcription : texte UTF-8 attendu.": "Transcript: UTF-8 text expected.",
    "Transcription WebVTT : le fichier doit commencer par « WEBVTT ».": "WebVTT transcript: the file must start with “WEBVTT”.",
    "Transcription JSON illisible.": "Unreadable JSON transcript.",
    "Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.":
        "Upload not possible right now (capacity temporarily reached). Try again later.",

    # Son (états d'erreur d'un épisode)
    "Fichier illisible : envoyez un MP3, un M4A ou une vidéo.": "Unreadable file: send an MP3, an M4A or a video.",
    "Ce fichier n'a pas de son.": "This file has no audio.",
    "Son trop court ou durée illisible.": "Audio too short or unreadable duration.",
    "Extraction du son impossible : fichier abîmé ou format non pris en charge.":
        "Audio extraction failed: damaged file or unsupported format.",
    "Le fichier envoyé n'est plus sur le serveur : renvoyez-le.": "The uploaded file is no longer on the server: upload it again.",
    "La vidéo n'est plus dans la bibliothèque.": "The video is no longer in the library.",
    "Vidéo du Drive illisible ({}).": "Unreadable Drive video ({}).",
    "Source de l'audio inconnue.": "Unknown audio source.",
    "Préparation du son impossible. Relancez-la.": "Audio preparation failed. Retry it.",
    "Audio en préparation : l'épisode entre dans le flux dès qu'il est prêt.":
        "Audio being prepared: the episode enters the feed as soon as it is ready.",

    # Plateforme « podcast » : l'émission est un compte, une cible de publication devient un épisode
    "Émission": "Show",
    "Cette émission": "This show",
    "Cette émission a été déconnectée.": "This show was disconnected.",
    "Épisode introuvable.": "Episode not found.",
    "L'épisode a été retiré du flux.": "The episode was removed from the feed.",
    "Préparation du son interrompue : relancez la publication.": "Audio preparation interrupted: retry the post.",
    "Podcast : type d'épisode inconnu (full, trailer ou bonus).": "Podcast: unknown episode type (full, trailer or bonus).",
    "Podcast : titre de l'épisode trop long ({} caractères au plus).": "Podcast: episode title too long ({} characters max).",
    "Podcast : description de l'épisode trop longue ({} caractères au plus).":
        "Podcast: episode description too long ({} characters max).",
    "Podcast : le numéro d'épisode est un nombre entier de 1 à 100 000.":
        "Podcast: the episode number is a whole number from 1 to 100,000.",
    "Podcast : le numéro de saison est un nombre entier de 1 à 100 000.":
        "Podcast: the season number is a whole number from 1 to 100,000.",
    "Podcast : format non pris en charge (MP4, MOV ou WebM).": "Podcast: unsupported format (MP4, MOV or WebM).",
    "Podcast : vidéo trop courte pour un épisode.": "Podcast: video too short for an episode.",
    "Un podcast n'a pas de commentaires : rien à lire ni à répondre dans Chapote.":
        "A podcast has no comments: nothing to read or answer in Chapote.",
}
