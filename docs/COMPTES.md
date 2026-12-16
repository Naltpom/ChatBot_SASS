# Comptes Chapote : une identité, une adhésion par app

User story #33 de cm (admin/user-stories). Code : `api/src/services/memberships.py`, `api/src/services/user_apps.py`,
migration `api/alembic/versions/2026_12_07_c1a0de5e5538_app_memberships.py`.

## Le modèle

- **Un compte Chapote = une adresse e-mail.** Les données communes à toutes les apps sont sur `users` :
  pseudo (`nickname`), prénom (`first_name`), nom (`last_name`), date de naissance (`birth_date`), e-mail ;
  connexion par mot de passe ou Google. Une inscription avec une adresse déjà connue est refusée (409 « Un compte
  Chapote existe déjà avec cette adresse… ») : on se connecte avec son compte existant.
- **Une adhésion par app** (`user_apps`, une ligne par compte et par app : `chapote`, `cm`, `music`, `emails`) :
  - `status` : `active` (membre), `waitlist` (liste d'attente : bêta de cm), `blocked` (refusé par un admin) ;
  - `role` : `member`, `admin` (administre **cette** app seulement), `service` (compte d'une routine) ;
  - `first_seen_at`, `last_seen_at`, `joined_at`.
- **Le propriétaire de la plateforme** (`users.is_platform_owner`, et l'adresse `PLATFORM_OWNER_EMAIL`,
  nathan.provost78990@gmail.com par défaut, quoi qu'il arrive) est admin de chaque app, y compris les futures. Son
  rôle ne se change pas depuis les pages d'administration.
- `users.is_superadmin` = admin de chapote.fr (gardé en phase avec le rôle `admin` de l'app `chapote`), lu tel quel
  par les routes de chapote.fr (équipes, chatbots, facturation, prospection).

Être inscrit ou admin sur chapote.fr ne donne rien sur cm ni sur music.

## Qui entre dans quelle app (première visite : `memberships.touch`)

| app | règle |
|---|---|
| chapote.fr | ouverte : membre aussitôt |
| music | ouverte : membre aussitôt |
| cm | membre si cm est ouvert à tous, si la personne a été invitée (groupe partagé), ou équipe (`CM_ACCESS_EMAILS`, compte de la routine) ; sinon **liste d'attente** : « Rejoindre la bêta » et le formulaire bêta, comme une personne sans compte |
| emails | outil interne : sur décision d'un admin seulement (refusé sinon) |

Accès à cm (`cm_launch.access_for`) : équipe, cm ouvert, adhésion cm `active`, ou invitation. Un admin de cm qui
donne l'accès écrit l'adhésion (`cm_launch.grant`) et le libellé `users.cm_access` (« beta »).

Pendant la bêta privée, un compte inscrit sur cm par e-mail dont la seule adhésion est la liste d'attente de cm, qui
n'a jamais confirmé son adresse et dont l'échéance de confirmation est passée, est supprimé au ménage horaire, s'il
n'a rien d'autre (`services/cm_waitlist_purge.py` ; règles complètes : docs/ACCOUNT_DELETION.md, « Comptes jamais
confirmés de la liste d'attente de cm »).

## Droits d'administration

Chaque routeur fixe son app, jamais l'en-tête de la requête :

| routes | dépendance |
|---|---|
| `/api/admin/*` (chapote.fr), modules TikTok / YouTube de chapote.fr | `require_superadmin` = admin de chapote.fr |
| `/api/cm/admin/*`, administration bêta et parcours de cm, Proto Cut | `memberships.require_admin("cm")` |
| `/api/admin/music/*`, admin de la boutique (`/api/music/admin/*`, partitions privées) | admin de `music` |
| emails.chapote.fr et son MCP | admin de `emails` |

2FA obligatoire en production pour l'admin de n'importe quelle app (`twofa_required` de `/api/auth/me`).
`/api/auth/me` : `is_superadmin` = admin de **l'app de la requête** ; plus `app`, `is_platform_owner`,
`memberships` et les données communes.

## Une connexion par app

- Le cookie de session `chapote_session` est limité au site (plus de domaine commun `.chapote.fr`) ; l'ancien cookie
  commun est effacé à la connexion ou au renouvellement. Il faut donc se reconnecter une fois sur chaque app.
- Chaque session est liée à son site (`user_sessions.app`, déduit de l'hôte : `CM_URL`, `MUSIC_URL`, `EMAILS_URL`,
  `API_URL` / `APP_URL`) : une session ouverte sur cm est refusée (401) sur chapote.fr et inversement.
- `POST /api/auth/logout` : déconnexion de ce site seulement. `POST /api/auth/logout-all` (« Se déconnecter de
  partout ») : ce site et les sessions de ce navigateur sur les autres apps (cookie `chapote_device`, commun).
  Les autres appareils : Sécurité → « Déconnecter les autres appareils ».

## Pages d'administration

- **cm** (`/admin/utilisateurs`) : les personnes de cm (membres ; filtres liste d'attente, refusés, admins, bêta,
  exceptions de fonctionnalités) ; donner l'accès, remettre en liste d'attente, refuser, rendre admin de cm
  (`PUT /api/cm/admin/users/{id}/membership`).
- **chapote.fr** (Utilisateurs) : les membres de chapote.fr, rendre admin de chapote.fr
  (`PUT /api/admin/users/{id}/apps/chapote`) ; le propriétaire a en plus la console de tous les comptes Chapote
  (`GET /api/admin/users?scope=all`) et change les adhésions de toute app. Chaque compte y porte aussi `activity`
  (voir music ci-dessous).
- **music** (`/admin` de music.chapote.fr) : les comptes de la boutique, leurs achats, rôle admin, accès refusé
  (`GET/PUT /api/music/admin/members`), et leur dernière activité par app et par plateforme (`activity` :
  music, cm et chapote lus dans les sessions web, `cm-mobile` en iOS ou Android d'après le user-agent ; Ghost Hands
  d'après ses téléphones, notés toutes les 5 min au plus). « En ligne » = activité de moins de 15 min. `last_login` est
  la dernière saisie d'identifiants, sur n'importe quelle app.

## Reprise des données (migration)

- propriétaire : membre et admin de chaque app ; `is_superadmin` vrai ;
- chapote.fr : comptes inscrits sur chapote.fr (ou avant le suivi des apps), membres d'une équipe, anciens superadmins
  (admins de chapote.fr) ;
- cm : membres = acceptés dans la bêta, invités par un partage, ou ancien accès « actif » déjà passé par cm, **sauf
  les anciens superadmins** (un admin de chapote.fr rejoint la bêta comme tout le monde) ; liste d'attente = inscrits
  au formulaire bêta et autres passages sur cm ; `cm_access` aligné ;
- music : comptes inscrits sur music et passages déjà notés ; les anciens superadmins qui y étaient passés en sont
  admins ;
- emails : les anciens superadmins qui l'utilisaient en restent admins, les autres lignes sont refusées ;
- prénom, nom et date de naissance repris de `cm_user_identities`.
