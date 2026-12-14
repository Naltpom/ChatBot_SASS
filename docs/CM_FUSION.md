# cm : une personne = un seul tiroir (plan, décidé le 01/12/2026)

## Pourquoi
cm range aujourd'hui les comptes dans des « espaces » : les comptes perso d'une personne, ou une équipe
(`organizations`, la même table que chapote.fr). Le premier partage d'un groupe crée une équipe en coulisse et y
déménage tout. Résultat : un perso vide qui garde des choses (le Drive le 30/11), des écrans qui regardent le
mauvais espace, des comptes connectés au mauvais endroit (Threads le 30/11). L'interface ne parle déjà plus
d'espace ; le serveur doit suivre.

## Modèle cible (cm seulement ; chapote.fr garde ses équipes pour ses chatbots et sa facturation)
```
Personne ──1─N──> Compte réseau        propriétaire : son Drive reçoit les vidéos
Personne ──1─N──> Groupe               propriétaire du groupe
Groupe   ──N─N──> Compte réseau        un compte peut être dans plusieurs groupes (cm_group_accounts)
Personne ──N─N──> Groupe + rôle        membres du groupe : Admin / Peut publier / Lecture seule (cm_group_shares)
Personne ──1─N──> Stockage Drive       attribuable à un groupe ou à un compte
```
- **Partager = ajouter quelqu'un à un groupe.** Pas de partage compte par compte : pour partager un compte seul,
  on le met dans un groupe. Les groupes implicites « Accès de … » deviennent de vrais groupes visibles.
- **Plus d'accès « tous les comptes d'une équipe »** : un ancien membre sans limite devient membre de chacun des
  groupes du propriétaire (avec son rôle).
- **Groupe** : photo, titre et description ; par défaut la photo et le nom du premier compte ajouté, à valider et
  modifiables.
- La table `organizations` (et `memberships`) n'est plus lue par cm, sauf pour traduire un ancien `org_id` en son
  propriétaire ; les colonnes `organization_id` des tables cm restent vides (gardées, suppression reportée).

## Inventaire de la production avant la migration (01/12/2026, route `fusion-inventory`, retirée au ménage)
| Équipe | Propriétaire | Membres | Groupes | Comptes (actifs / déconnectés) | Publications cm | Hors cm |
|---|---|---|---|---|---|---|
| 3 « Espace de Nathan Provost » | Nathan | 2 (dont « Play Review » limité au groupe Neuron) | 5 | 16 / 2 | 229 | 95 TikTok, 2 YouTube |
| 4 « Comptes de Meta Review » | compte de revue Meta | 2 (dont Nathan, admin du groupe) | 1 | 1 / 2 | 42 | 0 |

Aucun chatbot chapote.fr dans ces équipes. Une seule personne a des comptes perso ET une équipe (la revue Meta :
1 Instagram déconnecté en perso).

## Étapes (une PR chacune, déployée et vérifiée avant la suivante)
1. **Droits par groupe, sans équipe** (`services/cm_access.py`) : ce que je vois = mes comptes + ceux des groupes
   dont je suis membre ; rôle par compte = le plus haut de mes groupes. Lu à côté de l'ancien calcul, comparé en
   production (journal des écarts), sans encore servir.
2. **Migration des données** (script avec simulation et rapport, sauvegarde avant) : tout ce qui appartient à une
   équipe dans cm passe à son propriétaire (comptes, publications TikTok / YouTube comprises, groupes, Drive, dossiers,
   mots-clés, commentaires, propositions) ; membres et rôles cm → membres des groupes ; groupes implicites
   → groupes visibles. Contrôles : chaque compte, publication et accès existe toujours, personne ne perd d'accès.
3. **Bascule** : l'API ne lit plus que le propriétaire et les groupes ; `org_id` accepté et ignoré (apps déjà
   installées) ; `/spaces` ne renvoie qu'un élément ; le premier partage ne crée plus d'équipe ; connexions toujours
   chez la personne.
