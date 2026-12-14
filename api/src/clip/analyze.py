"""Choix des meilleurs moments : Claude (clé Anthropic des réglages) ou, sans clé, les pics d'audience.

Claude reçoit la transcription horodatée (une ligne par phrase de Whisper), la fiche de la vidéo et les pics de la
courbe « moments les plus revus » ; il rend une liste de clips au format JSON imposé (sorties structurées). Chaque
clip est ensuite recalé sur les mots (`snap`) : il commence au début d'une phrase et finit à la fin d'une phrase,
entre la durée minimale et la durée maximale demandées.

Note du moment (docs/PROTO_CUT_KPIS.md) : Claude note chaque clip sur une grille (accroche, rétention, chute, émotion,
partage, tendance, 0-100) ; la note globale `score` est CALCULÉE ici (`score_from`), jamais prise telle quelle. Sans clé,
`heuristic` remplit la même grille à partir de signaux du texte (débit, questions, exclamations, mots d'accroche, pics
d'audience), marquée `estimated: true`.

Réglages choisis par l'IA (option `auto_settings` du projet) : la sélection choisit aussi la durée de chaque clip
(`duration_reason`), puis `decide_settings` (images de la source prises dans chaque clip) décide style, emplacement des
sous-titres et de l'accroche, cadrage ou montage par calques et suivi, chacun avec une raison (`clip.ai_settings`).
"""
from __future__ import annotations

import base64
import copy
import json
import re
from typing import Optional

from . import kpis

# Grille de la note du moment : poids (somme 1) tirés des signaux de classement publics (docs/PROTO_CUT_KPIS.md).
WEIGHTS = {"hook": 0.25, "flow": 0.20, "payoff": 0.20, "emotion": 0.15, "share": 0.15, "trend": 0.05}
HOOK_FLOOR = 40          # sous cette accroche, la note globale perd (40 − accroche) × 0,5 : un clip sauté ne se rattrape pas
PLATFORM_IDS = ("tiktok", "reels", "shorts")

_SUB = {
    "hook": "Accroche (0-100) : les 1-3 premières secondes retiennent-elles ? Question, affirmation forte, chiffre, tension.",
    "flow": "Rétention (0-100) : rythme, aucun temps mort, compréhensible seul, donne envie de rester jusqu'au bout.",
    "payoff": "Chute (0-100) : une fin qui récompense (révélation, punchline, conclusion nette) ; boucle possible.",
    "emotion": "Émotion (0-100) : rire, surprise, colère, émerveillement, identification.",
    "share": "Partage (0-100) : envie d'envoyer à quelqu'un, d'enregistrer ou de débattre (avis tranché, utile, « c'est tellement toi »).",
    "trend": "Tendance (0-100) : sujet, format ou son dans l'air du temps ; 50 si rien de particulier.",
}
SCORES_SCHEMA = {
    "type": "object",
    "properties": {**{k: {"type": "integer", "description": d} for k, d in _SUB.items()},
                   "why": {"type": "string", "description": "Une phrase en français : le point fort et le point faible du moment."}},
    "required": [*_SUB, "why"],
    "additionalProperties": False,
}
PLATFORM_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "enum": list(PLATFORM_IDS)},
        "fit": {"type": "integer", "description": "Adéquation 0-100 du moment à cette plateforme."},
        "why": {"type": "string", "description": "Pourquoi, en une phrase courte en français."},
    },
    "required": ["id", "fit", "why"],
    "additionalProperties": False,
}

CLIP_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "2 phrases : de quoi parle la vidéo et pour quel public."},
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number", "description": "Début en secondes (horodatage d'une ligne de la transcription)."},
                    "end": {"type": "number", "description": "Fin en secondes (fin d'une ligne de la transcription)."},
                    "title": {"type": "string", "description": "Titre court du clip (6 mots max)."},
                    "hook": {"type": "string", "description": "Texte d'accroche affiché les 3 premières secondes (40 caractères max)."},
                    "reason": {"type": "string", "description": "Pourquoi ce moment peut marcher, en une phrase."},
                    "scores": SCORES_SCHEMA,
                    "advice": {"type": "array", "items": {"type": "string"},
                               "description": "2 à 4 conseils de montage concrets, en français, à l'impératif."},
                    "platforms": {"type": "array", "items": PLATFORM_SCHEMA,
                                  "description": "Les 3 plateformes, de la plus adaptée à la moins adaptée."},
                    "caption": {"type": "string", "description": "Légende de publication (2 phrases max, sans hashtag)."},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["start", "end", "title", "hook", "reason", "scores", "advice", "platforms", "caption", "hashtags"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "clips"],
    "additionalProperties": False,
}

