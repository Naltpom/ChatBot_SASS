# Chain : plans, droit des briques et exceptions

Suite de [CM_CHAIN.md](CM_CHAIN.md) (registre des briques, moteur, bus d'événements). Code :
`api/src/models/cm_plans.py` (tables), `api/src/services/cm_plans.py` (plans, attribution, limites),
`api/src/services/cm_features.py` (droit d'une brique).

## 1. Plans

Un plan est un ensemble de briques permises et de limites, attribué à la main par un superadmin. Une personne a un
plan au plus ; sans plan, rien ne change pour elle. Aucun paiement, aucune devise, aucune date d'effet : le prix est
indicatif.

Table `cm_plans` :

| champ | valeurs |
|---|---|
| `code` | unique, minuscules, chiffres, `-` ou `_`, 40 caractères au plus (`plan_code_invalid`) |
| `label` | libellé affiché, 120 caractères au plus (`plan_label_invalid`) |
| `price_cents` | entier ≥ 0 ou null (`plan_price_invalid`) |
| `features` | liste de clés `brick.<clé>` du catalogue, sans doublon, triée ; une clé hors `brick.*` : `plan_feature_invalid`, une brique absente du catalogue : `plan_feature_unknown` |
| `limits` | objet aux clés de `cm_plans.LIMITS` : `chain_rules`, `chain_runs_month`, `clip_jobs_month` ; entier ≥ 0 ou null = sans limite ; rangé avec toutes ses clés ; clé inconnue : `plan_limit_unknown`, valeur négative ou non entière : `plan_limit_invalid` |

Table `cm_user_plans` : `user_id` (clé, supprimée avec la personne), `plan_id` (un plan attribué ne se supprime pas),
`set_by_id`, `updated_at`.

Service `cm_plans` ; chaque refus est une `PlanError` (`status`, `code`, `message`, `detail` = `{code, message}` plus
`key` pour une brique ou une limite refusée) :

| fonction | effet, refus |
|---|---|
| `create(db, code=, label=, price_cents=, features=, limits=)` | 422 ci-dessus ; 409 `plan_code_taken` |
| `update(db, plan_id, …)` | champs absents gardés, `limits` donné remplace toutes les limites ; 404 `plan_not_found`, 409 `plan_code_taken` |
| `delete(db, plan_id)` | 404 `plan_not_found` ; 409 `plan_in_use` tant qu'une personne l'a |
| `assign(db, user_id, plan_id, by_id)` | attribue (remplace le précédent), `None` retire ; 404 `user_not_found` ou `plan_not_found` |
| `plan_of(db, user, cache)` | plan de la personne (copie : id, code, libellé, briques, limites) ou None |
| `limit_of(db, user_id, key, cache)` | limite `key` de son plan ; None = sans limite ou sans plan |

Le plan est lu une seule fois par `cache` (dict partagé le temps d'une requête ou d'un passage), le même que celui de
`cm_features.has` : un catalogue entier ne lit le plan qu'une fois.

## 2. Droit d'une brique et exceptions

`cm_features.has(db, user, "brick.<clé>", cache)` décide dans cet ordre, la première étape qui répond l'emporte :

1. exception de la personne (`cm_user_features`) : activée ou désactivée pour elle seule ;
2. réglage global « désactivée » (`cm_feature_defaults`) : interrupteur d'urgence qu'un plan ne rouvre pas ;
3. plan de la personne : brique permise si le plan la cite, fermée sinon ;
4. réglage global « activée » ;
5. règle `auto` de la brique (défaut : admins de CM).

Un plan ne décide que des clés `brick.*` : les fonctionnalités du registre fixe (`app_chain`, `flags`…) gardent
l'ordre exception, réglage global, règle automatique. Chain Maker reste réservé aux admins de CM.

L'exception d'une personne se pose par `cm_features.set_user(db, user_id, "brick.<clé>", enabled, note, by_id)` :
`True` ou `False`, `None` la retire (retour au défaut) ; une clé `brick.*` absente du catalogue lève
`UnknownFeature`. Une brique fermée pour une personne a pour elle les effets d'une coupure : absente de
`GET /chain/catalog`, déclencheur muet, action `skipped brick_cut` ([CM_CHAIN.md](CM_CHAIN.md) §5).

`decide(feature, user, override, default, plan)` rend l'état détaillé (`on`, `source` = `user`, `default`, `plan` ou
`auto`, `override`, `note`) ; `plan` est l'ensemble des clés du plan, None sans plan.
