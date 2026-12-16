"""Communauté de démonstration de l'app Ghost Hands : quelques comptes avec un @pseudo, chacun ses morceaux publiés
(batterie, piano, guitare, violon), des likes, des commentaires, une amitié et une conversation avec le compte de
vérification Apple. Sert à la vérification des stores et aux captures : la communauté n'est jamais vide, et il y a du
contenu d'autrui à signaler ou à bloquer.

Tourne aussi en production. Idempotent : relancer ne duplique rien et remet les morceaux dans leur état de départ.
`--remove` supprime les comptes de démo et tout ce qu'ils ont publié (cascade).

Adresses en @example.com (domaine réservé) : aucun e-mail ne part, et personne ne peut se connecter à ces comptes
(mot de passe aléatoire jamais conservé).

Usage (depuis api/) :
    python -m scripts.seed_ghosthands_demo
    python -m scripts.seed_ghosthands_demo --remove
"""
import argparse
import asyncio
import secrets
from datetime import timedelta

from sqlalchemy import delete, select

from src.core.database import AsyncSessionLocal
from src.core.security import hash_password
from src.core.time import utcnow
from src.ghosthands.social.common import pair
from src.ghosthands.social.models import GhComment, GhFriendship, GhMessage, GhProfile, GhThread
from src.models.music import (SUBMISSION_PENDING, MusicComposition, MusicCompositionSubmission,
                              MusicCompositionVote)
from src.models.user import User
from src.services import music_compositions as mc

REVIEW_EMAIL = "contact+review@chapote.fr"
HIHAT, CRASH, SNARE, TOM_HI, TOM_MID, FLOOR, RIDE, KICK = 1, 2, 3, 4, 5, 6, 7, 8
RIGHT, LEFT = 2, 1


def drums(bars: int, per_bar, fill=None) -> list[list[int]]:
    """Répète le motif d'une mesure (`per_bar` : [(pas, piste, vélocité)]) ; `fill` remplace la dernière mesure."""
    out = []
    for b in range(bars):
        pattern = fill if fill and b == bars - 1 else per_bar
        out += [[b * 16 + s, lane, v] for s, lane, v in pattern]
    return [[0, CRASH, 110], *out]


ROCK = [*((s, HIHAT, 80 if s % 4 else 100) for s in range(0, 16, 2)), (0, KICK, 110), (8, KICK, 105),
        (4, SNARE, 110), (12, SNARE, 110)]
ROCK_FILL = [*ROCK[:9], (8, TOM_HI, 100), (10, TOM_MID, 100), (12, FLOOR, 105), (14, FLOOR, 110), (4, SNARE, 110)]
FUNK = [*((s, HIHAT, 70 if s % 2 else 95) for s in range(16)), (0, KICK, 110), (6, KICK, 95), (10, KICK, 100),
        (4, SNARE, 115), (12, SNARE, 115), (15, SNARE, 50)]
FOUR_FLOOR = [*((s, KICK, 110) for s in (0, 4, 8, 12)), *((s, HIHAT, 90) for s in (2, 6, 10, 14)),
              (4, SNARE, 100), (12, SNARE, 100)]
RIDE_SWING = [*((s, RIDE, 90) for s in (0, 4, 7, 8, 12, 15)), (4, SNARE, 60), (12, SNARE, 60), (0, KICK, 80)]


def melody(notes: list[tuple[int, int]], hand: int = RIGHT, vel: int = 90, start: int = 0) -> list[list[int]]:
    """[(note MIDI, durée en pas)] jouées à la suite."""
    out, step = [], start
    for pitch, length in notes:
        if pitch:
            out.append([step, pitch, vel, hand, length])
        step += length
    return out


def chords(progression: list[tuple[int, ...]], length: int = 16) -> list[list[int]]:
    """Un accord par mesure : la première note à la main gauche, les autres à la droite."""
    out = []
    for i, (bass, *upper) in enumerate(progression):
        out.append([i * length, bass, 85, LEFT, length])
        out += [[i * length, p, 75, RIGHT, length] for p in upper]
    return out


def arpeggio(progression: list[tuple[int, ...]], pattern=(0, 1, 2, 3, 2, 1, 2, 3)) -> list[list[int]]:
    """Accords égrenés en croches, une mesure chacun."""
    out = []
    for i, chord in enumerate(progression):
        out += [[i * 16 + j * 2, chord[k], 80 if j else 95, LEFT if k == 0 else RIGHT, 2] for j, k in enumerate(pattern)]
    return out


ODE = [(64, 4), (64, 4), (65, 4), (67, 4), (67, 4), (65, 4), (64, 4), (62, 4),
       (60, 4), (60, 4), (62, 4), (64, 4), (64, 6), (62, 2), (62, 8)]
