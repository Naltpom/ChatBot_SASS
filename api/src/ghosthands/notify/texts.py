"""Textes des notifications, dans la langue de l'app sur le téléphone (anglais par défaut)."""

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


def short(text: str, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def render(event: str, lang: str, values: dict) -> tuple[str, str]:
    title, body = TEXTS[event].get(lang) or TEXTS[event]["en"]
    values = {k: short(str(v)) for k, v in values.items()}
    return title.format(**values), body.format(**values)
