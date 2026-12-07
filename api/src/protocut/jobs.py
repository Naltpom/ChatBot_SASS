"""Démarrage d'un projet de Proto Cut, commun à POST /jobs et aux automatisations (Chain Maker).

Un projet lancé par une automatisation porte `chain = {rule_id, run_id, org_id, ref}` : `ref` désigne l'étape qui l'a
créé, et la même étape rejouée retrouve son projet au lieu d'en créer un second. Ces projets sont élagués à part
(`config.KEEP_CHAIN_JOBS`, store.py) et n'évincent jamais un projet fait à la main.

Ce module n'importe pas router.py : celui-ci démarre le fil de reprise à son chargement.
"""
from __future__ import annotations

import hashlib
from typing import Any, Optional

from . import config, costs, kpis, notify, pipeline, store

CHAIN_KEYS = ("rule_id", "run_id", "org_id", "ref")
SETTING_KEYS = ("clips", "min_sec", "max_sec", "style", "layout", "language", "whisper_model", "instructions", "review",
                "derush", "model")


def defaults() -> dict:
    """Options d'un nouveau projet tirées des réglages, sans aucun choix de la fiche de lancement."""
    s = store.raw_settings()
    out = {k: s.get(k) for k in SETTING_KEYS}
    out["montage"] = "ai" if s.get("montage_auto") else "simple"
    return normalized(out)


def normalized(opts: dict) -> dict:
    if opts.get("whisper_model") not in config.MODELS_WHISPER:
        opts["whisper_model"] = "base"
    if opts.get("model") not in config.MODELS_CLAUDE:
        opts["model"] = "claude-opus-5-5"
    return opts


def subject_id(job_id: str) -> int:
    """Entier stable et positif tiré de l'id texte du projet : les sujets d'événements et les objets produits de
    Chain Maker sont des entiers (63 bits pour tenir dans un BIGINT signé)."""
    return int.from_bytes(hashlib.blake2b(job_id.encode(), digest_size=8).digest(), "big") >> 1


def org_id(job: dict) -> Optional[int]:
    """Tiroir du projet : celui de l'automatisation qui l'a lancé, sinon celui de sa programmation automatique,
    sinon aucun (la personne seule)."""
    chain = job.get("chain") or {}
    if chain.get("org_id") is not None:
        return chain["org_id"]
    return ((job.get("options") or {}).get("auto_schedule") or {}).get("org_id")


def find_by_ref(owner_user_id: int, ref: str) -> Optional[dict]:
    """Projet de cette personne créé par l'étape `ref`, le plus récent s'il y en a plusieurs."""
    for job in store.list_jobs(owner_user_id):
        if (job.get("chain") or {}).get("ref") == ref:
            return job
    return None


async def start(db: Any, source: dict, options: dict, owner_user_id: Optional[int], limits: Optional[dict] = None,
                duration: Optional[float] = None, cost_ids: Optional[list[str]] = None,
                chain: Optional[dict] = None) -> dict:
    """Crée le projet puis le lance (processus de travail, avis « lancé »). Avec `chain`, un projet de la même
    personne déjà créé par la même étape est rendu tel quel, sans rien relancer. store.QuotaError (limites d'une
    personne qui n'est pas admin de CM) remonte sans rien créer ; ValueError si `chain` n'a pas de `ref`."""
    if chain is not None:
        if not chain.get("ref"):
            raise ValueError("chain.ref manquant")
        chain = {k: chain.get(k) for k in CHAIN_KEYS}
        config.ensure_dirs()
        # Recherche et création sous un même verrou : deux passages simultanés de la même étape ne créent qu'un projet.
        with store.locked(config.JOBS / ".chain"):
            found = find_by_ref(owner_user_id, chain["ref"])
            if found:
                return found
            job = store.new_job(source, options, owner_user_id=owner_user_id, limits=limits, duration=duration,
                                chain=chain)
    else:
        job = store.new_job(source, options, owner_user_id=owner_user_id, limits=limits, duration=duration)
    # Repères de vues (médianes des comptes connectés à cm) : pour les vues estimées de chaque clip (kpis.py).
    store.patch_job(job["id"], baselines=await kpis.baselines(db, user_id=owner_user_id))
    if cost_ids:
        costs.attach(cost_ids, job["id"], owner_user_id)
    pipeline.launch(job["id"])
    notify.send(store.raw_job(job["id"]) or {}, "started")
    return store.read_job(job["id"])
