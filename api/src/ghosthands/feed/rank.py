"""Classement « Pour toi », sans base : goûts appris des gestes, score d'une carte, sélection avec exploration et
diversité. Les poids sont la seule chose à régler pour changer le comportement du feed."""
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable, Optional

ACTIONS = ("view", "skip", "done", "replay", "like", "comment", "save", "share", "learn", "battle", "follow", "search",
           "nope")
WEIGHTS = {"skip": -2.0, "done": 3.0, "replay": 4.0, "like": 5.0, "comment": 6.0, "save": 7.0, "share": 8.0,
           "learn": 8.0, "battle": 9.0, "follow": 6.0, "search": 3.0, "nope": -15.0}
SKIP_MS = 2000
HALF_LIFE_DAYS = 14.0
SEARCH_DAYS = 7
NOPE_DAYS = 90
SEEN_DAYS = 3
FRESH_HOURS = 72.0
SEEN_FACTOR = 0.25
MIX = {"taste": 0.55, "quality": 0.25, "fresh": 0.10, "friends": 0.10}
# Petit bonus des publications d'un abonné Créateur : départage sans passer devant les goûts.
CREATOR_BOOST = 0.04
PAGE = 10
EXPLORE = 3
EXPLORE_NEW = 5
NEW_USER_EVENTS = 20
SEED_WEIGHT = 3.0


@dataclass
class Card:
    key: str
    instrument: str
    level: Optional[int]
    bpm: Optional[int]
    density: Optional[float]
    composer: Optional[str]
    piece: Optional[str]
    style: Optional[str]
    author_id: Optional[int]
    created_at: Optional[datetime]
    likes: int = 0
    views: int = 0
    completes: int = 0
    friend_likes: int = 0
    friend_author: bool = False
    creator: bool = False
    score: float = 0.0
    traits: list[str] = field(default_factory=list)


@dataclass
class Event:
    item: str
    action: str
    ms: int
    at: datetime


def tempo_bucket(bpm: Optional[int]) -> Optional[str]:
    if not bpm:
        return None
    return "slow" if bpm < 90 else "mid" if bpm < 130 else "fast"


def density_bucket(d: Optional[float]) -> Optional[str]:
    if d is None:
        return None
    return "calm" if d < 2.5 else "busy" if d < 6 else "dense"


def traits_of(c: Card) -> list[str]:
    """Le « rythme » d'un morceau = son tempo et sa densité de notes, rangés en trois classes chacun."""
    out = [f"i:{c.instrument}", f"l:{c.level}" if c.level else None, f"t:{tempo_bucket(c.bpm)}" if c.bpm else None,
           f"d:{density_bucket(c.density)}" if c.density is not None else None,
           f"c:{c.composer.lower()}" if c.composer else None, f"p:{c.piece}" if c.piece else None,
           f"s:{c.style}" if c.style else None, f"a:{c.author_id}" if c.author_id else "a:official"]
    return [t for t in out if t]


def gesture_weight(e: Event) -> float:
    """Une vue compte selon sa durée : un passage éclair est un rejet, une vue longue ne vaut rien tant que la
    carte n'a pas été écoutée jusqu'au bout (`done`)."""
    if e.action == "view":
        return WEIGHTS["skip"] if e.ms < SKIP_MS else 0.0
    return WEIGHTS.get(e.action, 0.0)


def decay(at: datetime, now: datetime) -> float:
    return 0.5 ** (max(0.0, (now - at).total_seconds()) / 86400 / HALF_LIFE_DAYS)


def taste(events: Iterable[Event], traits: dict[str, list[str]], now: datetime,
          seed: Iterable[str] = ()) -> dict[str, float]:
    out: dict[str, float] = {t: SEED_WEIGHT for t in seed}
    for e in events:
        if e.action == "search" and now - e.at > timedelta(days=SEARCH_DAYS):
            continue
        w = gesture_weight(e) * decay(e.at, now)
        for t in traits.get(e.item, ()):
            out[t] = out.get(t, 0.0) + w
    return out


def _smoothed(hits: int, total: int, prior: float, weight: float) -> float:
    return (hits + prior * weight) / (total + weight)


def quality(c: Card) -> float:
    """Taux lissés : un morceau vu 3 fois ne passe pas devant un morceau vu 300 fois sur un coup de chance."""
    return 0.5 * min(1.0, _smoothed(c.likes, c.views, 0.1, 20) * 5) + 0.5 * _smoothed(c.completes, c.views, 0.3, 10)


def freshness(c: Card, now: datetime) -> float:
    if c.created_at is None:
        return 0.0
    hours = (now - c.created_at).total_seconds() / 3600
    return max(0.0, 1.0 - hours / FRESH_HOURS)


def score_all(cards: list[Card], prefs: dict[str, float], now: datetime, seen: set[str], loved: set[str]) -> None:
    raws = [sum(prefs.get(t, 0.0) for t in c.traits) for c in cards]
    scale = max(1.0, sum(abs(r) for r in raws) / max(1, len(raws)))
    for c, raw in zip(cards, raws):
        social = 1.0 if c.friend_author else min(1.0, c.friend_likes / 3)
        c.score = (MIX["taste"] * (0.5 + 0.5 * math.tanh(raw / scale)) + MIX["quality"] * quality(c)
                   + MIX["fresh"] * freshness(c, now) + MIX["friends"] * social + CREATOR_BOOST * c.creator)
        if c.key in seen and c.key not in loved:
            c.score *= SEEN_FACTOR


def _fits(c: Card, picked: list[Card]) -> bool:
    if not picked:
        return True
    last = picked[-1]
    same_author = c.author_id == last.author_id
    return not same_author and not (c.piece and c.piece == last.piece)


def _take(pool: list[Card], picked: list[Card]) -> Optional[Card]:
    for i, c in enumerate(pool):
        if _fits(c, picked):
            return pool.pop(i)
    return pool.pop(0) if pool else None


def select(cards: list[Card], prefs: dict[str, float], n_events: int, rng: random.Random, size: int = PAGE) -> list[Card]:
    """Les meilleures cartes, et quelques-unes prises hors des goûts dominants (autre instrument ou style), parmi
    les bonnes, placées à intervalles réguliers. Jamais le même auteur ni le même morceau d'origine d'affilée."""
    ranked = sorted(cards, key=lambda c: (-c.score, c.key))
    explore_n = EXPLORE_NEW if n_events < NEW_USER_EVENTS else EXPLORE
    top_instrument = max((t for t in prefs if t.startswith("i:")), key=lambda t: prefs[t], default=None)
    top_style = max((t for t in prefs if t.startswith("s:")), key=lambda t: prefs[t], default=None)
    outside = [c for c in ranked if f"i:{c.instrument}" != top_instrument and (not c.style or f"s:{c.style}" != top_style)]
    outside.sort(key=lambda c: -quality(c))
    explore = outside[: max(explore_n * 3, explore_n)]
    rng.shuffle(explore)
    explore = explore[:explore_n]
    main = [c for c in ranked if c not in explore]
    every = max(1, size // max(1, explore_n))
    picked: list[Card] = []
    while len(picked) < size and (main or explore):
        pool = explore if explore and (len(picked) + 1) % every == 0 or not main else main
        c = _take(pool, picked)
        if c is None:
            break
        picked.append(c)
    return picked