SYSTEM = """Tu es monteur de vidéos courtes (TikTok, Reels, Shorts) et tu découpes des vidéos longues en clips verticaux.

Ce qui fait un bon clip :
- il tient seul : on le comprend sans avoir vu le reste (pas de « comme je disais », pas de référence à un visuel absent) ;
- les 3 premières secondes accrochent : une question, une affirmation forte, un chiffre, une tension, une chute qui arrive ;
- il porte UNE idée complète et finit sur une phrase terminée (une chute, une conclusion, une punchline) ;
- les moments les plus revus (pics d'audience YouTube, s'ils sont donnés) sont des indices forts, pas une obligation.

Règles :
- start et end sont des secondes prises dans la transcription : start = début d'une ligne, end = fin d'une ligne ;
- chaque clip dure entre la durée minimale et la durée maximale demandées ; les clips ne se chevauchent pas ;
- titre, accroche, légende et hashtags sont dans la langue de la vidéo ; l'accroche ne répète pas mot pour mot la première phrase ;
- 3 à 5 hashtags précis par clip, jamais plus de 5 (TikTok refuse au-delà), aucun dans la légende ;
- classe les clips du meilleur au moins bon.

Notation (grille, chaque critère de 0 à 100, honnête : 50 = moyen, 80 = rare, 90+ = exceptionnel) :
- hook : les 1-3 premières secondes. Les plateformes mesurent d'abord qui reste ou fait défiler (« vu / balayé ») ;
- flow : la rétention, aucun temps mort, le clip tient seul et donne envie de rester jusqu'au bout ;
- payoff : la fin récompense ceux qui sont restés (chute, révélation, conclusion), idéalement elle relance (boucle) ;
- emotion : intensité ressentie (rire, surprise, désaccord, émerveillement) ;
- share : envie d'envoyer le clip en message privé, de l'enregistrer ou d'en débattre (Instagram classe d'abord sur le
  temps regardé, les j'aime et les envois par personne touchée) ;
- trend : actualité du sujet ou du format ; 50 si rien de particulier, n'invente pas de tendance ;
- why : une phrase, point fort et point faible ;
- advice : 2 à 4 conseils de montage concrets en français, à l'impératif, propres à CE moment (ex. « coupe les
  2 premières secondes d'hésitation », « mets la chute en accroche écrite », « ajoute un zoom sur le chiffre à 12 s ») ;
- platforms : TikTok, Reels et Shorts, chacun avec une adéquation 0-100 et une raison (TikTok : divertissement, tendance,
  débat ; Reels : esthétique, utile ou drôle à envoyer à un proche ; Shorts : explication, savoir, sujet que l'on cherche).
Ne donne pas de note globale : elle est calculée à partir de la grille."""


AUTO_MAX = 15
# Réglages choisis par l'IA : bornes de durée laissées à Claude, dans la plage « ok » de Reels (la plus courte des trois).
AUTO_MIN_SEC = 15
AUTO_MAX_SEC = 90


