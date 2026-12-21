"""E-mails de la bêta de l'app : premier e-mail (« notify ») et relance (« remind »), par plateforme et par langue."""
from src.core.config import settings

PLAY_LINKS = {"internal": "https://play.google.com/apps/internaltest/4701662395411152133",
              "alpha": "https://play.google.com/apps/testing/fr.chapote.ghosthands"}


def play_link() -> str:
    return PLAY_LINKS.get(settings.GH_PLAY_TRACK, PLAY_LINKS["internal"])


TESTFLIGHT = "https://testflight.apple.com/join/BtSnHKxk"

TEXTS = {
    "en": {
        "hey": "Hey {name},", "hey_anon": "Hey,", "sign": "Thanks for testing!\nNathan, Ghost Hands",
        ("notify", "android"): (
            "You're in the Ghost Hands beta",
            "I just added you to the Ghost Hands beta testers list. You can download the app on Google Play:\n"
            "{link}\n\nOpen the link with the Google account {play_email}: it's the one on the list. If Google Play says "
            "the app isn't available, wait a few minutes and try again.\n\nTell me what you think by replying to this e-mail."),
        ("notify", "ios"): (
            "Your Ghost Hands beta on iPhone",
            "You asked to try Ghost Hands on iPhone. Here is the link to install it with TestFlight:\n{link}\n\n"
            "If TestFlight isn't on your iPhone yet, the link takes you to the App Store first: install it, then open the "
            "same link again.\n\nTell me what you think by replying to this e-mail."),
        ("remind", "android"): (
            "Ghost Hands is waiting for you on Google Play",
            "A week ago I added you to the Ghost Hands beta, but it looks like you haven't opened the app yet. "
            "Here is the link again:\n{link}\n\nUse the Google account {play_email}. Any trouble? Just reply to this e-mail."),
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
        ("remind", "ios"): (
            "Ghost Hands t'attend sur iPhone",
            "Je t'ai envoyé la bêta de Ghost Hands il y a une semaine, mais tu n'as pas encore ouvert l'app. "
            "Voici à nouveau le lien TestFlight :\n{link}\n\nUn souci ? Réponds simplement à cet e-mail."),
    },
}


def build(kind: str, platform: str, lang: str, name: str, play_email: str) -> tuple[str, str]:
    t = TEXTS.get(lang, TEXTS["en"])
    subject, body = t[(kind, platform)]
    hey = t["hey"].format(name=name) if name else t["hey_anon"]
    link = play_link() if platform == "android" else TESTFLIGHT
    return subject, f"{hey}\n\n{body.format(link=link, play_email=play_email)}\n\n{t['sign']}"
