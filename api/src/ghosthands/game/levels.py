"""Niveaux des deux jeux, Tuiles et Glisse : mêmes règles d'accès, classements et essai du jour séparés."""
from typing import Literal

Level = Literal["easy", "normal", "hard", "deathmatch", "speedrun",
                "slide", "slide3", "slide4", "slide_death", "slide_speed"]
HARD = {"hard", "slide4"}
SUBSCRIBERS = {"deathmatch", "speedrun", "slide_death", "slide_speed"}
SPEEDRUNS = {"speedrun", "slide_speed"}


def hard_of(level: str) -> str:
    """Le Difficile du même jeu, celui de l'essai gratuit du jour."""
    return "slide4" if level.startswith("slide") else "hard"