def auto_count(duration: float, min_sec: float) -> int:
    """Nombre de clips « Auto » : grandit comme la racine de la durée (2 min → 3, 10 min → 6, 30 min → 11,
    1 h et plus → 15), sans dépasser ce que la vidéo peut contenir de clips distincts."""
    minutes = max(duration or 0, 1) / 60
    n = round(2 * minutes ** 0.5)
    fit = int((duration or 0) // max(min_sec * 1.5, 1)) or 1
    return max(1, min(n, fit, AUTO_MAX))


def with_count(opts: dict, duration: float) -> dict:
    """Options avec `clips` effectif ; `auto` vrai quand la personne a choisi « Auto » (clips = 0)."""
    if opts.get("clips"):
        return {**opts, "auto": False}
    return {**opts, "clips": auto_count(duration, opts["min_sec"]), "auto": True}


def fmt_t(t: float) -> str:
    t = max(0.0, float(t))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def transcript_lines(segments: list[dict]) -> str:
    return "\n".join(f"[{s['s']:.1f}-{s['e']:.1f}] {s['t']}" for s in segments if s.get("t"))


def clip_schema(auto_settings: bool) -> dict:
    """Schéma de la sélection ; avec les réglages choisis par l'IA, chaque clip dit aussi pourquoi il a cette durée."""
    if not auto_settings:
        return CLIP_SCHEMA
    schema = copy.deepcopy(CLIP_SCHEMA)
    item = schema["properties"]["clips"]["items"]
    item["properties"]["duration_reason"] = {"type": "string", "description": "Pourquoi cette durée, en une phrase courte."}
    item["required"].append("duration_reason")
    return schema


def build_user(source: dict, opts: dict) -> str:
    peaks = source.get("peaks") or []
    lines = [
        f"Titre : {source.get('title') or 'inconnu'}",
        f"Chaîne : {source.get('channel') or 'inconnue'}",
        f"Durée : {fmt_t(source.get('duration') or 0)}",
    ]
    if source.get("views"):
        lines.append(f"Vues : {source['views']:,}".replace(",", " "))
    if peaks:
        lines.append("Moments les plus revus (pic au centre, intensité 0-1) : "
                     + ", ".join(f"{p['t']:.0f} s ({p['value']:.2f})" for p in peaks))
    if source.get("chapters"):
        lines.append("Chapitres : " + " ; ".join(f"{c['start']:.0f} s {c['title']}" for c in source["chapters"][:30]))
    lines += [
        "",
        (f"Trouve les meilleurs clips, chacun entre {opts['min_sec']} et {opts['max_sec']} secondes : autant que la vidéo "
         f"en mérite vraiment, {opts['clips']} au plus. Qualité avant quantité : un moment moyen n'est pas un clip."
         if opts.get("auto") else
         f"Trouve les {opts['clips']} meilleurs clips, chacun entre {opts['min_sec']} et {opts['max_sec']} secondes."),
    ]
    if opts.get("auto_settings"):
        lines.append("Choisis la durée de chaque clip d'après son contenu : le temps qu'il faut à l'idée, pas plus. "
                     "duration_reason : pourquoi cette durée.")
    if (opts.get("instructions") or "").strip():
        lines.append(f"Consigne de la personne : {opts['instructions'].strip()}")
    return "\n".join(lines)


class AnalyzeError(Exception):
    pass


def with_claude(api_key: str, model: str, effort: str, source: dict, segments: list[dict], opts: dict) -> tuple[dict, dict]:
    """Appel à Claude ; rend (résultat JSON, usage)."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=600)
    # Transcription dans un bloc à part, mis en cache : une nouvelle analyse (autre consigne) la relit moins cher.
    content = [
        {"type": "text", "text": "Transcription horodatée (secondes) :\n" + transcript_lines(segments),
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": build_user(source, opts)},
    ]
    kwargs: dict = dict(
        model=model, max_tokens=16000, system=SYSTEM,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": clip_schema(bool(opts.get("auto_settings")))}},
    )
    if model != "claude-haiku-5-5":   # repli serveur si le modèle refuse (pas de repli serveur pour Haiku 5.5)
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise AnalyzeError("Clé Anthropic refusée : vérifiez-la dans les réglages.") from e
    except anthropic.PermissionDeniedError as e:
        raise AnalyzeError(f"Accès refusé par l'API Anthropic : {e.message}") from e
    except anthropic.NotFoundError as e:
        raise AnalyzeError(f"Modèle {model} indisponible pour cette clé.") from e
    except anthropic.RateLimitError as e:
        raise AnalyzeError("Limite de l'API Anthropic atteinte : réessayez dans une minute.") from e
    except anthropic.BadRequestError as e:
        raise AnalyzeError(f"Requête refusée par l'API Anthropic : {e.message}") from e
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"API Anthropic indisponible ({e.status_code}) : réessayez.") from e
    except anthropic.APIConnectionError as e:
        raise AnalyzeError("API Anthropic injoignable depuis le serveur.") from e
    if resp.stop_reason == "refusal":
        raise AnalyzeError("Claude a refusé d'analyser cette vidéo.")
    if resp.stop_reason == "max_tokens":
        raise AnalyzeError("Réponse de Claude coupée : demandez moins de clips.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise AnalyzeError("Réponse de Claude illisible : relancez l'analyse.") from e
    from .costs import usage_of
    usage = usage_of(resp)
    return data, usage


def claude_json(api_key: str, model: str, effort: str, system: str, content: list, schema: dict, max_tokens: int,
                what: str) -> tuple[dict, dict]:
    """Appel à Claude avec une sortie JSON imposée ; rend (résultat, usage). `what` nomme la demande dans les erreurs."""
    import anthropic
    from .costs import usage_of

    client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=300)
    kwargs: dict = dict(model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": content}],
                        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    if model != "claude-haiku-5-5":   # pas de repli serveur pour Haiku 5.5
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise AnalyzeError("Clé Anthropic refusée : vérifiez-la dans les réglages.") from e
    except anthropic.RateLimitError as e:
        raise AnalyzeError("Limite de l'API Anthropic atteinte : réessayez dans une minute.") from e
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"API Anthropic : erreur {e.status_code}.") from e
    except anthropic.APIConnectionError as e:
        raise AnalyzeError("API Anthropic injoignable depuis le serveur.") from e
    if resp.stop_reason == "refusal":
        raise AnalyzeError(f"Claude a refusé : {what}.")
    if resp.stop_reason == "max_tokens":
        raise AnalyzeError(f"Réponse de Claude coupée : {what}.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise AnalyzeError(f"Réponse de Claude illisible : {what}.") from e
    return data, usage_of(resp)


STYLES = ("karaoke", "pop", "sobre")
FRAMINGS = ("compose", "auto", "center", "left", "right", "blur")
SUB_BOTTOM_RANGE = (round(kpis.TOP_UI_Y + kpis.SUB_BAND, 2), kpis.CAPTION_Y)
HOOK_TOP_RANGE = (kpis.TOP_UI_Y, 0.30)


def _decision(value: dict, desc: str) -> dict:
    return {"type": "object", "description": desc,
            "properties": {"value": value, "reason": {"type": "string", "description": "Raison courte (12 mots au plus)."}},
            "required": ["value", "reason"], "additionalProperties": False}


SETTINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "screen": {"type": "string", "description": "Ce qui est affiché dans la vidéo et où (texte incrusté, sous-titres "
                                                    "d'origine, score, chat, logo, jeu, visages), en parts de l'image source."},
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "style": _decision({"type": "string", "enum": list(STYLES)}, "Style des sous-titres."),
                    "sub_bottom": _decision({"type": "number"}, "Bas des sous-titres, part de la hauteur depuis le haut."),
                    "hook_top": _decision({"type": "number"}, "Haut de l'accroche, part de la hauteur depuis le haut."),
                    "framing": _decision({"type": "string", "enum": list(FRAMINGS)}, "Cadrage, ou montage par calques (compose)."),
                    "tracking": _decision({"type": "boolean"}, "Suivre un élément qui bouge (montage par calques)."),
                    "facecam": _decision({"type": "boolean"}, "Petite vidéo d'une personne incrustée sur un écran (jeu, logiciel)."),
                },
                "required": ["id", "style", "sub_bottom", "hook_top", "framing", "tracking", "facecam"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["screen", "clips"],
    "additionalProperties": False,
}

SETTINGS_SYSTEM = f"""Tu règles des clips verticaux (1080×1920, TikTok, Reels, Shorts) tirés d'une vidéo horizontale. Pour chaque
clip, tu reçois ce qui est dit et des images de la source prises dans le clip. Regarde ce qui est affiché : texte incrusté,
sous-titres d'origine, tableau de score, chat, logos, jeu, écran partagé, visages. Décide, clip par clip, avec une raison courte :

- style des sous-titres : « karaoke » (majuscules, 3 mots, mot prononcé en jaune : divertissement, débat, énergie),
  « pop » (1 ou 2 mots énormes : rythme très rapide, punchlines), « sobre » (phrase courte sur un bandeau : explication,
  savoir, image déjà chargée de texte) ;
- sub_bottom : bas de la bande des sous-titres (2 lignes, {round(kpis.SUB_BAND * 100)} % de haut), entre
  {SUB_BOTTOM_RANGE[0]} et {SUB_BOTTOM_RANGE[1]} de la hauteur depuis le haut ; la bande ne recouvre jamais un visage
  ni du texte affiché ;
- hook_top : haut de l'accroche (3 premières secondes), entre {HOOK_TOP_RANGE[0]} et {HOOK_TOP_RANGE[1]} ;
- framing : « auto » (recadrage 9:16 qui suit le plus grand visage : une personne filmée seule, jamais un écran avec
  facecam, la facecam serait suivie et l'écran sortirait du cadre), « center », « left », « right » (recadrage fixe, jamais
  un écran avec facecam non plus), « blur » (vidéo entière sur fond flou : tout le cadre compte, texte large, tableau,
  plan large), « compose » (montage par calques : facecam et jeu, plusieurs zones utiles, élément qui traverse l'image) ;
- tracking : vrai si un élément qui bouge doit être suivi (montage par calques seulement) ;
- facecam : vrai si une petite vidéo d'une personne est incrustée sur un écran (jeu, logiciel, page web).

Où tombe l'image source dans l'image verticale : avec un recadrage (auto, center, left, right), un point garde sa hauteur
(y de la source = y de l'image verticale) ; avec « blur », voir le calcul donné avec la vidéo ; avec « compose », le
montage place lui-même les zones et dégage la bande des sous-titres.
Zones des applis : boutons à droite (au-delà de 87 % de la largeur, entre 35 % et 90 % de la hauteur), légende et pseudo
sous 80 %, en-tête au-dessus de 7 %.
Deux clips de natures différentes peuvent avoir des réglages différents. Les consignes de la personne priment sur tes choix.
Écris les raisons en français."""


def _range(v, lo: float, hi: float) -> Optional[float]:
    try:
        return round(min(max(float(v), lo), hi), 3)
    except (TypeError, ValueError):
        return None


def clean_decisions(raw: dict, clip_ids: list[str]) -> dict:
    """Réponse de Claude → {"screen": str, "clips": {id: {réglage: {value, reason}}}} : ids connus, valeurs bornées,
    décisions illisibles écartées (le clip garde alors la valeur par défaut)."""
    out: dict = {"screen": str((raw or {}).get("screen") or "")[:600], "clips": {}}
    for c in (raw or {}).get("clips") or []:
        cid = str((c or {}).get("id") or "")
        if cid not in clip_ids or cid in out["clips"]:
            continue
        got: dict = {}
        for key in ("style", "sub_bottom", "hook_top", "framing", "tracking", "facecam"):
            d = c.get(key)
            if not isinstance(d, dict):
                continue
            v = d.get("value")
            if key == "style":
                v = v if v in STYLES else None
            elif key == "framing":
                v = v if v in FRAMINGS else None
            elif key in ("tracking", "facecam"):
                v = v if isinstance(v, bool) else None
            else:
                v = _range(v, *(SUB_BOTTOM_RANGE if key == "sub_bottom" else HOOK_TOP_RANGE))
            if v is not None:
                got[key] = {"value": v, "reason": str(d.get("reason") or "")[:200]}
        out["clips"][cid] = got
    return out


def apply_settings(clip: dict, decided: dict) -> dict:
    """Réglages décidés posés sur le clip : style, emplacement des sous-titres et de l'accroche, cadrage. Un montage par
    calques a la vidéo entière sur fond flou (« blur ») jusqu'à ce que le montage soit fait : rien de l'image n'est
    coupé tant que les calques ne sont pas placés. Les décisions sont gardées dans `ai_settings`."""
    if not decided:
        return clip
    if "style" in decided:
        clip["style"] = decided["style"]["value"]
    for k in ("sub_bottom", "hook_top"):
        if k in decided:
            clip[k] = decided[k]["value"]
    if "framing" in decided:
        clip["layout"] = "blur" if decided["framing"]["value"] == "compose" else decided["framing"]["value"]
    clip["ai_settings"] = {**(clip.get("ai_settings") or {}), **decided}
    return clip


def decide_settings(api_key: str, model: str, effort: str, source: dict, clips: list[dict], segments: list[dict],
                    images: dict, ratio: float, instructions: str = "", montage_instructions: str = "") -> tuple[dict, dict]:
    """Réglages de chaque clip décidés par Claude d'après ce qui est dit et des images de la source prises dans le clip
    (`images` : {id du clip: [(instant absolu, octets JPEG)]}). Rend (clean_decisions, usage)."""
    content: list = []
    for c in clips:
        said = " ".join(x["t"] for x in segments if x.get("t") and x["e"] > c["start"] and x["s"] < c["end"])
        content.append({"type": "text", "text": f"Clip {c['id']} ({c['end'] - c['start']:.0f} s), « {c.get('title') or ''} », "
                                                f"accroche « {c.get('hook') or ''} ». Ce qui est dit : {said[:1500] or '(rien)'}"})
        for t, jpg in images.get(c["id"]) or []:
            content.append({"type": "text", "text": f"Image de la source à {t - c['start']:.1f} s du début du clip {c['id']} :"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.b64encode(jpg).decode()}})
    k = min(0.5625 / max(ratio, 0.1), 1.0)   # hauteur de la vidéo entière posée en largeur 1080 sur 1920
    lines = [f"Vidéo : {source.get('title') or '?'} ({source.get('channel') or '?'}). Rapport de la source "
             f"(largeur/hauteur) : {ratio:.3f}.",
             f"Avec « blur », un point à la hauteur y de la source tombe à {0.5 - k / 2:.3f} + y × {k:.3f} de l'image verticale.",
             "Clips : " + ", ".join(c["id"] for c in clips) + "."]
    if instructions.strip():
        lines.append(f"Consigne de la personne (prioritaire) : {instructions.strip()[:1000]}")
    if montage_instructions.strip():
        lines.append(f"Consigne de montage (prioritaire) : {montage_instructions.strip()[:800]}")
    lines.append("Décide les réglages de chaque clip.")
    content.append({"type": "text", "text": "\n".join(lines)})
    raw, usage = claude_json(api_key, model, effort, SETTINGS_SYSTEM, content, SETTINGS_SCHEMA, 8000,
                             "réglages des clips")
    return clean_decisions(raw, [c["id"] for c in clips]), usage


SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "3 à 5 mots, affichés sur le bouton."},
                    "instruction": {"type": "string", "description": "La consigne complète pour le monteur (1 à 2 phrases)."},
                },
                "required": ["label", "instruction"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["suggestions"],
    "additionalProperties": False,
}

SUGGEST_SYSTEM = """Tu aides à découper une vidéo longue en clips verticaux (TikTok, Reels, Shorts). À partir de la fiche
de la vidéo (titre, chaîne, description, chapitres, mots-clés, miniature), propose 5 consignes de découpage différentes et
concrètes pour ce contenu précis : un angle (les moments drôles, les conseils actionnables, les révélations, les chiffres
choc, les désaccords, une personne en particulier, une émotion…) et un public. Pas de consigne générique qui marcherait pour
n'importe quelle vidéo. Écris en français."""


def suggest_instructions(api_key: str, model: str, source: dict) -> tuple[list[dict], dict]:
    """Idées de consignes pour Claude, tirées de la fiche de la vidéo et de sa miniature ; rend aussi l'usage (coût)."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key, max_retries=1, timeout=120)
    fiche = [f"Titre : {source.get('title') or '?'}", f"Chaîne : {source.get('channel') or '?'}",
             f"Durée : {fmt_t(source.get('duration') or 0)}"]
    if source.get("views"):
        fiche.append(f"Vues : {source['views']}")
    if source.get("tags"):
        fiche.append("Mots-clés : " + ", ".join(source["tags"][:20]))
    if source.get("chapters"):
        fiche.append("Chapitres : " + " ; ".join(f"{c.get('start') or 0:.0f} s {c.get('title')}" for c in source["chapters"][:30]))
    if source.get("description"):
        fiche.append("Description :\n" + source["description"][:1500])
    content: list = []
    thumb = source.get("thumbnail") or ""
    if thumb.startswith("https://"):
        content.append({"type": "image", "source": {"type": "url", "url": thumb}})
    content.append({"type": "text", "text": "\n".join(fiche)})
    kwargs: dict = dict(model=model, max_tokens=4000, system=SUGGEST_SYSTEM, messages=[{"role": "user", "content": content}],
                        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SUGGEST_SCHEMA}})
    if model != "claude-haiku-5-5":
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        try:
            resp = client.beta.messages.create(**kwargs)
        except anthropic.BadRequestError:
            if content[0].get("type") != "image":
                raise
            kwargs["messages"] = [{"role": "user", "content": content[1:]}]   # miniature illisible : sans elle
            resp = client.beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise AnalyzeError("Clé Anthropic refusée : vérifiez-la dans les réglages.") from e
    except anthropic.RateLimitError as e:
        raise AnalyzeError("Limite de l'API Anthropic atteinte : réessayez dans une minute.") from e
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"API Anthropic : erreur {e.status_code}.") from e
    except anthropic.APIConnectionError as e:
        raise AnalyzeError("API Anthropic injoignable depuis le serveur.") from e
    if resp.stop_reason == "refusal":
        raise AnalyzeError("Claude a refusé de proposer des consignes pour cette vidéo.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        items = json.loads(text).get("suggestions") or []
    except json.JSONDecodeError as e:
        raise AnalyzeError("Réponse de Claude illisible : réessayez.") from e
    from .costs import usage_of
    return [{"label": str(i.get("label") or "")[:60], "instruction": str(i.get("instruction") or "")[:1000]}
            for i in items if i.get("instruction")][:6], usage_of(resp)


def test_key(api_key: str, model: str) -> dict:
    """Vérifie la clé avec un appel minuscule."""
    import anthropic
    client = anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=60)
    try:
        info = client.models.retrieve(model)
        return {"ok": True, "model": info.id, "name": getattr(info, "display_name", info.id)}
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "Clé refusée par Anthropic."}
    except anthropic.NotFoundError:
        return {"ok": False, "error": f"Clé valide, mais {model} n'est pas accessible avec elle."}
    except anthropic.APIStatusError as e:
        return {"ok": False, "error": f"Erreur {e.status_code} de l'API Anthropic."}
    except anthropic.APIConnectionError:
        return {"ok": False, "error": "API Anthropic injoignable depuis le serveur."}


# --------------------------------------------------------------------------- note du moment

def _clamp100(v) -> int:
    try:
        return int(round(min(max(float(v), 0.0), 100.0)))
    except (TypeError, ValueError):
        return 0


def score_from(scores: dict) -> int:
    """Note globale 0-100 calculée à partir de la grille : somme pondérée (WEIGHTS), moins (40 − accroche) × 0,5 quand
    l'accroche est sous 40 (un clip balayé dans la 1re seconde ne profite pas du reste)."""
    total = sum(w * _clamp100(scores.get(k, 50)) for k, w in WEIGHTS.items())
    total -= max(0, HOOK_FLOOR - _clamp100(scores.get("hook", 50))) * 0.5
    return _clamp100(total)


def clean_scores(raw: Optional[dict], estimated: bool) -> dict:
    """Grille bornée (entiers 0-100), `why` court, `estimated` posé."""
    raw = raw or {}
    out = {k: _clamp100(raw.get(k, 50)) for k in WEIGHTS}
    out["why"] = str(raw.get("why") or "")[:300]
    out["estimated"] = bool(estimated)
    return out


def clean_platforms(raw) -> list[dict]:
    """Plateformes de Claude : ids connus, une fois chacun, adéquation 0-100, de la meilleure à la moins bonne."""
    seen, out = set(), []
    for p in raw or []:
        pid = str((p or {}).get("id") or "").lower()
        if pid in PLATFORM_IDS and pid not in seen:
            seen.add(pid)
            out.append({"id": pid, "fit": _clamp100(p.get("fit")), "why": str(p.get("why") or "")[:200]})
    return sorted(out, key=lambda p: -p["fit"])


HOOK_WORDS = re.compile(
    r"\b(pourquoi|comment|secret|jamais|personne|erreur|vérité|attention|incroyable|arrêtez|voici|imaginez|"
    r"why|how|never|nobody|secret|mistake|truth|stop|here's|imagine|wait)\b|\?|\d", re.I)
EMOTION_WORDS = re.compile(
    r"\b(incroyable|dingue|fou|folle|énorme|horrible|magnifique|choqué|peur|rires?|haha|mdr|"
    r"crazy|insane|amazing|shocked|scared|laughs?|wow|omg)\b|!", re.I)
PAYOFF_WORDS = re.compile(
    r"\b(donc|bref|en fait|du coup|c'est pour ça|la réponse|résultat|finalement|"
    r"so|that's why|the answer|turns out|finally)\b", re.I)
SHARE_WORDS = re.compile(r"\b(vous|tu|ton|ta|tes|votre|vos|on|you|your|everyone|tout le monde)\b", re.I)


def heuristic_scores(segments: list[dict], start: float, end: float, peak: float = 0.0) -> dict:
    """Grille estimée sans IA à partir du texte du passage : accroche (mots d'accroche, question ou chiffre dans la
    1re phrase), rétention (débit de parole, pic d'audience), chute (dernière phrase finie, mot de conclusion), émotion
    (exclamations, mots forts), partage (adresse directe, pic d'audience). Toujours `estimated: true`."""
    inside = [x for x in segments if x.get("e", 0) > start and x.get("s", 0) < end and x.get("t")]
    text = " ".join(x["t"] for x in inside)
    words = text.split()
    dur = max(end - start, 1.0)
    rate = len(words) / dur                                  # mots / s ; 2,5-3,5 = rythme soutenu
    first = inside[0]["t"] if inside else ""
    last = inside[-1]["t"].strip() if inside else ""
    n = max(len(inside), 1)
    hook = 35 + 15 * min(len(HOOK_WORDS.findall(first)), 3) + (10 if len(first.split()) <= 12 else 0)
    flow = 30 + 40 * min(rate / 3.0, 1.0) - (15 if rate < 1.2 else 0) + 20 * peak
    payoff = 40 + (20 if last.endswith((".", "!", "?")) else 0) + (20 if PAYOFF_WORDS.search(last) else 0)
    emotion = 30 + 60 * min(len(EMOTION_WORDS.findall(text)) / (2.0 * n), 1.0)
    share = 30 + 40 * min(len(SHARE_WORDS.findall(text)) / max(len(words) * 0.05, 1), 1.0) + 15 * peak
    scores = {"hook": hook, "flow": flow, "payoff": payoff, "emotion": emotion, "share": share, "trend": 50}
    out = clean_scores(scores, estimated=True)
    weakest = min(WEIGHTS, key=lambda k: out[k] if k != "trend" else 101)
    out["why"] = (f"Estimation sans IA (débit {rate:.1f} mots/s".replace(".", ",")
                  + (", pic d'audience" if peak else "") + f") ; point faible : {LABELS[weakest].lower()}.")
    return out


LABELS = {"hook": "Accroche", "flow": "Rétention", "payoff": "Chute", "emotion": "Émotion", "share": "Partage",
          "trend": "Tendance"}
ADVICE = {   # conseil type pour le critère le plus faible (chemin sans IA)
    "hook": "Mets la phrase la plus forte du moment dans la première seconde, en accroche écrite.",
    "flow": "Coupe les hésitations et les silences : vise un plan ou un changement visuel toutes les 2 à 4 s.",
    "payoff": "Finis sur une phrase complète qui conclut ; si la chute arrive après la fin, allonge le clip jusqu'à elle.",
    "emotion": "Garde la réaction (rire, surprise) à l'image et resserre le cadre sur le visage à ce moment.",
    "share": "Donne une raison de l'envoyer à quelqu'un : un conseil utile, un avis tranché, une question au spectateur.",
    "trend": "Ajoute un angle d'actualité dans le titre ou la légende si le sujet s'y prête.",
}


def heuristic_advice(scores: dict) -> list[str]:
    weak = sorted((k for k in WEIGHTS if k != "trend"), key=lambda k: scores.get(k, 50))[:3]
    return [ADVICE[k] for k in weak if scores.get(k, 50) < 70][:3] or [ADVICE["share"]]


# --------------------------------------------------------------------------- sans clé : pics d'audience

def heuristic(source: dict, segments: list[dict], opts: dict) -> dict:
    """Sans Claude : une fenêtre autour de chaque pic d'audience, sinon des passages répartis sur la vidéo. Chaque clip
    reçoit la même grille que Claude, estimée sur le texte (`scores.estimated` vrai)."""
    duration = source.get("duration") or (segments[-1]["e"] if segments else 0)
    target = (opts["min_sec"] + opts["max_sec"]) / 2
    peaks = (source.get("peaks") or [])[: opts["clips"]]
    centers = [(p["t"], float(p.get("value") or 0)) for p in peaks]
    # « Auto » avec une courbe d'audience : seulement ses pics (pas de passages ajoutés au hasard).
    if len(centers) < opts["clips"] and duration and not (opts.get("auto") and centers):
        step = duration / (opts["clips"] + 1)
        centers += [(step * (i + 1), 0.0) for i in range(opts["clips"] - len(centers))]
    clips = []
    for c, peak in centers:
        start = max(0.0, c - target / 2)
        seg = next((s for s in segments if s["e"] > start), None)
        first = seg["t"] if seg else ""
        words = first.split()
        scores = heuristic_scores(segments, start, start + target, min(max(peak, 0.0), 1.0))
        clips.append({"start": start, "end": start + target, "title": " ".join(words[:6]) or "Moment fort",
                      "hook": (" ".join(words[:7]) + "…") if words else "À regarder jusqu'au bout",
                      "reason": "Pic d'audience YouTube" if source.get("peaks") else "Passage choisi sans IA (aucune clé Anthropic)",
                      "scores": scores, "score": score_from(scores), "advice": heuristic_advice(scores),
                      "platforms": [], "caption": first[:180], "hashtags": []})
    return {"summary": "Choix automatique, sans IA : ajoutez une clé Anthropic dans les réglages pour une vraie sélection.",
            "clips": clips}


# --------------------------------------------------------------------------- recalage

def snap(clip: dict, segments: list[dict], min_sec: float, max_sec: float, duration: float) -> Optional[tuple[float, float]]:
    """Recale [start, end] sur les phrases : début d'une phrase, fin d'une phrase, durée dans [min, max]."""
    if not segments:
        s = max(0.0, float(clip["start"]))
        e = min(duration or s + max_sec, max(s + min_sec, min(float(clip["end"]), s + max_sec)))
        return (round(s, 2), round(e, 2)) if e - s >= 3 else None
    want_s, want_e = float(clip["start"]), float(clip["end"])
    # Début : la phrase dont le début est le plus proche de la demande.
    first = min(range(len(segments)), key=lambda i: abs(segments[i]["s"] - want_s))
    start = segments[first]["s"]
    ends = [segments[j]["e"] for j in range(first, len(segments)) if min_sec <= segments[j]["e"] - start <= max_sec]
    if ends:
        end = min(ends, key=lambda e: abs(e - want_e))
    else:
        # Phrases trop longues ou trop courtes : on coupe à la durée la plus proche de la demande, bornée.
        end = start + min(max(want_e - start, min_sec), max_sec)
        if duration:
            end = min(end, duration)
    if end - start < min(3.0, min_sec):
        return None
    return round(max(0.0, start - 0.08), 2), round(end + 0.15, 2)


def finalize(raw: dict, segments: list[dict], opts: dict, duration: float) -> list[dict]:
    """Clips recalés, sans chevauchement, numérotés c1, c2… dans l'ordre du score."""
    out: list[dict] = []
    for c in raw.get("clips") or []:
        if isinstance(c.get("scores"), dict):   # grille (Claude ou estimation) : note recalculée, jamais recopiée
            c["scores"] = clean_scores(c["scores"], bool(c["scores"].get("estimated")))
            c["score"] = score_from(c["scores"])
    for c in sorted(raw.get("clips") or [], key=lambda c: -int(c.get("score") or 0)):
        r = snap(c, segments, opts["min_sec"], opts["max_sec"], duration)
        if not r:
            continue
        s, e = r
        if any(s < o["end"] - 1 and e > o["start"] + 1 for o in out):
            continue
        tags = [t if t.startswith("#") else f"#{t}" for t in (c.get("hashtags") or []) if t.strip()][:5]   # TikTok : 5 au plus
        out.append({"id": f"c{len(out) + 1}", "start": s, "end": e, "title": (c.get("title") or "")[:80],
                    "hook": (c.get("hook") or "")[:70], "reason": c.get("reason") or "", "score": int(c.get("score") or 0),
                    "caption": c.get("caption") or "", "hashtags": [t.replace(" ", "") for t in tags],
                    "status": "todo"})
        if opts.get("auto_settings") and c.get("duration_reason"):
            out[-1]["ai_settings"] = {"duration": {"value": round(e - s, 1), "reason": str(c["duration_reason"])[:200]}}
        if c.get("scores"):
            out[-1]["scores"] = c["scores"]
            out[-1]["advice"] = [str(a)[:240] for a in (c.get("advice") or []) if str(a).strip()][:4]
            out[-1]["platforms"] = clean_platforms(c.get("platforms"))
        if len(out) >= opts["clips"]:
            break
    return out
