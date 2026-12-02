"""Choix des meilleurs moments : Claude (clé Anthropic des réglages) ou, sans clé, les pics d'audience.

Claude reçoit la transcription horodatée (une ligne par phrase de Whisper), la fiche de la vidéo et les pics de la
courbe « moments les plus revus » ; il rend une liste de clips au format JSON imposé (sorties structurées). Chaque
clip est ensuite recalé sur les mots (`snap`) : il commence au début d'une phrase et finit à la fin d'une phrase,
entre la durée minimale et la durée maximale demandées.
"""
from __future__ import annotations

import json
from typing import Optional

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
                    "score": {"type": "integer", "description": "Potentiel viral de 0 à 100, honnête."},
                    "caption": {"type": "string", "description": "Légende de publication (2 phrases max, sans hashtag)."},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["start", "end", "title", "hook", "reason", "score", "caption", "hashtags"],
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
- note honnêtement : un moment moyen a un score moyen. Classe les clips du meilleur au moins bon."""


AUTO_MAX = 15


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
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": CLIP_SCHEMA}},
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
    u = resp.usage
    usage = {"model": resp.model, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
             "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
             "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
    return data, usage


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


def suggest_instructions(api_key: str, model: str, source: dict) -> list[dict]:
    """Idées de consignes pour Claude, tirées de la fiche de la vidéo et de sa miniature."""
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
    return [{"label": str(i.get("label") or "")[:60], "instruction": str(i.get("instruction") or "")[:1000]}
            for i in items if i.get("instruction")][:6]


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


# --------------------------------------------------------------------------- sans clé : pics d'audience

def heuristic(source: dict, segments: list[dict], opts: dict) -> dict:
    """Sans Claude : une fenêtre autour de chaque pic d'audience, sinon des passages répartis sur la vidéo."""
    duration = source.get("duration") or (segments[-1]["e"] if segments else 0)
    target = (opts["min_sec"] + opts["max_sec"]) / 2
    centers = [p["t"] for p in source.get("peaks") or []][: opts["clips"]]
    # « Auto » avec une courbe d'audience : seulement ses pics (pas de passages ajoutés au hasard).
    if len(centers) < opts["clips"] and duration and not (opts.get("auto") and centers):
        step = duration / (opts["clips"] + 1)
        centers += [step * (i + 1) for i in range(opts["clips"] - len(centers))]
    clips = []
    for c in centers:
        start = max(0.0, c - target / 2)
        seg = next((s for s in segments if s["e"] > start), None)
        first = seg["t"] if seg else ""
        words = first.split()
        clips.append({"start": start, "end": start + target, "title": " ".join(words[:6]) or "Moment fort",
                      "hook": (" ".join(words[:7]) + "…") if words else "À regarder jusqu'au bout",
                      "reason": "Pic d'audience YouTube" if source.get("peaks") else "Passage choisi sans IA (aucune clé Anthropic)",
                      "score": 50, "caption": first[:180], "hashtags": []})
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
    for c in sorted(raw.get("clips") or [], key=lambda c: -int(c.get("score") or 0)):
        r = snap(c, segments, opts["min_sec"], opts["max_sec"], duration)
        if not r:
            continue
        s, e = r
        if any(s < o["end"] - 1 and e > o["start"] + 1 for o in out):
            continue
        tags = [t if t.startswith("#") else f"#{t}" for t in (c.get("hashtags") or []) if t.strip()][:8]
        out.append({"id": f"c{len(out) + 1}", "start": s, "end": e, "title": (c.get("title") or "")[:80],
                    "hook": (c.get("hook") or "")[:70], "reason": c.get("reason") or "", "score": int(c.get("score") or 0),
                    "caption": c.get("caption") or "", "hashtags": [t.replace(" ", "") for t in tags],
                    "status": "todo"})
        if len(out) >= opts["clips"]:
            break
    return out