CANON = [(78, 8), (76, 8), (74, 8), (73, 8), (71, 8), (69, 8), (71, 8), (73, 8)]
GREENSLEEVES = [(69, 4), (72, 8), (74, 4), (76, 6), (77, 2), (76, 4), (74, 8), (71, 4), (67, 6), (69, 2), (71, 4),
                (72, 8), (69, 4), (69, 6), (68, 2), (69, 4), (71, 8), (68, 4), (64, 8), (0, 4)]

# (pseudo, nom affiché, bio, [(titre, instrument, bpm, mesures, temps par mesure, notes, jours écoulés)])
ACCOUNTS = (
    ("lena.drums", "Lena", "Drummer for 6 years. Grooves, fills and the odd blast beat.", [
        ("Rock groove with a fill", "batterie", 100, 4, 4, drums(4, ROCK, ROCK_FILL), 6),
        ("Funky sixteenths", "batterie", 96, 4, 4, drums(4, FUNK), 3),
    ]),
    ("marco.keys", "Marco", "Piano teacher. I post easy arrangements for my students.", [
        ("Ode to Joy, easy right hand", "piano", 92, 4, 4, melody(ODE), 5),
        ("Chill chords in C", "piano", 72, 4, 4,
         chords([(48, 64, 67, 72), (45, 64, 69, 72), (41, 65, 69, 72), (43, 62, 67, 71)]), 2),
    ]),
    ("sam.strings", "Sam", "Violin and guitar. Public domain classics, slowly.", [
        ("Canon in D, opening line", "violon", 70, 4, 4, melody(CANON, hand=0), 4),
        ("Greensleeves on guitar", "guitare", 90, 10, 3, melody(GREENSLEEVES, hand=RIGHT, vel=85), 2),
        ("Folk picking in C and G", "guitare", 88, 4, 4,
         arpeggio([(48, 55, 60, 64), (43, 55, 59, 62), (45, 57, 60, 64), (43, 55, 59, 62)]), 1),
    ]),
    ("jules.beats", "Jules", "Bedroom producer learning real drums.", [
        ("Four on the floor", "batterie", 120, 4, 4, drums(4, FOUR_FLOOR), 4),
        ("Jazz ride for beginners", "batterie", 110, 4, 4, drums(4, RIDE_SWING), 1),
    ]),
)
COMMENTS = (
    ("marco.keys", "Rock groove with a fill", "That fill at the end is so clean!"),
    ("jules.beats", "Rock groove with a fill", "Learned it in 10 minutes at 60%, thanks"),
    ("lena.drums", "Ode to Joy, easy right hand", "My first song on piano, perfect pace"),
    ("sam.strings", "Chill chords in C", "Nice voicings, I'll try them on guitar"),
    ("lena.drums", "Canon in D, opening line", "Beautiful. Could you post the next part?"),
    ("marco.keys", "Greensleeves on guitar", "Love the 3/4 feel"),
    ("sam.strings", "Four on the floor", "Simple and fun, great for warming up"),
    ("lena.drums", "Jazz ride for beginners", "Keep the ride light and it swings!"),
)
VOTES = {
    "lena.drums": ("Ode to Joy, easy right hand", "Canon in D, opening line", "Four on the floor"),
    "marco.keys": ("Rock groove with a fill", "Funky sixteenths", "Greensleeves on guitar", "Canon in D, opening line"),
    "sam.strings": ("Rock groove with a fill", "Chill chords in C", "Jazz ride for beginners"),
    "jules.beats": ("Rock groove with a fill", "Ode to Joy, easy right hand", "Folk picking in C and G"),
}
FRIENDS = (("lena.drums", "jules.beats"), ("marco.keys", "sam.strings"))
REVIEW_MESSAGES = ("Hi! Welcome to Ghost Hands 👋", "Try my rock groove at 60% tempo first, then speed it up.")


def email_of(handle: str) -> str:
    return f"gh-demo-{handle.replace('.', '-')}@example.com"


async def _user(db, handle: str, name: str) -> User:
    email = email_of(handle)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, name=name, hashed_password=hash_password(secrets.token_urlsafe(32)),
                    auth_source="local", email_verified=True, is_active=True)
        db.add(user)
        await db.flush()
    return user


