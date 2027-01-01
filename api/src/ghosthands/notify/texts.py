"""Textes des notifications, dans la langue de l'app sur le téléphone (anglais par défaut)."""
from typing import Optional

TEXTS = {
    "like": {"en": ("{title}", "@{handle} liked your song."),
             "fr": ("{title}", "@{handle} a aimé votre morceau.")},
    "like_anon": {"en": ("{title}", "Someone liked your song."),
                  "fr": ("{title}", "Quelqu'un a aimé votre morceau.")},
    "comment": {"en": ("@{handle} commented on {title}", "{body}"),
                "fr": ("@{handle} a commenté {title}", "{body}")},
    "friend_request": {"en": ("Friend request", "@{handle} wants to be your friend."),
                       "fr": ("Demande d'ami", "@{handle} veut être votre ami.")},
    "friend_accept": {"en": ("New friend", "@{handle} accepted your friend request."),
                      "fr": ("Nouvel ami", "@{handle} a accepté votre demande d'ami.")},
    "message": {"en": ("@{handle}", "{body}"), "fr": ("@{handle}", "{body}")},
    "message_song": {"en": ("@{handle}", "Sent you a song."), "fr": ("@{handle}", "Vous a envoyé un morceau.")},
    "request": {"en": ("Message request", "@{handle} wants to send you a message."),
                "fr": ("Demande de message", "@{handle} veut vous envoyer un message.")},
    "daily": {"en": ("Song of the day", "The community elected {title}. It becomes a Ghost Hands video."),
              "fr": ("Morceau du jour", "La communauté a élu {title}. Il devient une vidéo Ghost Hands.")},
    "streak": {"en": ("Your {n}-day streak ends tonight", "One minute of practice is enough. Tap to play."),
               "fr": ("Votre série de {n} jours s'arrête ce soir", "Une minute de pratique suffit. Touchez pour jouer.")},
    "songday": {"en": ("New song of the day", "{title} was elected by the community. Come play it."),
                "fr": ("Nouveau morceau du jour", "La communauté a élu {title}. Venez le jouer.")},
    "beaten": {"en": ("{title}", "@{handle} just beat your score. Take it back."),
               "fr": ("{title}", "@{handle} vient de battre votre score. Reprenez la tête.")},
    "referral": {"en": ("Referral rewarded", "@{handle} joined thanks to you: one month of Player is yours."),
                 "fr": ("Parrainage récompensé", "@{handle} vous a rejoint : un mois de Joueur vous est offert.")},
    "referral_welcome": {"en": ("Welcome gift", "One month of Player is yours, thanks to your friend's code."),
                         "fr": ("Cadeau de bienvenue", "Un mois de Joueur vous est offert grâce au code de votre ami.")},
    "challenge": {"en": ("Challenge from @{handle}", "Beat their score on {title}."),
                  "fr": ("Défi de @{handle}", "Battez son score sur {title}.")},
    "sanction": {"en": ("Content removed", "One of your contents was removed by moderation. Tap to see why or appeal."),
                 "fr": ("Contenu retiré", "Un de vos contenus a été retiré par la modération. Touchez pour voir pourquoi ou contester.")},
    "feedback_bug": {"en": ("Bug reported by {who}", "{body}"), "fr": ("Bug signalé par {who}", "{body}")},
    "feedback_idea": {"en": ("Idea from {who}", "{body}"), "fr": ("Idée de {who}", "{body}")},
    "feedback_other": {"en": ("Feedback from {who}", "{body}"), "fr": ("Avis de {who}", "{body}")},
    "feedback_rating": {"en": ("{who} rated the app", "{body}"), "fr": ("{who} a noté l'app", "{body}")},
    "feedback_message": {"en": ("{who} replied", "{body}"), "fr": ("{who} vous a répondu", "{body}")},
    "feedback_reply": {"en": ("Reply to your feedback", "{body}"), "fr": ("Réponse à votre avis", "{body}")},
    "feedback_fixed": {"en": ("Fixed, thanks to you", "The bug you reported is fixed: {body}"),
                       "fr": ("Corrigé, grâce à vous", "Le bug que vous avez signalé est corrigé : {body}")},
    "offer_downgrade": {"en": ("Personal offer", "Get Creator back at a lower price. Offer valid for 48 hours."),
                        "fr": ("Offre personnalisée", "Retrouvez Créateur à prix réduit. Offre valable 48 heures.")},
    "offer_winback": {"en": ("Personal offer", "Pick up your subscription at a lower price. Offer valid for 48 hours."),
                      "fr": ("Offre personnalisée", "Reprenez votre abonnement à prix réduit. Offre valable 48 heures.")},
    "offer_upgrade": {"en": ("Personal offer", "Try Creator at a lower price. Offer valid for 48 hours."),
                      "fr": ("Offre personnalisée", "Essayez Créateur à prix réduit. Offre valable 48 heures.")},
}

