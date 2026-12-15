# Fusion cm : spécification d'exécution (01/12/2026)

Complète [CM_FUSION.md](CM_FUSION.md) (le pourquoi, le modèle, les étapes) et [CM_FUSION_CARTE.md](CM_FUSION_CARTE.md)
(où est le code). Ici : le COMMENT, assez précis pour l'implémenter sans redécider.

## Principe : le tiroir d'une personne remplace l'équipe, la mécanique de droits ne change pas
Aujourd'hui un `Tenant` est une équipe (`org_id`) ou les comptes perso (`owner_user_id`). Un membre limité à des
groupes reçoit un tenant « restreint » (`allowed`, `account_roles`, `group_roles`, `cm_role` plafonné à editor,
`keyword_*`) calculé par `cm_access.enrich`. **On garde exactement cette mécanique**, mais le tiroir est toujours
celui d'une PERSONNE :

- **Mon tiroir** : `Tenant(org_id=None, owner_user_id=moi)`, admin de tout (comme le perso aujourd'hui).
- **Le tiroir d'une autre personne O, vu par moi** : `Tenant(org_id=None, owner_user_id=O)` restreint, calculé à partir
  des partages acceptés (`cm_group_shares.status = 'accepted'`, `user_id = moi` ou e-mail = le mien) sur des groupes
  dont O est propriétaire (`cm_groups.owner_user_id = O`, `organization_id IS NULL`). Même calcul que le chemin
  « membre restreint » d'`enrich` : `allowed` = comptes de ces groupes, `group_roles`, `account_roles` (le plus haut),
  `cm_role` = `_cap(rôle le plus haut)`, `keyword_groups` / `keyword_accounts`, `group_ids`. Aucun partage → 404.
  Ainsi les 65 `require(tenant, …)` gardent leur sens actuel (aucune élévation de droits possible).
- `Tenant.where(model)` reste `owner_user_id == O` (déjà le cas quand `org_id` est None) ; `allowed` filtre les
  comptes comme aujourd'hui.

## Identifiant de tiroir dans l'API (compatibilité des apps installées)
Les clients envoient et reçoivent `org_id` pour désigner un espace. On garde ce champ, avec un nouveau sens :
- `null` = mon tiroir ;
- **`-N` (négatif) = le tiroir de la personne N** (partagé avec moi) ;
- un `org_id > 0` (anciens clients, routines claude-cloud `org_id=3`) est **traduit** en son propriétaire
  (`organizations.owner_user_id`) : moi → `null`, une autre personne → `-N`, sans partage → 404. Pendant la transition
  (avant la migration), une équipe qui a encore des données cm gardait l'ancien chemin (Membership) ; retiré au
  ménage du 01/12/2026.
- Toutes les réponses (comptes, groupes, publications, `/spaces`, partages, adresses Google de la bibliothèque,
  notification « stockage plein »…) émettent l'identifiant de tiroir relatif à la personne qui lit : `null` pour ce
  qui est à elle, `-N` sinon. Plus jamais d'id d'équipe > 0 pour des données cm après la migration.
- « Équipe avec données cm » (ancien chemin, transition, **retiré au ménage du 01/12/2026**) = c'était une ligne dans
  une table PROPRE à cm, la même liste que la migration (`cm_fusion.CM_ONLY_MODELS`, module supprimé au ménage :
  Instagram, Threads, Facebook, publications cm, groupes, dossiers, Drive, mots-clés, commentaires, propositions,
  adresses Google, données effacées, rôles cm). Une équipe qui n'a que des comptes ou publications TikTok / YouTube
  (Espace client chapote.fr) est **hors de cm** : absente de `/spaces` et de `scope=all`, son `org_id` est traduit en
  son propriétaire comme toute équipe (tranché le 01/12, relecture finale).
- Équipe migrée (`cm_migrated_teams`) : son `org_id` désigne le tiroir de la personne qui a reçu ses données
  (`cm_migrated_teams.owner_user_id`), même si l'équipe change ensuite de propriétaire sur chapote.fr (transfer-owner) :
  les comptes, eux, ne bougent pas.
- `/spaces` : mon tiroir (`org_id: null`) + un élément par personne qui m'a partagé un groupe accepté
  (`org_id: -N`, `name` = « Comptes de <nom> », `owner: false`, `cm_role` = rôle le plus haut, `accounts` = nombre de
  comptes partagés, `storage` = celui du propriétaire en lecture, `state` jamais « missing » pour un invité).

Points d'entrée à adapter : `routers/tiktok.py` (`_tenant`, `_tenant_of`, `get_membership` côté cm seulement),
`routers/cm.py` (`_tenant`, `_tenant_for_row`, `/spaces`, `_annotate_accounts`, sorties de groupes / publications),
`services/cm_access.py` (`enrich`, `_all_tenants`, `resolve_scope` avec jetons `user:N`/`-N` en plus de `org:N`,
`taken_elsewhere`, `owns_account`, `set_connector`, `connect_group`, `home_org` → toujours mon tiroir sauf groupe
visé), `cm/apps/espace/team/router.py` / `cm_sharing.py` / `cm_invite_links.py` / `services/cm_share.py` (partager un groupe de
mon tiroir SANS créer d'équipe ni de Membership ; accepter un partage ne crée pas de Membership ;
`ensure_shareable` ne crée plus rien). chapote.fr (`app=chapote` sur `/api/tiktok` et `/api/youtube`, chatbots,
facturation) garde ses équipes : ne rien changer à son chemin.

## Connexion d'un compte
Toujours dans le tiroir du propriétaire : le mien, ou, si je le connecte DANS un groupe d'une autre personne dont je
suis admin, le tiroir de cette personne (le compte entre dans son groupe, `connected_by_user_id` = moi) : c'est
elle qui en est propriétaire et dont le Drive reçoit les vidéos. Un groupe ne contient que des comptes de son
propriétaire. Propriétaire au sens de `owns_account` (déconnecter, transférer ou changer de propriétaire, réglages du
compte, supprimer ses données) : dans un tiroir, seulement la personne à qui il est ; l'admin du groupe qui y a
connecté le compte n'en fait rien de cela (il publie et gère le groupe selon son rôle). Pendant la transition, une
équipe pas encore migrée gardait l'ancienne règle (son administrateur, ou la personne qui a connecté le compte) ;
retiré au ménage du 01/12/2026.

## Groupes
- Partager = ajouter une personne à un groupe (rôle admin / editor / viewer). Plus de partage compte par compte :
  les routes qui donnent un compte seul (anciennes `/shares`, `account_keys`) créent ou réutilisent un groupe
  visible au lieu d'un groupe implicite caché ; les groupes implicites existants « Accès de … » deviennent visibles
  (rien à cacher côté serveur). « Donner accès » (`POST /sharing/give`) sans `group_name` et avec un seul compte coché :
  le groupe prend le nom de ce compte ; « Accès de <e-mail> » ne reste que pour l'ancienne route `/shares` et
  plusieurs comptes sans nom. Sans nom choisi, un de ces groupes déjà partagé avec la même personne est réutilisé (les
  comptes s'y ajoutent).
- cm ne crée plus d'équipe ni n'invite à une équipe : `POST /api/cm/team` et `POST /api/cm/team/{org_id}/members`
  ont répondu 410 pendant la transition, puis ont été supprimés au ménage du 01/12/2026 (avec toutes les routes
  `/api/cm/team…`) ; la barrière d'accès (`cm_launch.invited`) ne lit plus que les partages de groupe non refusés
  (les membres et rôles cm d'une équipe encore pleine, lus pendant la transition, ne le sont plus depuis le ménage).
- Écritures dans un tiroir partagé : le rôle sur le tiroir (le plus haut de mes groupes) ne suffit jamais pour ce qui
  relève d'un groupe ou d'un compte précis : bibliothèque (vidéos, relecture, brouillons) = rôle sur le groupe du
  dossier ; relancer l'archivage de tout = seulement les publications dont je peux modifier chaque compte ;
  compléter une publication = pouvoir publier sur au moins un de ses comptes (les cibles invisibles ne sont jamais
  décrites).
- Nouvelles colonnes `cm_groups.avatar_url` (texte, nullable) et `cm_groups.description` (texte, nullable) + migration
  Alembic. Nom par défaut : à la création depuis un seul compte sans nom fourni, nom = nom du compte. Photo : seulement
  une image envoyée, `avatar_url` = `/api/cm/groups/{id}/avatar?v=…` ; sinon `null` et les interfaces montrent la
  photo ACTUELLE du premier compte (`groupPhotos`). Le serveur ne recopie jamais l'adresse d'un compte (les photos
  Instagram et TikTok sont des adresses signées qui expirent, et une adresse quelconque serait chargée par chaque
  invité) ; les anciennes copies sont effacées par la migration `c1a0de5e5523`. Modifiables : `PATCH /groups/{id}`
  accepte `avatar_url: null` (efface l'image envoyée ; renvoyer l'adresse actuelle ne change rien, toute autre adresse
  → 400) et `description` (≤ 500 caractères) ; `POST /groups` refuse une adresse ; `PUT /groups/{id}/avatar` (image
  ≤ 2 Mo, png/jpeg/webp) range le fichier dans le volume média et `GET /groups/{id}/avatar` le sert (même contrôle
  d'accès que le groupe, plus une personne invitée : invitation en attente à son adresse, ou `?t=<jeton>` d'un lien
  d'invitation valide de ce groupe ; l'aperçu d'un lien donne l'adresse avec ce jeton).
- `group_description` accompagne `group_name` partout où un groupe est montré à quelqu'un : invitations, aperçu d'un
  lien, « Partagé avec moi » (`groups[]`), personnes de Partage (`groups[]`).

## Migration (étape 2) : `services/cm_fusion.py` + `POST /api/cm/debug/fusion-migrate {dry_run: true}`
Jeton de service. Simulation par défaut, rapport détaillé, idempotente (relancer ne fait rien de plus). Pour chaque
équipe qui a des données cm :
1. Toutes les lignes cm de l'équipe passent au propriétaire : `organization_id = NULL`, `owner_user_id =
   organizations.owner_user_id`, pour toutes les tables à contrainte `_tenant_check` et les tables plateformes
   (instagram_accounts, threads_accounts, facebook_pages, tiktok_accounts, youtube_accounts, tiktok_posts,
   youtube_posts, cm_posts, cm_groups, cm_sources, cm_drive_links, cm_keyword_rules, cm_proposals, cm_comments…).
2. Doublons chez le propriétaire (même compte de plateforme déjà présent dans son tiroir, même dossier de
   bibliothèque, même lien Drive) : garder la ligne de l'équipe (c'est elle qui porte l'historique), rattacher ce
   qui pointait vers l'autre (cibles, groupes, mots-clés, `archive.link_id`), puis supprimer le doublon. Respecter
   les index uniques (ex. `uq_youtube_accounts_user_channel`).
3. Membres de l'équipe (hors propriétaire) : chaque `CmMemberRole` limité à des groupes → un `CmGroupShare` accepté
   par groupe (s'il n'existe pas), avec le rôle de la ligne ; un membre sans limite → un partage accepté de chaque
   groupe du propriétaire (rôle de son Membership : admin → admin, sinon editor) ; `account_keys` → groupe visible
   « Accès de <e-mail> » contenant ces comptes, partagé. Puis suppression des `CmMemberRole` de l'équipe et des
   Memberships non propriétaires **si l'équipe n'a aucun chatbot chapote.fr** (sinon les garder, c'est chapote.fr).
4. L'équipe elle-même reste (chapote.fr), vide côté cm.
5. Rapport : lignes déplacées par table, doublons fusionnés, partages créés, memberships retirés, et **comparaison
   des accès** pour chaque personne concernée (propriétaire et membres) : comptes visibles et rôle par compte avant
   (ancien calcul) et après (nouveau calcul projeté) ; toute perte ou tout gain d'accès est listé. On n'applique pas
   s'il y a une perte non expliquée.
Mise en œuvre (services/cm_fusion.py, tests `api/tests/test_cm_fusion.py`) : une seule transaction ; la simulation
fait tout puis annule, l'application valide seulement sans bloquant (sinon 409 `fusion_refused`, rien d'écrit) ;
`org_ids` limite aux équipes données. Choix faits là où la liste ci-dessus ne disait pas tout :
- ancien calcul = `cm_access._all_tenants` avant (chemin des équipes), nouveau = le même après, sur les données migrées
  (comptes actifs, rôle et droit des mots-clés par compte) ; seule perte expliquée : un doublon fusionné (comparé sous
  l'id gardé). Contrôles bloquants aussi : ligne restée dans une équipe, nombre de lignes inattendu (publications,
  cibles, comptes, groupes, dossiers, vidéos, Drive…) ;
- doublon : même identifiant de plateforme (Instagram « routine » : même pseudo, sans identifiant), même `folder_id`,
  même compte Google ET même dossier d'archives ; la ligne gardée déconnectée ou retirée reprend la connexion de son
  double actif (dossier d'archives remis dans la bibliothèque) ; lignes rattachées (cibles, chiffres, vidéos,
  groupes, commentaires, mots-clés, droits IA, transferts, reprises, publications chapote.fr, clés « plateforme:id »
  des mots-clés, propositions, Drive, notifications, consentement IA) ; à index unique, la ligne de l'équipe gagne ;
- membre sans limite : rôle de sa ligne cm (« Peut publier » sans ligne, Admin pour un administrateur de l'équipe),
  mots-clés permis en « Peut publier » (il les avait), plus un groupe « Autres comptes » si des comptes n'étaient dans
  aucun groupe ; membre limité : partage des seuls groupes de sa liste qui n'avaient pas de partage accepté, au rôle
  plafonné, sans mots-clés ; ligne cm sans adhésion (invitation en attente) → invitations (pending) aux mêmes groupes ;
- `cm_transfers` / `cm_account_requests` : `from_*` → propriétaire ; `dest_organization_id` → null (le compte repris
  arrive chez la personne qui le reprend) ; `cm_google_identities.organization_id` → null ; Drive de l'équipe remis
  en tête de l'ordre de remplissage ; partages d'un groupe avec son propriétaire supprimés. Rôles cm et adhésions
  retirés seulement si l'équipe avait des données cm et n'a aucun chatbot.
- relecture du 01/12 (choix tranchés) :
  - équipes traitées d'office : celles qui ont des données PROPRES à cm (Instagram, Threads, Facebook, publications
    cm, groupes, dossiers, Drive, mots-clés, commentaires, propositions, rôles cm…). Une équipe qui n'a que des comptes
    ou publications TikTok / YouTube peut être une équipe de l'Espace client chapote.fr : signalée dans « a_verifier »,
    migrée seulement si `org_ids` la donne, et alors ses adhésions sont gardées ;
  - équipe migrée marquée (`cm_migrated_teams`) : son `org_id` désigne toujours le tiroir de son propriétaire, même si
    une ligne y réapparaît, pour cm (`_tenant`, `home_org`, `/spaces`, `scope=org:N`) comme pour les modules TikTok /
    YouTube de chapote.fr (`teams=True` : le tiroir du propriétaire ; un membre y voit ses groupes partagés, une liste
    vide sans groupe ; une connexion y arrive chez le propriétaire). Le rapport l'annonce dans « changements_voulus »
    avec le nombre de comptes et publications TikTok / YouTube. Relancer la migration reprend une équipe migrée où une
    ligne a réapparu (sans reconvertir ses membres) ;
  - ligne cm sans adhésion : invitation seulement s'il existe une Invitation chapote.fr en attente pour cette adresse
    (sinon personne retirée de l'équipe : rien n'est créé, signalé) ; partage accepté d'un groupe de l'équipe par une
    personne qui n'en est plus membre : supprimé ; un accès ouvert à une personne qui n'en avait aucun bloque ;
  - tables touchées verrouillées en écriture pendant la transaction (attente 15 s au plus, sinon refus
    `tables_occupees`, y compris quand la ligne d'une équipe est verrouillée par une modification sur chapote.fr) ;
  - une équipe de l'Espace client chapote.fr migrée par `org_ids` : l'accès « avant » de ses membres est lu par son
    ancien chemin (ils y voyaient ses comptes TikTok / YouTube), même si cm ne la compte pas comme équipe avec données cm ; publications archivées sans `archive.link_id` rattachées d'abord au premier Drive de leur
    espace d'origine ; Drive en double : conservation la plus prudente, plus grand quota, attributions réunies, écart
    signalé ; clés « plateforme:id » de la recette des dossiers (`cm_sources.recipe`) rattachées ; doublons en chaîne
    suivis jusqu'au compte finalement gardé.

Production au 01/12 : équipes 3 (Nathan, membre « Play Review » limité au groupe Neuron, partage accepté) et 4
(personne 16, Nathan admin du groupe « Review account », partage accepté ; la personne 16 a 1 Instagram déconnecté en
perso, à vérifier contre le doublon). Nathan a en perso un lien Drive et une source « cm.chapote.fr » en double de
ceux de l'équipe 3.

## Interfaces (étape 4)
- Les identifiants de tiroir négatifs passent partout (vérifier les `Number(x) || null`, `/^\d+$/`, `> 0`).
- Plus de logique d'« espace » : `shared/cm-core/socle/spaces.ts` (mon tiroir = `null`), libellés « Comptes de <nom> » pour
  un tiroir partagé.
- Groupes : photo (affichée partout où un groupe apparaît : sélecteur « Afficher », Partage, Comptes), titre,
  description, modifiables (photo : envoyer une image ou revenir à celle du premier compte).
- Partage = membres des groupes ; plus de choix « compte seul » (on choisit des groupes, ou on crée un groupe).
- Traductions anglaises complètes (site et app), tests, typage, build ; module commun modifié dans
  `shared/cm-core/` puis `node shared/sync.mjs`.
- **Transition (avant la migration)** : tant que mon tiroir n'a aucun compte et qu'UNE équipe dont je suis
  propriétaire en a, les interfaces la prennent pour « mon tiroir » (`homeSpace` / `homeDrawer` de
  `shared/cm-core/socle/spaces.ts`) : nouveau compte connecté, compte transféré ou repris, Drive (Stockage, bannière,
  `driveAlert`), Bibliothèque et adresses Google. Sinon un compte arriverait seul dans le perso vide avec un autre
  Drive (bug Threads du 30/11). Après la migration, cette règle rendait toujours mon tiroir : retirée au ménage du
  01/12/2026 (`myDrawer`).
- Photo d'un groupe : la photo envoyée, sinon la photo ACTUELLE du premier compte, sinon une ancienne adresse gardée
  par le serveur (il n'en écrit plus) ; une image qui ne charge pas laisse place à la suivante (`groupPhotos`). Une
  invitation en attente et l'aperçu d'un lien demandent la photo envoyée (l'API la leur sert : `known`) ; un groupe
  que je ne vois pas autrement montre ses initiales, sans requête vouée au 404. L'éditeur de groupe n'envoie que
  « garder » ou « revenir à la photo du compte » (`groupPatch` : `photo` = 'keep' | 'reset') ; une autre photo
  s'envoie comme image.

## Routines (étape 5) et ménage (étape 6) — faits le 01/12/2026
- claude-cloud : `org_id` retiré de `comptes/*/compte.json` (`diffusion.org_id`) et `scripts/chapote_cm.py` ne
  l'envoie plus quand il est absent (l'API traduit toujours `org_id=3`).
- Ménage (**fait le 01/12/2026**, migration appliquée le même jour) : routes de transition `/api/cm/debug/sources`,
  `move-account`, `fusion-inventory`, `delete-empty-team`, `restore-source`, `fusion-migrate` retirées, avec
  `services/cm_fusion.py` ; `ensure_shareable`, `recompute_member`, `team_has_cm_data`, `adopt_orphan_links` et le
  chemin « équipe avec données cm » retirés de `_tenant`, `home_org`, `_all_tenants`, `resolve_scope`, `/spaces`,
  Partage (`cm_sharing` : plus d'`other_access` ni de `full_access`), `cm_launch.invited` et `enrich` (plus aucune
  lecture de `cm_member_roles` : table gardée, vide) ; routes `/api/cm/team…` supprimées (création, invitations,
  rôles, retrait, vue d'équipe), ainsi que `PATCH /google-identities/{id}` (une adresse Google relie toujours à mon
  tiroir) et le transfert direct « vers un de mes espaces » (`to_perso` / `to_org_id` : changer de propriétaire se
  fait vers une personne, qui accepte). Un filtre `group_id` sur un groupe du tiroir qui ne m'est pas partagé répond
  404 (comme `GET /groups`, qui ne le montre pas). Côté interfaces : `homeSpace` / `homeDrawer` / `ownDrawer` retirés de `shared/cm-core/socle/spaces.ts`
  (`myDrawer`). Gardés exprès : `org_id` > 0 accepté et traduit pour toujours (cm.json commités) par
  `cm_access.org_drawer_owner` (`cm_migrated_teams.owner_user_id`, sinon `organizations.owner_user_id`) ; le chemin
  d'équipe des modules TikTok / YouTube de l'Espace client chapote.fr (`teams=True`) ; les lignes TikTok / YouTube
  d'une équipe chapote.fr vues par ses membres (`_tenant_of`). Les colonnes `organization_id` des tables cm restent
  (vides) : les supprimer touche aussi des tables partagées avec chapote.fr ; décision reportée.
