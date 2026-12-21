"""E-mails de la bêta de l'app : premier e-mail (« notify »), relance (« remind ») et passage au test fermé (« move »),
par plateforme et par langue."""
from typing import Optional

from src.core.config import settings

PLAY_LINKS = {"internal": "https://play.google.com/apps/internaltest/4701662395411152133",
              "alpha": "https://play.google.com/apps/testing/fr.chapote.ghosthands"}


def play_link(track: Optional[str] = None) -> str:
    return PLAY_LINKS.get(track or settings.GH_PLAY_TRACK, PLAY_LINKS["internal"])


def group_link(track: Optional[str] = None) -> Optional[str]:
    """Page du groupe à rejoindre avant le lien de test : seulement pour le test fermé, qui n'accepte que ses membres."""
    if (track or settings.GH_PLAY_TRACK) != "alpha" or not settings.GH_BETA_JOIN_STEP:
        return None
    return f"https://groups.google.com/g/{settings.GH_BETA_GROUP.split('@')[0]}"


TESTFLIGHT = "https://testflight.apple.com/join/BtSnHKxk"

TEXTS = {
    "en": {
        "hey": "Hey {name},", "hey_anon": "Hey,", "sign": "Thanks for testing!\nNathan, Ghost Hands",
        ("notify", "android"): (
            "You're in the Ghost Hands beta",
            "I just added you to the Ghost Hands beta testers list. You can download the app on Google Play:\n"
            "{link}\n\nOpen the link with the Google account {play_email}: it's the one on the list. If Google Play says "
            "the app isn't available, wait a few minutes and try again.\n\nTell me what you think by replying to this e-mail."),
        ("notify", "android_group"): (
            "You're in the Ghost Hands beta",
            "You can try Ghost Hands on Android now, in two steps with the Google account {play_email}:\n\n"
            "1. Join the testers group (tap « Join group »):\n{group}\n\n2. Install the app from Google Play:\n{link}\n\n"
            "Already testing with an older link? Leave that test first:\n{old}\n\nStay in the group during the test. If Google Play says the app isn't available, wait a few minutes and try "
            "again.\n\nTell me what you think by replying to this e-mail."),
        ("notify", "ios"): (
            "Your Ghost Hands beta on iPhone",
            "You asked to try Ghost Hands on iPhone. Here is the link to install it with TestFlight:\n{link}\n\n"
            "If TestFlight isn't on your iPhone yet, the link takes you to the App Store first: install it, then open the "
            "same link again.\n\nTell me what you think by replying to this e-mail."),
        ("remind", "android"): (
            "Ghost Hands is waiting for you on Google Play",
            "A week ago I added you to the Ghost Hands beta, but it looks like you haven't opened the app yet. "
            "Here is the link again:\n{link}\n\nUse the Google account {play_email}. Any trouble? Just reply to this e-mail."),
        ("move", "android"): (
            "Ghost Hands beta: new link on Google Play",
            "The Ghost Hands beta is moving to a new test on Google Play. To keep getting updates, with the Google "
            "account {play_email}:\n\n1. Leave the old test: open {old} and tap « Leave the program ».\n\n"
            "2. Accept the new test, then update the app:\n{link}\n\n3. Keep the app installed for at least 14 days: "
            "Google requires it before the public release.\n\nAny trouble? Just reply to this e-mail."),
        ("move", "android_group"): (
            "Ghost Hands beta: new link on Google Play",
            "The Ghost Hands beta is moving to a new test on Google Play. To keep getting updates, with the Google "
            "account {play_email}:\n\n1. Leave the old test: open {old} and tap « Leave the program ».\n\n"
            "2. Join the testers group (tap « Join group »):\n{group}\n\n3. Accept the new test, then update the app:\n"
            "{link}\n\n4. Keep the app installed and stay in the group for at least 14 days: Google requires it before "
            "the public release.\n\nAny trouble? Just reply to this e-mail."),
        ("remind", "android_group"): (
            "Ghost Hands is waiting for you on Google Play",
            "A week ago I sent you the Ghost Hands beta, but it looks like you haven't opened the app yet. With the "
            "Google account {play_email}:\n\n1. Join the testers group:\n{group}\n\n2. Install the app:\n{link}\n\n"
            "Any trouble? Just reply to this e-mail."),
        ("remind", "ios"): (
            "Ghost Hands is waiting for you on iPhone",
            "A week ago I sent you the Ghost Hands beta, but it looks like you haven't opened the app yet. "
            "Here is the TestFlight link again:\n{link}\n\nAny trouble? Just reply to this e-mail."),
    },
    "fr": {
        "hey": "Salut {name},", "hey_anon": "Salut,", "sign": "Merci de tester !\nNathan, Ghost Hands",
        ("notify", "android"): (
            "Tu fais partie de la bêta de Ghost Hands",
            "Je viens de t'ajouter à la liste des testeurs de la bêta de Ghost Hands. Tu peux télécharger l'app sur "
            "Google Play :\n{link}\n\nOuvre le lien avec le compte Google {play_email} : c'est lui qui est sur la liste. "
            "Si Google Play dit que l'app n'est pas disponible, attends quelques minutes et réessaie.\n\n"
            "Dis-moi ce que tu en penses en répondant à cet e-mail."),
        ("notify", "android_group"): (
            "Tu fais partie de la bêta de Ghost Hands",
            "Tu peux essayer Ghost Hands sur Android, en deux étapes avec le compte Google {play_email} :\n\n"
            "1. Rejoins le groupe des testeurs (bouton « Rejoindre le groupe ») :\n{group}\n\n"
            "2. Installe l'app depuis Google Play :\n{link}\n\nTu testais déjà avec un ancien lien ? Quitte d'abord ce "
            "test :\n{old}\n\nReste dans le groupe pendant le test. Si Google Play dit "
            "que l'app n'est pas disponible, attends quelques minutes et réessaie.\n\n"
            "Dis-moi ce que tu en penses en répondant à cet e-mail."),
        ("notify", "ios"): (
            "Ta bêta de Ghost Hands sur iPhone",
            "Tu as demandé à essayer Ghost Hands sur iPhone. Voici le lien pour l'installer avec TestFlight :\n{link}\n\n"
            "Si TestFlight n'est pas encore sur ton iPhone, le lien t'envoie d'abord sur l'App Store : installe-le, puis "
            "rouvre le même lien.\n\nDis-moi ce que tu en penses en répondant à cet e-mail."),
        ("remind", "android"): (
            "Ghost Hands t'attend sur Google Play",
            "Je t'ai ajouté à la bêta de Ghost Hands il y a une semaine, mais tu n'as pas encore ouvert l'app. "
            "Voici à nouveau le lien :\n{link}\n\nUtilise le compte Google {play_email}. Un souci ? Réponds simplement à "
            "cet e-mail."),
        ("move", "android"): (
            "Bêta de Ghost Hands : nouveau lien sur Google Play",
            "La bêta de Ghost Hands change de test sur Google Play. Pour continuer à recevoir les mises à jour, avec le "
            "compte Google {play_email} :\n\n1. Quitte l'ancien test : ouvre {old} et appuie sur « Quitter le "
            "programme ».\n\n2. Accepte le nouveau test, puis mets l'app à jour :\n{link}\n\n3. Garde l'app installée "
            "au moins 14 jours : Google l'exige avant la sortie publique.\n\nUn souci ? Réponds simplement à cet e-mail."),
        ("move", "android_group"): (
            "Bêta de Ghost Hands : nouveau lien sur Google Play",
            "La bêta de Ghost Hands change de test sur Google Play. Pour continuer à recevoir les mises à jour, avec le "
            "compte Google {play_email} :\n\n1. Quitte l'ancien test : ouvre {old} et appuie sur « Quitter le "
            "programme ».\n\n2. Rejoins le groupe des testeurs (bouton « Rejoindre le groupe ») :\n{group}\n\n"
            "3. Accepte le nouveau test, puis mets l'app à jour :\n{link}\n\n4. Garde l'app installée et reste dans le "
            "groupe au moins 14 jours : Google l'exige avant la sortie publique.\n\nUn souci ? Réponds simplement à cet "
            "e-mail."),
        ("remind", "android_group"): (
            "Ghost Hands t'attend sur Google Play",
            "Je t'ai envoyé la bêta de Ghost Hands il y a une semaine, mais tu n'as pas encore ouvert l'app. Avec le "
            "compte Google {play_email} :\n\n1. Rejoins le groupe des testeurs :\n{group}\n\n2. Installe l'app :\n"
            "{link}\n\nUn souci ? Réponds simplement à cet e-mail."),
        ("remind", "ios"): (
            "Ghost Hands t'attend sur iPhone",
            "Je t'ai envoyé la bêta de Ghost Hands il y a une semaine, mais tu n'as pas encore ouvert l'app. "
            "Voici à nouveau le lien TestFlight :\n{link}\n\nUn souci ? Réponds simplement à cet e-mail."),
    },
}


def build(kind: str, platform: str, lang: str, name: str, play_email: str,
          track: Optional[str] = None) -> tuple[str, str]:
    t = TEXTS.get(lang, TEXTS["en"])
    group = group_link(track) if platform == "android" else None
    subject, body = t[(kind, "android_group" if group else platform)]
    hey = t["hey"].format(name=name) if name else t["hey_anon"]
    link = play_link(track) if platform == "android" else TESTFLIGHT
    text = body.format(link=link, group=group, old=PLAY_LINKS["internal"], play_email=play_email)
    return subject, f"{hey}\n\n{text}\n\n{t['sign']}"