async def _compose(db, user: User, title: str, instrument: str, bpm: int, bars: int, beats: int, notes,
                   days_ago: int) -> MusicCompositionSubmission:
    body = mc.CompositionIn(title=title, instrument=instrument, bpm=bpm, bars=bars, beats_per_bar=beats, notes=notes)
    c = (await db.execute(select(MusicComposition).where(MusicComposition.owner_id == user.id,
                                                         MusicComposition.title == title))).scalar_one_or_none()
    when = utcnow() - timedelta(days=days_ago, hours=secrets.randbelow(10))
    if c is None:
        c = MusicComposition(owner_id=user.id, created_at=when)
        db.add(c)
    mc.apply(c, body)
    await db.flush()
    s = (await db.execute(select(MusicCompositionSubmission).where(
        MusicCompositionSubmission.composition_id == c.id))).scalar_one_or_none()
    if s is None:
        s = MusicCompositionSubmission(composition_id=c.id, user_id=user.id, created_at=when, consent_at=when)
        db.add(s)
    s.snapshot, s.credit_name, s.consent_terms, s.status = mc.snapshot(c), user.name, mc.CONSENT_TERMS, SUBMISSION_PENDING
    await db.flush()
    return s


async def _befriend(db, a: int, b: int) -> None:
    low, high = pair(a, b)
    f = (await db.execute(select(GhFriendship).where(GhFriendship.low_id == low, GhFriendship.high_id == high))
         ).scalar_one_or_none()
    if f is None:
        now = utcnow()
        db.add(GhFriendship(low_id=low, high_id=high, requester_id=a, status="accepted", accepted_at=now))
    else:
        f.status = "accepted"


async def _greet(db, sender: int, to: int) -> None:
    low, high = pair(sender, to)
    if (await db.execute(select(GhThread).where(GhThread.low_id == low, GhThread.high_id == high))).scalar_one_or_none():
        return
    t = GhThread(low_id=low, high_id=high, status="open")
    db.add(t)
    await db.flush()
    for body in REVIEW_MESSAGES:
        db.add(GhMessage(thread_id=t.id, sender_id=sender, body=body))


async def seed() -> list[str]:
    report = []
    async with AsyncSessionLocal() as db:
        users: dict[str, User] = {}
        posts: dict[str, MusicCompositionSubmission] = {}
        for handle, name, bio, songs in ACCOUNTS:
            user = users[handle] = await _user(db, handle, name)
            profile = await db.get(GhProfile, user.id)
            if profile is None:
                profile = GhProfile(user_id=user.id, handle=handle)
                db.add(profile)
            profile.display_name, profile.bio, profile.hidden_at = name, bio, None
            for title, *rest in songs:
                posts[title] = await _compose(db, user, title, *rest)
            report.append(f"@{handle} : {len(songs)} morceaux")
        for handle, title, body in COMMENTS:
            sid, uid = posts[title].id, users[handle].id
            exists = (await db.execute(select(GhComment.id).where(GhComment.submission_id == sid, GhComment.user_id == uid,
                                                                  GhComment.body == body))).first()
            if not exists:
                db.add(GhComment(submission_id=sid, user_id=uid, body=body))
        for handle, titles in VOTES.items():
            uid = users[handle].id
            for title in titles:
                sid = posts[title].id
                if not (await db.execute(select(MusicCompositionVote.id).where(
                        MusicCompositionVote.submission_id == sid, MusicCompositionVote.user_id == uid))).first():
                    db.add(MusicCompositionVote(submission_id=sid, user_id=uid))
        for a, b in FRIENDS:
            await _befriend(db, users[a].id, users[b].id)
        review = (await db.execute(select(User).where(User.email == REVIEW_EMAIL))).scalar_one_or_none()
        if review is not None:
            await _befriend(db, users["lena.drums"].id, review.id)
            await _greet(db, users["lena.drums"].id, review.id)
            report.append(f"{REVIEW_EMAIL} : ami de @lena.drums, conversation ouverte")
        else:
            report.append(f"{REVIEW_EMAIL} introuvable : pas d'ami ni de conversation de démo")
        report.append(f"{len(COMMENTS)} commentaires, {sum(map(len, VOTES.values()))} likes")
        await db.commit()
    return report


async def remove() -> int:
    emails = [email_of(handle) for handle, *_ in ACCOUNTS]
    async with AsyncSessionLocal() as db:
        n = (await db.execute(delete(User).where(User.email.in_(emails)))).rowcount
        await db.commit()
    return n


def main() -> None:
    parser = argparse.ArgumentParser(description="Communauté de démonstration de Ghost Hands.")
    parser.add_argument("--remove", action="store_true", help="supprime les comptes de démo et leurs publications")
    args = parser.parse_args()
    if args.remove:
        print(f"{asyncio.run(remove())} compte(s) de démo supprimé(s)")
        return
    for line in asyncio.run(seed()):
        print(line)


if __name__ == "__main__":
    main()
