# Réseau social de l'app Ghost Hands

Code : `api/src/ghosthands/` (`core/auth.py` : session de l'app et droits ; `social/<fonction>/` : `service.py` pour
la logique, `router.py` pour l'app, `admin_router.py` pour l'admin de music). Branché par `src/ghosthands/registry.py`.

## Droits

`entitlement` renvoie `pro` (abonnement créateur : éditeur, import, remix) et `plan` = `creator`, `player` ou `null`.
L'offre joueur est l'abonnement Google Play nommé par `GHOSTHANDS_PLAYER_PRODUCT` ; tant que la variable est vide,
toutes les publications sont jouables. Ensuite, sans abonnement, on joue ses propres publications, les morceaux élus et
un morceau par créateur (`free_submission_id` du profil, sinon sa plus ancienne publication). Une publication non
jouable est renvoyée sans `notes`, avec `playable: false`.

## Contrat (`/api/music/app`)

| route | rôle |
|---|---|
| `GET/PUT /profile`, `GET /handles/{h}` | son profil (`handle` 3 à 24 caractères `a-z0-9_.`, `display_name`, `bio`, `allow_requests`, `free_submission_id`) |
| `GET /users?q=`, `GET /users/{h}` | recherche par début de pseudo ; profil public, `relation` (`self`, `none`, `friends`, `incoming`, `outgoing`), `can_message`, `latest` |
| `GET /community?sort=top\|new&piece=&author=&instrument=` | publications ; chaque élément a `author`, `piece`, `comments`, `elected` (`day`, `videos`), `playable`, `mine` |
| `PUT/DELETE /community/{id}/vote` | like |
| `PUT /community/{id}/piece` | morceau d'origine (`piece_slug` du catalogue) ou `null` |
| `GET/POST /community/{id}/comments`, `DELETE /comments/{id}` | commentaires (pagination `before`) ; supprimer : l'auteur du commentaire ou de la publication |
| `POST /reports` | `kind` = `post`, `comment`, `message` (avec `target_id`) ou `profile` (avec `handle`) |
| `GET /blocks`, `PUT/DELETE /blocks/{h}` | bloquer retire l'amitié et cache tout entre les deux comptes |
| `GET /friends`, `PUT/DELETE /friends/{h}` | demande, acceptation, retrait |
| `GET /messages`, `GET/POST /messages/{h}`, `PUT /messages/{h}/accept\|decline` | conversations ; `state` = `open`, `incoming`, `outgoing`, `declined`, `none` |
| `GET /hall-of-fame` | morceaux élus, du plus récent |

Commenter, ajouter un ami et écrire demandent un profil (409 `profile_required`). Un message entre amis peut joindre
une publication (`submission_id`) ; un inconnu n'envoie qu'une demande d'un message texte (403 `requests_off` si le
profil les refuse, 409 `request_pending` ensuite). Une demande refusée reste « envoyée » pour son auteur.

## Admin (`/api/admin/music/social`)

- `GET /reports?status=open|hidden|dismissed`, `PATCH /reports/{id}` `{action: hide|dismiss}` : masquer écarte la
  publication, ou cache le commentaire, le message ou le profil, et règle les autres signalements du même contenu.
- `GET /daily` (réglages, élus, candidats), `PUT /daily/settings` `{daily_auto, daily_hour}`, `POST /daily/pick`,
  `PUT /daily/{jour}/videos`, `DELETE /daily/{jour}`, `GET /daily/{jour}/notes.json` (format de production).

Candidats du jour : likes des 7 derniers jours, jamais une publication déjà élue ni un morceau d'origine déjà élu. En
automatique, la tâche de fond élit le premier candidat à `daily_hour` (heure de Paris). L'élu passe en `selected`.
