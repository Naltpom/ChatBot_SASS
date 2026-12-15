# Chain : briques de Clip Maker

Suite de [CM_CHAIN.md](CM_CHAIN.md) (registre des briques, moteur, bus d'événements) et de
[PROTO_CUT.md](PROTO_CUT.md) (projets, « Projets lancés par une automatisation », « Événements des projets »). Code :
`api/src/services/bricks/clip.py` (déclarations), `api/src/services/bricks/_clip_start.py` (lancer),
`api/src/services/bricks/_clip_wait.py` (attendre), `api/src/services/bricks/_clip_schedule.py` (programmer),
`api/src/services/bricks/clip_templates.py` (modèle), `api/src/cm/apps/clip/jobs.py` (démarrage d'un projet, empreinte,
tiroir), `api/src/cm/apps/clip/notify.py` (événements `clip.job.*`), `api/src/cm/apps/chain/hooks/service.py` (mode signé
exigé), `api/src/services/cm_bricks.py` (`Reason.CLIP_BLOCKED`) ; textes des raisons : `shared/cm-core/apps/chain/rules/chain.ts`.

## 1. Disponibilité

Fournisseur `clip`, toutes les briques en version 1, avec la fonctionnalité `app_clip` en plus de `brick.<clé>`
(défaut : admins de CM). Chain Maker n'est ouvert qu'aux admins de CM : une autre personne reçoit 403
`chain_forbidden` sur ses routes. Un admin de CM dont l'app Clip est coupée ne voit aucune brique `clip.*` dans
`GET /chain/catalog`, l'enregistrement d'une automatisation qui en cite une rend 422 `brick_unavailable`, et une
automatisation déjà enregistrée qui en joue une s'arrête en `skipped brick_cut:<clé>`.

## 2. Lancer Clip Maker (`clip.job.start`)

Action, effet `external`, coût `{clip_job: 1, claude_eur: 1}` (estimation). Paramètres :

| paramètre | valeurs |
|---|---|
| `url` | lien de la vidéo, 2 000 caractères au plus (`{{hook.video_url}}` d'un webhook signé) |
| `review` | `with` (défaut) : le projet s'arrête sur « Moments à valider » ; `without` : rendu sans arrêt |
| `clips` | 0 à 15, 0 = auto |
| `instructions` | consignes pour la sélection, 1 000 caractères au plus |

Contrôles dans l'ordre, le premier qui refuse donne le résultat :
1. adresse jugée sans réseau (`safe_fetch.check_download_url`) : `failed url_refused:<scheme|credentials|url|
   not_public>` ;
2. projet de la personne déjà créé par cette étape (`job.chain.ref` = `chain/<règle>/<exécution>/<chemin>`) : `ok`
   avec ce projet, rien de relancé (étape rejouée, reprise) ;
3. plafonds par personne, sous `pg_advisory_xact_lock` (classe « cClp », personne) dans une session à part :
   `CHAIN_JOBS_DAY_MAX` = 10 projets automatiques par jour de Paris, `UNREVIEWED_WEEK_MAX` = 10 projets sans
   relecture sur 7 jours glissants ; au-delà : `skipped quota` avec le message, rien de créé. Puis `clip_jobs_month`
   du plan de la personne, réservations `clip.job.reserved` du mois civil de Paris
   ([CM_CHAIN_PLANS.md](CM_CHAIN_PLANS.md) §3) : `skipped plan_limit` avec le message, rien de créé. Sinon une réservation
   immuable `clip.job.reserved` est écrite dans cm_events (tiroir de la personne, clé d'unicité
   `clip_job:<référence>`, `data` : `rule_id`, `run_id`, `ref`, `review`) et validée ; l'étape rejouée retrouve la
   sienne ;
4. résolution DNS hors de toute transaction (`safe_fetch.resolve_public_ip`) : `failed url_refused:<not_public|
   unresolvable|…>`, réservation retirée (`cm_events.withdraw`) ;
5. `clip.jobs.start` : projet de la personne de la règle, options des réglages de Clip Maker avec `review`,
   `clips` et `instructions`, bloc `chain = {rule_id, run_id, org_id, ref}` (`org_id` = tiroir de la règle : null
   pour le sien, -P pour celui de la personne P) ; une erreur retire la réservation si aucun projet n'a été créé.

Sorties : `job.id` (type `clip_job` : empreinte entière de 53 bits de l'id du projet, `jobs.subject_id`), `job.key`
(id texte), `job.url` (page du projet dans Clip Maker), `review`. Objet produit `("clip_job", job.id)`. Les
réservations sont purgées avec cm_events (8 jours), ce qui couvre la fenêtre de 7 jours.

## 3. Attendre les clips prêts (`clip.job.wait`)

Action sans effet. Paramètres : `job` (variable `clip_job`, par exemple `{{steps.1.job.id}}`), `minutes` (défaut 360,
10 à 10 080). Le projet est relu dans `job.json` à chaque passage (par son id texte, gardé dans `again` au premier
passage) :

| état du projet | résultat |
|---|---|
| en file, en cours, interrompu (repris tout seul), à valider | `waiting`, prochaine lecture dans 60 s au plus |
| terminé | `ok`, sorties `clips` (clips rendus seulement : `{job_id, clip_id, title, score, duration}`) et `count` |
| en erreur (relais du PC éteint…) | `failed clip_blocked:<message>`, sans attendre le délai |
| supprimé pendant l'attente | `skipped removed` |
| introuvable au premier passage, ou d'une autre personne | `skipped not_found` |
| délai écoulé | `skipped timeout`, et une notification « chain » à la personne de la règle (ref `chain:<règle>:clip_timeout:<exécution>` : une seule par exécution) |

L'exécution reprend au tick qui suit la lecture suivante : 2 min au plus après le passage du projet à « terminé ».
L'essai lit le projet tel qu'il est, sans attendre ni prévenir ; un essai du modèle ou d'une règle qui lance son
projet s'arrête donc à cette étape en `not_found`, l'essai de `clip.job.start` ne créant aucun projet. Les clips se parcourent ensuite par
`chain.flow.for_each` (`{{steps.2.clips}}`) ; un refus sur un élément arrête la boucle (règle générale du moteur).

## 4. Programmer le clip (`clip.clip.schedule`)

Action, effet `publish`, coût `{ig_publish: 1, youtube_upload: 1}`. Paramètres :

| paramètre | valeurs |
|---|---|
| `clip` | un élément de `clips` de `clip.job.wait` (`{{steps.N.item}}` dans `chain.flow.for_each`) |
| `accounts` | comptes TikTok, YouTube, Instagram ou Facebook du tiroir ; autre plateforme ou compte choisi deux fois : 422 `invalid` à l'enregistrement (`validate`) |
| `per_day` | 1 à 24 clips par jour (défaut 3) |
| `from`, `to` | plage `HH:MM` de Paris (défaut 09:00-21:00), 30 min au moins ; sinon 422 `invalid` |
| `caption` | légende de toutes les plateformes ; vide : textes du clip |

Une publication par clip, référence `proto-cut/<projet>/<clip>` (celle de « Programmer les clips »), une cible par
compte au prochain créneau de clips libre (`autoschedule.free_slots` : mêmes créneaux que la programmation
automatique, seuls les clips comptent, maintenant + 20 min au plus tôt). Ordre des contrôles :
1. clip : projet de la personne de la règle, clip rendu avec son fichier, sinon `skipped not_found` ; objet illisible :
   `failed invalid` ;
2. comptes encore du tiroir et modifiables par la personne, sinon `skipped access_removed` ;
3. référence déjà portée par une publication active du tiroir (à la main, programmation automatique, étape rejouée) :
   `ok`, `state: already`, rien de créé ni de noté ; publication plus ancienne que le clip (id de clip réutilisé
   par une nouvelle sélection) : `failed` avec le message de Clip Maker ;
4. aucun créneau dans les 400 jours : `skipped no_free_slot` ;
5. création par `cm_post_create.create_video_post(launch=False)` dans une session à part : textes `caption`, sinon
   `clip.texts`, sinon titre, légende et hashtags de la sélection (jamais d'appel de Claude) ; couverture `cover.jpg`
   du clip si elle existe ; TikTok en brouillon (`mode: draft`, `unattended_options`), YouTube public, pas pour
   enfants. Refus : limite par 24 h `skipped quota`, espace `skipped access_removed`, sinon `failed` avec
   le message du service (stockage Chapote plein compris ; sortie `message`).

Sorties : `clip.key` (`<projet>/<clip>`), `post.id`, `post.ref`, `state` (`scheduled`, `already`, `refused`),
`scheduled_at`. Objets produits : la publication et ses cibles. Le clip n'est pas réécrit : l'état « programmé » de
la page du projet vient de la référence (`publications.attach`, GET /jobs/{id}). L'essai lit le clip, les comptes,
la référence et le prochain créneau sans rien écrire.

## 5. Modèle « clipper »

| clé | titre | métiers | définition |
|---|---|---|---|
| `clip.clipper` | Lien reçu → clips programmés | `clipper` | `chain.hook.received` (`video_url`) : `clip.job.start` `{{hook.video_url}}` avec relecture, `clip.job.wait` 360 min, `chain.flow.for_each` `{{steps.2.clips}}` : `clip.clip.schedule` `{{steps.3.item}}` sur [comptes], 3 par jour de 09:00 à 21:00 |

Seuls les comptes sont à compléter. Le modèle lance Clip Maker : son webhook n'accepte que le mode signé (§7).

## 6. Déclencheurs

`clip.job.review` (moments à valider), `clip.job.done` (clips prêts), `clip.job.blocked` (projet bloqué) : source
`Outbox`, lignes de cm_events écrites par `clip.notify` une fois par passage d'un projet (PROTO_CUT.md,
« Événements des projets »). Un événement ne vaut que dans son tiroir, toujours celui d'une personne comme les
règles : la personne P du tiroir de l'automatisation qui a lancé le projet (`chain.org_id` = -P), sinon celle du
tiroir de sa programmation automatique (-N, ou le propriétaire d'une équipe), sinon la personne propriétaire.

Paramètres : `origin` (`any` par défaut, `automation` : projets lancés par une automatisation, `manual` : lancés à la
main ; lu dans le projet, un projet effacé ne passe que `any`) ; `min_count` pour `clip.job.done` (au moins N clips
rendus).

Sorties : `job.id` (`clip_job`), `job.key`, `job.title`, `job.url`, `count` (moments proposés pour `review`, clips
rendus sinon) ; `clips` pour `done` (même forme que la sortie de `clip.job.wait`) ; `job.error` pour `blocked`.

**Anti-boucle** : le sujet de l'événement est `("clip_job", job.id)`, l'objet que `clip.job.start` produit ; un
événement d'un projet lancé par la règle R ne déclenche jamais R, il peut déclencher les autres règles du tiroir.

## 7. Webhook entrant

Une automatisation dont une étape (sous-étapes comprises) a un coût `clip_job` n'accepte que le mode signé, comme
une automatisation qui publie : 422 `signed_required` à la création du webhook en mode jeton, au passage en jeton,
et à la réception d'un appel en mode jeton (`cm_chain_hooks.publishes`). Le lien d'une vidéo (`video_url`) n'est de
toute façon accepté qu'en mode signé.

## 8. Raisons

| raison | sens |
|---|---|
| `url_refused:<raison>` | lien refusé avant tout téléchargement |
| `quota` | plafond du jour ou des projets sans relecture atteint |
| `plan_limit` | plafond mensuel des projets Clip Maker du plan atteint (« plafond du plan ») |
| `clip_blocked:<message>` | projet en erreur dans Clip Maker (« projet Clip Maker bloqué ») |
| `removed` | projet supprimé pendant l'attente |
| `not_found` | projet ou clip introuvable, ou d'une autre personne |
| `timeout` | délai d'attente dépassé (« délai ») |
| `access_removed`, `no_free_slot` | refus du planning pour un clip à programmer (`quota` : limite de publications par 24 h) |
| `brick_cut:<clé>` | app Clip coupée pour la personne |

## 9. Tests

`api/tests/cm/apps/chain/test_cm_chain_clip.py` (projet lancé depuis un webhook, étape rejouée, attente, déclencheurs et
anti-boucle, sans relecture) et `api/tests/cm/apps/chain/test_cm_chain_clip_guards.py` (plafonds, liens refusés, projet bloqué,
supprimé ou d'une autre personne, délai, mode jeton, accès, plafond mensuel du plan), `api/tests/cm/apps/chain/test_cm_chain_clip_schedule.py` (de bout en
bout depuis le webhook signé avec le modèle, clip déjà programmé, refus du planning, clip ou compte hors de portée,
essai, contrôles à l'enregistrement, modèle) : vraie base, catalogue réel, vraie vidéo (ffmpeg), processus de
travail, DNS, Claude et notifications simulés.
