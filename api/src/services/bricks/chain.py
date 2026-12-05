"""Briques de Chain Maker : horloge, webhook reçu, conditions générales, blocs de contrôle et notifications.

Heures et jours lus à l'heure de Paris. Les blocs `chain.flow.*` rendent leur résultat (`result`, `items`, `until`) ;
cm_chain_runner en tire la suite : branche, boucle, attente ou arrêt. Contrat : docs/CM_CHAIN.md, « Moteur »."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.core.time import utcnow
from src.i18n import LANG, trf
from src.models.cm import CmGroup, CmGroupShare
from src.models.cm_chain import CmChainRule, CmChainRun
from src.models.user import Membership, User
from src.services import cm_bricks as b
from src.services import cm_features, cm_push
from src.services.cm_chain_vars import VAR_RE, iso

PARIS = ZoneInfo("Europe/Paris")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
OPS = ["=", "!=", ">", ">=", "<", "<="]
WAIT_MAX_MIN = 30 * 24 * 60
LOOP_MAX = 50
COUNTED = ("running", "waiting", "succeeded", "failed")
NOTIFY_TITLE = "Automatisation « {} »"
HOOK_RECEIVED = "chain.hook.received"
HOOK_VARS = {"text_vars": "text", "number_vars": "number", "url_vars": "url"}
HOOK_VAR_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
HOOK_VARS_MAX = 20
URL_CALL = "webhook.url.call"
_ORIGIN_RE = re.compile(r"https://([^/?#]*)", re.IGNORECASE)


def local(at: datetime) -> datetime:
    return at.replace(tzinfo=ZoneInfo("UTC")).astimezone(PARIS)


def utc(at: datetime) -> datetime:
    return at.replace(tzinfo=PARIS).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def _hm(text: Any) -> Optional[time]:
    try:
        hours, minutes = str(text).split(":")
        return time(int(hours), int(minutes))
    except (TypeError, ValueError):
        return None


def _date(text: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(text)).replace(tzinfo=None)
    except ValueError:
        return None


TIMES = {"chain.clock.daily": ("time",), "chain.clock.weekly": ("time",), "chain.time.window": ("start", "end")}


def hook_vars(params: dict) -> dict[str, str]:
    """Variables `hook.<nom>` déclarées par les paramètres de `chain.hook.received`, avec leur type."""
    out: dict[str, str] = {}
    for name, vtype in HOOK_VARS.items():
        names = params.get(name)
        for var in names if isinstance(names, list) else []:
            if isinstance(var, str):
                out.setdefault(var, vtype)
    return out


def hook_values(key: str, params: dict, event: b.Emitted) -> dict:
    """Valeurs reçues par le webhook (`data.vars` de l'événement) des seules variables déclarées."""
    received = event.data.get("vars") if key == HOOK_RECEIVED else None
    if not isinstance(received, dict):
        return {}
    return {name: received[name] for name in hook_vars(params) if name in received}


def _bad_hook_param(params: dict) -> Optional[str]:
    seen: set[str] = set()
    for name in HOOK_VARS:
        names = params.get(name)
        if not isinstance(names, list):
            continue
        if len(seen) + len(names) > HOOK_VARS_MAX:
            return name
        for var in names:
            if not isinstance(var, str) or not HOOK_VAR_RE.match(var) or var in seen:
                return name
            seen.add(var)
    return None


def _templated_origin(url: Any) -> bool:
    """Adresse dont le schéma, l'hôte ou le port viendrait d'une variable : seuls chemin et requête en acceptent."""
    if not isinstance(url, str) or not VAR_RE.search(url):
        return False
    origin = _ORIGIN_RE.match(url.strip())
    return origin is None or VAR_RE.search(origin.group(1)) is not None


def bad_param(key: str, params: dict) -> Optional[str]:
    """Nom du premier paramètre mal formé : heure (`HH:MM`) ou date d'une brique d'horloge ou de plage horaire,
    variables de `chain.hook.received` (nom hors HOOK_VAR_RE, déclaré deux fois, plus de HOOK_VARS_MAX en tout :
    la liste qui fait dépasser), adresse de `webhook.url.call` avec un `{{…}}` avant son chemin ; sinon None. Une
    heure ou une date en `{{…}}` ou à compléter n'est pas vérifiée ici."""
    if key == HOOK_RECEIVED:
        return _bad_hook_param(params)
    if key == URL_CALL:
        return "url" if _templated_origin(params.get("url")) else None
    checks = [(name, _hm) for name in TIMES.get(key, ())]
    if key == "chain.clock.at":
        checks.append(("at", _date))
    for name, parse in checks:
        value = params.get(name)
        if isinstance(value, str) and value and not VAR_RE.search(value) and parse(value) is None:
            return name
    return None


def occurrences(key: str, params: dict, since: datetime, until: datetime) -> list[datetime]:
    """Instants (UTC) d'un déclencheur d'horloge dans ]since, until]."""
    if key == "chain.clock.at":
        at = _date(params.get("at"))
        if at is None:
            return []
        at = utc(at)
        return [at] if since < at <= until else []
    at = _hm(params.get("time"))
    if at is None or key not in ("chain.clock.daily", "chain.clock.weekly"):
        return []
    days = set(params.get("days") or []) if key == "chain.clock.weekly" else set(DAYS)
    out = []
    day: date = local(since).date()
    while day <= local(until).date():
        moment = utc(datetime.combine(day, at))
        if DAYS[day.weekday()] in days and since < moment <= until:
            out.append(moment)
        day += timedelta(days=1)
    return out


async def _own_rule(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    return event.data.get("rule_id") == ctx.rule_id


async def _clock_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {"at": event.data.get("at")}


def clock_data(rule_id: int, at: datetime) -> dict:
    """`data` d'une occurrence d'horloge : la règle qui la prend et son instant."""
    return {"rule_id": rule_id, "at": iso(at)}


async def _hook_trigger_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {"hook.id": event.data.get("hook_id"), "received_at": event.data.get("at") or iso(utcnow())}


_TIME = {"type": "string", "maxLength": 5, "title": "Heure (HH:MM)", "title_en": "Time (HH:MM)"}
_WEEK = {"type": "array", "title": "Jours", "title_en": "Days", "items": {
    "type": "string", "enum": DAYS,
    "x-labels": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "x-labels_en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}}

b.trigger("chain.clock.at", version=1, provider="chain", label="À une date", label_en="On a date",
          summary="le {at}", summary_en="on {at}",
          params={"type": "object", "required": ["at"], "properties": {"at": {
              "type": "string", "maxLength": 16, "title": "Date et heure (AAAA-MM-JJTHH:MM)",
              "title_en": "Date and time (YYYY-MM-DDTHH:MM)"}}},
          outputs={"at": "datetime"}, source=b.Clock(), evaluate=_own_rule, run=_clock_vars)
b.trigger("chain.clock.daily", version=1, provider="chain", label="Chaque jour", label_en="Every day",
          summary="chaque jour à {time}", summary_en="every day at {time}",
          params={"type": "object", "required": ["time"], "properties": {"time": _TIME}},
          outputs={"at": "datetime"}, source=b.Clock(), evaluate=_own_rule, run=_clock_vars)
b.trigger("chain.clock.weekly", version=1, provider="chain", label="Jours choisis", label_en="Chosen days",
          summary="le {days} à {time}", summary_en="on {days} at {time}",
          params={"type": "object", "required": ["days", "time"], "properties": {"days": _WEEK, "time": _TIME}},
          outputs={"at": "datetime"}, source=b.Clock(), evaluate=_own_rule, run=_clock_vars)

_NAMES = {"type": "array", "items": {"type": "string", "maxLength": 40}}
b.trigger(HOOK_RECEIVED, version=1, provider="chain", label="Webhook reçu", label_en="Webhook received",
          summary="quand son webhook est appelé", summary_en="when its webhook is called",
          params={"type": "object", "properties": {
              "text_vars": {**_NAMES, "title": "Variables texte", "title_en": "Text variables"},
              "number_vars": {**_NAMES, "title": "Variables nombre", "title_en": "Number variables"},
              "url_vars": {**_NAMES, "title": "Variables lien (https)", "title_en": "Link variables (https)"}}},
          outputs={"hook.id": "integer", "received_at": "datetime"}, source=b.Hook(), evaluate=_own_rule,
          run=_hook_trigger_vars)


def in_window(params: dict, at: datetime) -> bool:
    """L'instant UTC `at` est dans la plage `chain.time.window` (heure de Paris ; elle peut passer minuit)."""
    now = local(at)
    start, end = _hm(params.get("start")), _hm(params.get("end"))
    if start is None or end is None:
        return False
    if params.get("days") and DAYS[now.weekday()] not in params["days"]:
        return False
    moment = now.time().replace(second=0, microsecond=0)
    return start <= moment < end if start <= end else moment >= start or moment < end


async def _in_window(ctx: b.RunContext, params: dict) -> bool:
    return in_window(params, utcnow())


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def compare(value: Any, op: str, than: Any) -> bool:
    """Nombres comparés comme nombres ; sinon textes, égalité seulement."""
    a, z = _number(value), _number(than)
    if a is not None and z is not None:
        return {"=": a == z, "!=": a != z, ">": a > z, ">=": a >= z, "<": a < z, "<=": a <= z}.get(op, False)
    left, right = "" if value is None else str(value), "" if than is None else str(than)
    return {"=": left == right, "!=": left != right}.get(op, False)


async def _compare(ctx: b.RunContext, params: dict) -> bool:
    return compare(params.get("value"), params.get("op", ">="), params.get("than"))


IN_KINDS = {"account": ("account", "accounts"), "group": ("group", "groups"), "platform": ("platform", "platforms")}


async def _one_of(ctx: b.RunContext, params: dict) -> bool:
    one, many = IN_KINDS.get(params.get("of"), (None, None))
    value = params.get(one) if one else None
    return value is not None and str(value) in {str(v) for v in params.get(many) or []}


def _day_start() -> datetime:
    return utc(datetime.combine(local(utcnow()).date(), time()))


async def _under_daily_max(ctx: b.RunContext, params: dict) -> bool:
    query = select(func.count()).select_from(CmChainRun).where(
        CmChainRun.rule_id == ctx.rule_id, CmChainRun.started_at >= _day_start(), CmChainRun.status.in_(COUNTED))
    if ctx.run_id is not None:
        query = query.where(CmChainRun.id != ctx.run_id)
    return (await ctx.db.execute(query)).scalar_one() < int(params.get("max") or 0)


_OP = {"type": "string", "enum": OPS, "default": ">=", "title": "Comparaison", "title_en": "Comparison",
       "x-labels": ["=", "≠", ">", "≥", "<", "≤"], "x-labels_en": ["=", "≠", ">", "≥", "<", "≤"]}


def _in_param(of: str, schema: dict, title: str, title_en: str) -> dict:
    return {**schema, "title": title, "title_en": title_en, "x-show-if": {"of": of}}


_IN_PARAMS = {
    "of": {"type": "string", "enum": list(IN_KINDS), "default": "account", "title": "Type de valeur",
           "title_en": "Value type", "x-labels": ["compte", "groupe", "plateforme"],
           "x-labels_en": ["account", "group", "platform"]},
    "account": _in_param("account", {"type": "string", "x-source": "accounts"}, "Compte testé", "Tested account"),
    "accounts": _in_param("account", {"type": "array", "items": {"type": "string"}, "x-source": "accounts"},
                          "Comptes retenus", "Accepted accounts"),
    "group": _in_param("group", {"type": "integer", "x-source": "groups"}, "Groupe testé", "Tested group"),
    "groups": _in_param("group", {"type": "array", "items": {"type": "integer"}, "x-source": "groups"},
                        "Groupes retenus", "Accepted groups"),
    "platform": _in_param("platform", {"type": "string", "x-source": "platforms"},
                          "Plateforme testée", "Tested platform"),
    "platforms": _in_param("platform", {"type": "array", "items": {"type": "string"}, "x-source": "platforms"},
                           "Plateformes retenues", "Accepted platforms"),
}

b.condition("chain.time.window", version=1, provider="chain", label="Plage horaire", label_en="Time window",
            summary="entre {start} et {end}", summary_en="between {start} and {end}",
            params={"type": "object", "required": ["start", "end"], "properties": {
                "start": {**_TIME, "title": "De (HH:MM)", "title_en": "From (HH:MM)"},
                "end": {**_TIME, "title": "À (HH:MM)", "title_en": "To (HH:MM)"}, "days": _WEEK}},
            outputs={}, evaluate=_in_window)
b.condition("chain.runs.daily_max", version=1, provider="chain", label="Au plus N fois par jour",
            label_en="At most N times a day", summary="au plus {max} par jour", summary_en="at most {max} a day",
            params={"type": "object", "required": ["max"],
                    "properties": {"max": {"type": "integer", "minimum": 1, "maximum": 1000,
                                           "title": "Nombre de fois", "title_en": "Number of times"}}},
            outputs={}, evaluate=_under_daily_max)
b.condition("chain.value.compare", version=1, provider="chain", label="Seuil d'un chiffre",
            label_en="Number threshold", summary="si {value} {op} {than}", summary_en="if {value} {op} {than}",
            params={"type": "object", "required": ["value", "op", "than"],
                    "properties": {"value": {"type": "number", "title": "Chiffre", "title_en": "Number"}, "op": _OP,
                                   "than": {"type": "number", "title": "Seuil", "title_en": "Threshold"}}},
            outputs={}, evaluate=_compare)
b.condition("chain.value.in", version=1, provider="chain", label="Valeur dans une liste",
            label_en="Value in a list", summary="si la valeur ({of}) est dans la liste",
            summary_en="if the value ({of}) is in the list",
            params={"type": "object", "required": list(_IN_PARAMS), "properties": _IN_PARAMS},
            outputs={}, evaluate=_one_of)


async def _wait(ctx: b.RunContext, params: dict) -> b.Outcome:
    until = utcnow() + timedelta(minutes=int(params["minutes"]))
    return b.Outcome("waiting", output={"until": iso(until)})


async def _wait_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    return b.Outcome("ok", output={"until": iso(utcnow() + timedelta(minutes=int(params["minutes"])))})


async def _if(ctx: b.RunContext, params: dict) -> b.Outcome:
    return b.Outcome("ok", output={"result": compare(params.get("value"), params.get("op", "="), params.get("than"))})


async def _stop(ctx: b.RunContext, params: dict) -> b.Outcome:
    return b.Outcome("ok")


async def _each(ctx: b.RunContext, params: dict) -> b.Outcome:
    items = params.get("items")
    items = [] if items is None else items if isinstance(items, list) else [items]
    return b.Outcome("ok", output={"count": len(items[:LOOP_MAX]), "items": items[:LOOP_MAX]})


async def _opened(db, user, brick: b.Brick, cache: dict) -> bool:
    keys = [f"{b.FEATURE_PREFIX}{brick.key}", *([brick.feature] if brick.feature else [])]
    try:
        return all([await cm_features.has(db, user, key, cache) for key in keys])
    except cm_features.UnknownFeature:
        return False


async def _events(db, tenant) -> list[dict]:
    """Événements que la personne du tiroir peut attendre : déclencheurs `Outbox` ou `Poll` ouverts pour elle."""
    user = await db.get(User, tenant.user_id) if tenant.user_id else None
    en, cache = LANG.get() == "en", {}
    return [{"value": x.key, "label": x.label_en if en else x.label} for x in b.catalog()
            if x.kind == "trigger" and isinstance(x.source, (b.Outbox, b.Poll)) and b.usable(x)
            and await _opened(db, user, x, cache)]


b.source("chain.events", _events)
_MINUTES = {"type": "integer", "minimum": 1, "maximum": WAIT_MAX_MIN, "title": "Durée en minutes",
            "title_en": "Duration in minutes"}

b.action("chain.flow.wait", version=1, provider="chain", label="Attendre", label_en="Wait",
         summary="attendre {minutes} min", summary_en="wait {minutes} min",
         params={"type": "object", "required": ["minutes"], "properties": {"minutes": _MINUTES}},
         outputs={"until": "datetime"}, run=_wait, dry_run=_wait_dry)
b.action("chain.flow.wait_event", version=1, provider="chain", label="Attendre un événement",
         label_en="Wait for an event", summary="attendre {event} ({minutes} min au plus)",
         summary_en="wait for {event} (at most {minutes} min)",
         params={"type": "object", "required": ["event", "minutes"], "properties": {
             "event": {"type": "string", "x-source": "chain.events", "title": "Événement", "title_en": "Event"},
             "same": {"type": "string", "enum": ["subject", "produced", "none"], "default": "subject",
                      "title": "Sur quoi", "title_en": "On what",
                      "x-labels": ["le même sujet que le déclencheur", "l'objet créé par une étape",
                                   "n'importe lequel"],
                      "x-labels_en": ["the same subject as the trigger", "the item created by a step", "any"]},
             "minutes": {**_MINUTES, "title": "Délai en minutes", "title_en": "Time limit in minutes"}}},
         outputs={"until": "datetime", "subject.id": "integer", "data": "json"}, run=_wait, dry_run=_wait_dry)
b.action("chain.flow.if", version=1, provider="chain", label="Si / sinon", label_en="If / else",
         summary="si {value} {op} {than}", summary_en="if {value} {op} {than}",
         params={"type": "object", "required": ["value", "op"],
                 "properties": {"value": {"type": "string", "title": "Valeur", "title_en": "Value"},
                                "op": _OP,
                                "than": {"type": "string", "title": "Comparée à", "title_en": "Compared with"}}},
         outputs={"result": "bool"}, run=_if, dry_run=_if)
b.action("chain.flow.stop", version=1, provider="chain", label="Arrêter", label_en="Stop",
         summary="arrêter", summary_en="stop", params={"type": "object", "properties": {}},
         outputs={}, run=_stop, dry_run=_stop)
b.action("chain.flow.for_each", version=1, provider="chain", label="Pour chaque élément", label_en="For each item",
         summary="pour chaque élément de {items}", summary_en="for each item of {items}",
         params={"type": "object", "required": ["items"],
                 "properties": {"items": {"type": "array", "items": {"type": "object"}, "title": "Éléments",
                                          "title_en": "Items"}}},
         outputs={"count": "integer", "items": "json", "item": "json", "index": "integer"}, run=_each, dry_run=_each)


async def members(db, tenant) -> list[dict]:
    """Personnes du tiroir : membres de l'organisation, ou la personne et celles à qui elle a partagé un groupe."""
    ids = set((await db.execute(
        select(CmGroupShare.user_id).join(CmGroup, CmGroup.id == CmGroupShare.group_id)
        .where(tenant.where(CmGroup), CmGroupShare.status == "accepted", CmGroupShare.user_id.is_not(None))
    )).scalars())
    if tenant.org_id:
        ids |= set((await db.execute(
            select(Membership.user_id).where(Membership.organization_id == tenant.org_id))).scalars())
    elif tenant.owner_user_id:
        ids.add(tenant.owner_user_id)
    users = (await db.execute(select(User).where(User.id.in_(ids), User.is_active.is_(True))
                              .order_by(User.id))).scalars()
    return [{"value": u.id, "label": u.name or u.email} for u in users]


b.source("members", members)


async def _send(ctx: b.RunContext, user_id: int, params: dict) -> b.Outcome:
    rule = await ctx.db.get(CmChainRule, ctx.rule_id) if ctx.rule_id else None
    name, text = rule.title if rule else "", str(params.get("text") or "")
    title = str(params.get("title") or "")
    await cm_push.notify_person(
        ctx.db, user_id, "chain", title=lambda lg: title or trf(NOTIFY_TITLE, lg, name), body=lambda lg: text,
        data={"rule_id": ctx.rule_id, "run_id": ctx.run_id}, link=f"/chain/{ctx.rule_id}",
        group=f"chain:{ctx.rule_id}")
    return b.Outcome("ok", output={"user.id": user_id})


async def _member_id(ctx: b.RunContext, params: dict) -> Optional[int]:
    wanted = params.get("member")
    ids = {m["value"] for m in await members(ctx.db, ctx.tenant)}
    return wanted if wanted in ids else None


async def _notify_me(ctx: b.RunContext, params: dict) -> b.Outcome:
    return await _send(ctx, ctx.owner.id, params)


async def _notify_me_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    return b.Outcome("ok", output={"user.id": ctx.owner.id})


async def _notify_member(ctx: b.RunContext, params: dict) -> b.Outcome:
    user_id = await _member_id(ctx, params)
    if user_id is None:
        return b.Outcome("skipped", reason=b.Reason.ACCESS_REMOVED)
    return await _send(ctx, user_id, params)


async def _notify_member_dry(ctx: b.RunContext, params: dict) -> b.Outcome:
    user_id = await _member_id(ctx, params)
    if user_id is None:
        return b.Outcome("skipped", reason=b.Reason.ACCESS_REMOVED)
    return b.Outcome("ok", output={"user.id": user_id})


_MESSAGE = {"title": {"type": "string", "maxLength": 120, "title": "Titre", "title_en": "Title"},
            "text": {"type": "string", "maxLength": 500, "title": "Message", "title_en": "Message"}}

b.action("chain.notify.me", version=1, provider="chain", label="Me prévenir", label_en="Notify me",
         summary="me prévenir : « {text} »", summary_en="notify me: “{text}”",
         params={"type": "object", "required": ["text"], "properties": dict(_MESSAGE)},
         outputs={"user.id": "integer"}, effect="notify", run=_notify_me, dry_run=_notify_me_dry)
b.action("chain.notify.member", version=1, provider="chain", label="Prévenir un membre", label_en="Notify a member",
         summary="prévenir {member} : « {text} »", summary_en="notify {member}: “{text}”",
         params={"type": "object", "required": ["member", "text"], "properties": {
             "member": {"type": "integer", "x-source": "members", "title": "Membre", "title_en": "Member"},
             **_MESSAGE}},
         outputs={"user.id": "integer"}, effect="notify", run=_notify_member, dry_run=_notify_member_dry)