# Relances d'un compte inactif, dans l'ordre d'envoi, puis à nouveau depuis la première.
COMEBACK = (
    {"en": ("Your ghost hands miss you", "One minute is enough to get back into it. Pick a song and play."),
     "fr": ("Vos mains fantômes s'ennuient", "Une minute suffit pour s'y remettre. Choisissez un morceau et jouez.")},
    {"en": ("Every song is also a game", "Tap the notes in rhythm and climb the leaderboard. Which song will you win?"),
     "fr": ("Chaque morceau est aussi un jeu", "Touchez les notes en rythme et grimpez au classement. Lequel allez-vous gagner ?")},
    {"en": ("You are not playing alone anymore", "The other instruments of the song now play along with you. Come hear it."),
     "fr": ("Vous ne jouez plus tout seul", "Les autres instruments du morceau vous accompagnent. Venez écouter ça.")},
    {"en": ("That hard part? Loop it", "Slow it down, repeat it, and your hands will know it."),
     "fr": ("Ce passage difficile ? En boucle", "Ralentissez-le, répétez-le, et vos mains le connaîtront.")},
    {"en": ("Drums, piano, guitar or violin?", "Try an instrument you have never played. The ghost hands show you how."),
     "fr": ("Batterie, piano, guitare ou violon ?", "Essayez un instrument jamais joué. Les mains fantômes vous montrent.")},
    {"en": ("A friend to beat?", "Set a score on a song you love, then challenge them to do better."),
     "fr": ("Un ami à battre ?", "Faites un score sur un morceau que vous aimez, puis défiez-le de faire mieux.")},
    {"en": ("What is the community playing?", "Songs shared by other players are waiting in the feed. Find your next one."),
     "fr": ("Que joue la communauté ?", "Les morceaux des autres joueurs vous attendent dans le feed. Trouvez le prochain.")},
    {"en": ("One song, right now", "Open Ghost Hands, press play, follow the hands. That's all it takes."),
     "fr": ("Un morceau, là, maintenant", "Ouvrez Ghost Hands, lancez la lecture, suivez les mains. C'est tout.")},
)
# Mêmes relances pour une app qui n'est plus à jour ; {how} dit où la mettre à jour.
COMEBACK_UPDATE = (
    {"en": ("Ghost Hands has changed a lot", "A new version is waiting for you. {how}"),
     "fr": ("Ghost Hands a beaucoup changé", "Une nouvelle version vous attend. {how}")},
    {"en": ("You are missing the new features", "Game modes, home screen widgets, backing instruments. {how}"),
     "fr": ("Vous ratez les nouveautés", "Modes de jeu, widgets, instruments qui vous accompagnent. {how}")},
    {"en": ("A better Ghost Hands is ready", "Smoother, with more to play. {how}"),
     "fr": ("Un meilleur Ghost Hands est prêt", "Plus fluide, avec plus à jouer. {how}")},
    {"en": ("Still on the old version?", "The new one takes a minute to install. {how}"),
     "fr": ("Toujours sur l'ancienne version ?", "La nouvelle s'installe en une minute. {how}")},
)
HOW = {
    "window": {"en": "Tap to update.", "fr": "Touchez pour mettre à jour."},
    "android": {"en": "Get it on music.chapote.fr/beta", "fr": "Installez la nouvelle sur music.chapote.fr/beta"},
    "ios": {"en": "Update it in TestFlight.", "fr": "Mettez-la à jour dans TestFlight."},
}


def short(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def render(event: str, lang: str, values: dict) -> tuple[str, str]:
    title, body = TEXTS[event].get(lang) or TEXTS[event]["en"]
    values = {k: short(str(v)) for k, v in values.items()}
    return title.format(**values), body.format(**values)


def comeback(count: int, lang: str, how: Optional[str]) -> tuple[str, str]:
    """Relance numéro `count` (à partir de 0). `how` : clé de `HOW` pour une app à mettre à jour, sinon None."""
    pool = COMEBACK_UPDATE if how else COMEBACK
    texts = pool[count % len(pool)]
    title, body = texts.get(lang) or texts["en"]
    return title, body.format(how=HOW[how].get(lang) or HOW[how]["en"]) if how else body
