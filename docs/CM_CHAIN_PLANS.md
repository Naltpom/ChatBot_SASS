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

## 3. Limites

Code : `api/src/services/cm_chain_limits.py`. Les comptes se font en SQL à chaque décision, sans cache ni Redis ; une
personne sans plan, ou dont le plan laisse la limite vide, n'a aucun compte ni verrou.

| limite | compte | au-delà |
|---|---|---|
| `chain_rules` | règles du tiroir de la personne, actives ou non | création refusée (`POST /chain/rules` du site, de l'app et `POST /routine/automations`) : 403 `{code: "plan_limit", message, limit}` ; les règles déjà là au-delà du plafond restent, modifiables |
| `chain_runs_month` | exécutions `running`, `waiting`, `succeeded`, `failed` de la personne (`owner_user_id`) depuis le début du mois civil de Paris, toutes règles, celles des règles supprimées comprises, plus les `cancelled` par la suppression de leur règle (`error` = `rule_deleted`) | exécution réservée `skipped`, raison `plan_limit` (journal « ignorée : plafond du plan »), par le tick comme par un webhook (`admit`) |
| `clip_jobs_month` | réservations `clip.job.reserved` de la personne depuis le début du mois civil de Paris (gardées 40 jours) | étape `clip.job.start` `skipped plan_limit` avec le message, rien de créé ([CM_CHAIN_CLIP.md](CM_CHAIN_CLIP.md) §2) |

Les exécutions `skipped` ne comptent pas, ni les `cancelled` pour une autre raison (règle désactivée ou arrêtée), même
si la règle est supprimée ensuite. Une règle seulement modifiée, activée ou réactivée n'est pas recomptée.

Concurrence : les règles et les exécutions se comptent sous `pg_advisory_xact_lock(LOCK_CLASS « cPln », personne)`,
pris juste avant le compte et gardé jusqu'au commit de la règle créée ou de l'exécution réservée, que l'appelant
valide aussitôt, sans appel réseau entre les deux : deux réservations simultanées au plafond moins un n'en jouent
qu'une. Les projets Clip Maker se comptent sous le verrou « cClp » de Clip Maker, avec ses plafonds du jour et de la
semaine. Un compte qui échoue lève : rien n'est réservé.

Suppression d'une règle : ses exécutions restent (`rule_id` vidé, ON DELETE SET NULL), celles qui attendaient passent
`cancelled` avec `error` = `rule_deleted` et restent comptées (elles avaient commencé) ; celles déjà annulées avant ne
l'étaient pas et ne le sont pas davantage : le compte reste le même. Une exécution sans règle n'est ni reprise, ni
réveillée par un événement attendu, ni montrée par les routes (`GET /chain/runs/{id}` : 404) ; une exécution en cours
au moment de la suppression finit `cancelled` (`rule_deleted`, comptée) si elle n'avait pas commencé, et le balayage
des exécutions interrompues la passe `failed` sans toucher de règle. Le balayage du moteur passe aussi `cancelled`
(`rule_deleted`) une attente sans règle restée ouverte, et efface les exécutions sans règle commencées avant le mois
civil précédent (elles ne servent qu'au compte du mois), leurs étapes avec elles. La purge d'un compte
(`account_purge`) efface toutes les exécutions de la personne et de ses équipes, avec ou sans règle.

## 4. API d'administration

Code : `api/src/routers/cm_admin_chain.py` et `api/src/services/cm_chain_admin.py`. Routes réservées aux admins de cm
(`memberships.require_admin("cm")`, 2FA comprise) : 403 « Réservé aux administrateurs » sinon, comme le reste de
`/api/cm/admin`.

| route | réponse |
|---|---|
| `GET /api/cm/admin/chain/bricks` | `{bricks}` : toutes les briques du catalogue, utilisables ou non, dans l'ordre du catalogue |
| `GET /api/cm/admin/chain/plans` | `{plans, limits}` : plans triés par code, chacun avec `holders` ; `limits` = clés de limites connues |
| `POST /api/cm/admin/chain/plans {code, label, price_cents?, features?, limits?}` | 201, le plan |
| `PATCH /api/cm/admin/chain/plans/{id}` | le plan ; seuls les champs envoyés changent, `limits` envoyé remplace toutes les limites |
| `DELETE /api/cm/admin/chain/plans/{id}` | `{ok: true}` ; refusé tant que le plan est attribué |
| `PUT /api/cm/admin/chain/users/{id}/plan {plan_id}` | attribue (remplace le plan précédent), `null` retire ; rend `{user_id, plan, usage}`, `plan` et `usage` null sans plan |

Fiche d'une brique : `key`, `feature` (`brick.<clé>`), `kind`, `provider`, `version`, `label`, `label_en`, `summary`,
`summary_en`, `usable`, `inputs` (`[{name, type, required, title, source}]` tirés du schéma des paramètres ; `type`
`json` si le schéma n'en donne pas, `source` = `x-source` du champ ou de ses éléments), `outputs` (`[{name, type}]`),
`cost` (unités par exécution), `effect`, `default` (réglage global : `true`, `false` ou null), `auto` (règle
automatique en clair), `exceptions` (`[{user_id, name, email, enabled, note, updated_at}]`), `rules` (nombre de règles,
tous tiroirs, qui citent la brique, déclencheur, conditions, étapes et sous-étapes ; une fois par règle), `plans`
(`[{id, code, label}]` des plans qui la contiennent). Les règles se lisent en une requête, les exceptions en une, les
plans en une.

Plan : `id`, `code`, `label`, `price_cents`, `features`, `limits` (toutes les clés de §3, null = sans limite),
`created_at`, `updated_at` ; dans la liste, `holders` = `[{user_id, name, email, since, usage}]`. `usage` vaut
`{limite: {used, max}}` pour chaque limite de §3, comptée comme pour la décision (même mois civil de Paris).

Refus : `{detail: {code, message, key?}}` ; 422 `plan_code_invalid`, `plan_label_invalid`, `plan_price_invalid`,
`plan_feature_invalid`, `plan_feature_unknown`, `plan_limit_invalid`, `plan_limit_unknown` (`key` : la clé fautive) ;
409 `plan_code_taken`, `plan_in_use` ; 404 `plan_not_found`, `user_not_found`.

Exception d'une personne pour une brique : `PUT /api/cm/admin/users/{id}/features/brick.<clé> {enabled, note}` (200,
null = retour au défaut), comme pour une clé du registre. Le filtre et le compte « override » de
`/api/cm/admin/users` ne comptent que les exceptions des clés du registre.