4. **Interfaces** : site et app sans logique d'espace (`shared/cm-core/socle/spaces.ts` simplifié), groupes avec photo,
   titre et description, page Partage = membres des groupes.
5. **Routines claude-cloud** : `compte.json` → `diffusion.org_id` et `scripts/chapote_cm.py` sans équipe.
   **Fait le 01/12/2026.**
6. **Ménage** : routes de maintenance de la transition et chemin « équipe avec données cm » supprimés ; colonnes
   `organization_id` des tables cm gardées (vides, plus lues par cm ; leur suppression touche aussi des tables
   partagées avec chapote.fr : décision reportée). **Fait le 01/12/2026** (détail : CM_FUSION_SPEC.md, « Routines
   (étape 5) et ménage (étape 6) »).

**État au 01/12/2026** : étapes 1 à 6 faites ; migration appliquée en production le 01/12/2026 (équipes 3 et 4 dans
`cm_migrated_teams`, plus aucune équipe n'a de données cm). Un `org_id` > 0 reste accepté et traduit pour toujours en
le tiroir de son propriétaire (cm.json commités des routines).

## Risques
- Droits (étape 1) : le plus sensible ; d'où le calcul en double et la comparaison avant la bascule.
- chapote.fr partage les tables TikTok / YouTube : ses pages TikTok / YouTube lisent les comptes par équipe ; après la
  migration elles les verront chez la personne (Nathan est le seul concerné aujourd'hui). À vérifier à l'étape 3.
- Apps Android déjà installées : continuent d'envoyer `org_id` ; il est ignoré, rien ne casse.

## Carte du code
Tout ce que la fusion touche, fichier par fichier et étape par étape, avec les risques : [CM_FUSION_CARTE.md](CM_FUSION_CARTE.md)
(8 sous-systèmes, ~300 endroits, corrections et oublis relevés par un critique). Points saillants :
- **65 `require(tenant, …)` contre 14 `require_account`** : avec « un seul tiroir », le rôle sur son propre tiroir vaut
  admin ; chaque écriture qui touche des comptes partagés doit passer par `require_account` / `can_edit_account`,
  sinon un membre « Lecture seule » d'un groupe pourra écrire.
- **`Tenant.where()`** filtre aujourd'hui tout (groupes, publications, dossiers, propositions, comptes) avec UNE
  condition ; après la fusion, « ce que je vois » = mes lignes OU les comptes de mes groupes : décider la règle pour
  `CmPost` (par ses cibles), `CmGroup`, `CmSource`, `CmProposal`.
- **`_tenant_of`** (routers/tiktok.py) renvoie 404 pour un compte d'un autre propriétaire : à revoir pour les membres
  de groupe (ex. `/api/tiktok/accounts/{id}/creator-info`).
- **chapote.fr** utilise `/api/tiktok` et `/api/youtube` avec ses équipes (`app=chapote`) : ne pas casser ses pages.
- `fusion-inventory` ne compte que les comptes : vérifier aussi Drive, dossiers, groupes, propositions restés en perso.

## Contexte de la session du 30/11 au 01/12/2026 (à lire avant d'exécuter)
**Production** (lu avec le jeton de service ; personne 3 = Nathan, propriétaire de l'équipe 3) :
- Équipe 3 « Espace de Nathan Provost » : 16 comptes actifs (TikTok, YouTube, Instagram ×5, Threads @ghosthands.music
  id 1), 2 déconnectés gardés, 5 groupes (1 Ghost hands, 2 Kiwi, 3 Contes d'automne, 4 Neuron, 5 Naltpom ; chacun ses
  3 comptes, Threads dans Ghost hands), groupe Neuron partagé en Lecture seule avec « Play Review » ; Drive relié
  (lien id 7, dossier « cm.chapote.fr », ~1,4 Go) ; dossiers de bibliothèque des comptes (sources 2 à 5 = easy-neuron,
  ghost-hands, kiwi, contes) et dossier d'archives (source 7, retiré puis vérifié : rien n'en dépendait).
- Perso de Nathan : vide ; garde un lien Drive en double (sans usage) et la source 16 ; `/spaces` le dit « ok,
  not_needed ».
- Équipe 4 « Comptes de Meta Review » (propriétaire personne 16) : 1 Instagram @chapote.review, groupe « Review
  account » dont Nathan est admin ; la personne 16 a aussi 1 Instagram déconnecté en perso.
- Équipe 2 « Contes d'automne » : supprimée le 01/12 (vide).
- claude-cloud publie avec `org_id=3` (comptes/*/compte.json → diffusion.org_id) : ne pas casser pendant la transition.

**Déjà en place (PR #325 à #334)** : comptes déconnectés gardés (statuts connected / update_permissions / expired /
disconnected), « Supprimer les données » (code e-mail, copie masquée 365 j dans `cm_erased_data`, RGPD dans
Administration → RGPD), reconnexion automatique chez le propriétaire, Drive qui suit les comptes au premier partage
et réparation `adopt_orphan_links`, nouveau compte rangé avec les autres (`cm_access.home_org`), dossier d'archives
non retirable de la bibliothèque, module partagé `shared/cm-core` (recopié par `node shared/sync.mjs`, vérifié en
CI), clés du navigateur `.v2` sur le site. Routes de maintenance de la transition (`/api/cm/debug/sources`,
`move-account`, `fusion-inventory`, `delete-empty-team`, `restore-source`, `fusion-migrate`) retirées au ménage du
01/12/2026 ; gardées : `events`, `instagram-accounts`, `instagram-reattach`.

**Travailler sur ce dépôt depuis une session cloud** :
- Tests API : Python 3.11 (`python3.11 -m venv`, `pip install -r api/requirements.txt pytest pytest-asyncio` ;
  Python 3.13 casse les versions figées), Postgres 16 + `postgresql-16-pgvector` en local (`service postgresql start`,
  rôle `chatbot`/`chatbot_secret` superuser, base `chatbot_saas`), variables de la CI (`DATABASE_URL`,
  `REQUIRE_REAL_DB=1`, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, `UPLOAD_DIR`, `MOCK_AI`, `MOCK_BILLING`, `ENV=dev`) ; après
  une migration venue de master : `DROP DATABASE chatbot_saas_test` (le harness recrée le schéma). Postgres s'arrête
  quand le conteneur se met en veille : le relancer.
- Site : `cd cm && npm ci && npx tsc --noEmit -p . && npm test && node scripts/i18n-check.mjs && npm run build`.
  App : `cd mobile && npm ci && npx tsc --noEmit && npm test && node scripts/i18n-check.mjs`. Toute règle commune va
  dans `shared/cm-core/` puis `node shared/sync.mjs`.
- Vérifier le site avec les vraies données en lecture seule : `npx vite --port 3003` dans cm/, puis Playwright qui
  relaie `/api/cm/*` en GET vers https://cm.chapote.fr avec `Authorization: Bearer $CM_SERVICE_TOKEN`, bouche
  `/api/auth/me`, `/api/auth/2fa/status`, `/api/cm/launch/me`, `/api/cm/mobile/identity`, `/api/cm/legal/pending`,
  `/api/cm/changelog/unseen`, et refuse toute requête non GET.
- Livraison : PR vers master (`gh api repos/Naltpom/ChatBot_SASS/pulls`), fusion (`…/pulls/N/merge`), déploiement
  (`gh api -X POST repos/Naltpom/ChatBot_SASS/actions/workflows/deploy.yml/dispatches -f ref=master`), puis CI du commit
  de fusion. Les écritures en production et les fusions demandent l'accord explicite de Nathan dans la conversation.
- App Android : mise à jour à distance `EXPO_TOKEN=<factice> npx eas-cli@latest update --branch production
  --platform android --environment production` (version d'exécution 1.0.1 ; la 1.0.2 vit sur la branche
  `claude/eloquent-newton-nzsn76`, non fusionnée : ne pas publier pour elle).
- Règles des plateformes : chiffres et commentaires d'un compte déconnecté effacés dans l'heure (`cm_jobs`) ; ne
  jamais les recopier ailleurs.
