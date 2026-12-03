# Module partagé du site (cm/) et de l'app (mobile/)

`shared/cm-core/` est la **seule source** des règles communes à cm.chapote.fr et à l'app Chapote CM :

- `types.ts` : plateformes, couleurs de groupe, états d'un compte, du Drive et d'une cible, rôle (`CmRole`), état d'un
  commentaire, durée de garde du Drive, droits d'auteur (`Rights`) ;
- `accounts.ts` : liste des comptes (états affichés `stateOf`, utilisés aussi par l'écran Stats de l'app, tri,
  filtres, sections, outils de liste selon le nombre `listTools` → `{ chips, search, sections }` (6 / 15 / 50) pour
  toutes les listes, sélection en lot, groupes, bouton « Ajouter à un groupe » `canAddToGroup`) ; la clé d'un compte
  « plateforme:id » (`accountKey`, `parseAccountKey`) est dans `account-key.ts`, réexportée par accounts.ts (le
  sélecteur de comptes du site, chargé sur toutes les pages, n'importe que ce petit module) ; `accounts.test.ts` réunit les cas des deux projets, qui ne testent
  plus que leurs fonctions propres (site : `connectChoices`, `chipPlatforms` ; app : `akey`, `CONNECT_HINT`,
  `accountKind`, `claimToken`, `groupsOf`…) ;
- `spaces.ts` : espace affiché par défaut, espace de mes comptes, Drive à montrer et à signaler ;
- `api-base.ts` : socle des appels à l'API. `ApiError` (une seule classe par projet : `cm/src/api.ts` et
  `mobile/src/lib/http.ts` la réexportent, les écrans font des `instanceof`), `apiErrorOf(status, corps, t)` (message
  du serveur, sinon repli traduit : champ invalide, réseau, 429, 5xx, « Erreur N »), `Page`, `CallInit` et
  `Transport` (forme de `call` / `callPage`, vérifiée à la compilation dans chaque projet), `jsonInit` (le corps JSON
  du seul `send` de chaque projet), périmètre (`Scope` : vue combinée `scope` du site ou `sel` de l'app, `ScopeArg`,
  `ALL`, `scopeQuery`), `Order`, `ListOpts`, en-têtes (`LANG_HEADER`, `APP_HEADER`, `APP_ID`, `apiHeaders`). Le fetch,
  le cookie ou le jeton, le renouvellement après 401, `cm-access` et la session perdue restent dans chaque projet ;
- `api-paths.ts` : adresses de l'API partagées (chaque projet garde son client HTTP : cookies / jeton) : comptes,
  Drive, médias d'une publication et de la bibliothèque (`postThumbnailPath`, `postVideoPath`, `assetStreamPath`),
  adresse absolue et tiroir (`absoluteUrl`, `withOrg`, `mediaUrl` : l'app ajoute `org_id`, le site non), envois
  (`partPath`, `coverPath`, `groupAvatarPath`) ;
- `api-planning.ts`, `api-stats.ts`, `api-accounts.ts`, `api-groups.ts`, `api-library.ts`, `api-drive.ts`,
  `api-assistant.ts` : **types et appels de l'API par domaine** (publications et calendrier ; vue d'ensemble, vidéos,
  statistiques, fiche vidéo ; comptes, connexion, transferts, demandes de reprise, « Supprimer les données »,
  droits par compte (`AccountCapability`) ; groupes (`ManagedGroup`) ; bibliothèque, recettes, brouillons de
  l'assistant ; Drive et stockages (`StorageItem`) ; accord IA et `ASSISTANT_TOKEN_PATH`). Chacun donne une fabrique
  `xxxCalls(t: Transport)` ; chaque projet la branche sur son transport (`export const { … } = planningCalls(…)` dans
  `cm/src/api.ts` et `mobile/src/lib/api.ts`, mêmes noms qu'avant : les écrans ne changent pas leurs imports). Les
  tests `api-*.test.ts` vérifient chemins, méthodes et corps exacts avec un transport factice. Une fabrique rend un
  objet dont Vite garde toutes les fonctions dans le fichier qui la branche : un domaine servi par plusieurs fichiers
  est coupé par fichier d'arrivée (`accountsCalls` / `accountAdminCalls` pour les demandes de reprise et
  « Supprimer les données » ; `authCalls` / `securityCalls` pour appareils, application d'authentification, codes et
  clés d'accès ; `invitationCalls` / `groupShareCalls` / `sharingCalls` pour le partage), sinon les pages rares
  remontent dans le chunk principal du site. Restent dans chaque
  projet ce qui dépend de la plateforme : `FormData`, `Blob`, fichiers d'Expo, `keepalive`, navigateur d'autorisation
  (`openAuthorize`), appels sans session, lecture du jeton de l'assistant (fetch direct, 204 = mode public),
  connexion des Pages Facebook, entonnoir et import TikTok (site), photo de groupe ;
- `api-sharing.ts`, `api-inbox.ts`, `api-auth.ts`, `api-notifications.ts`, `api-launch.ts`, `api-app.ts` : même
  principe pour le partage (personnes, groupes partagés `GroupShare`, liens d'invitation, invitations reçues, nom
  affiché), la boîte de réception (commentaires, mots-clés, références, messages privés ; `?platform=` omis pour
  Instagram, `dmQuery`), le compte et la sécurité (`Me`, `isChallenge`, chemins et corps de connexion
  `LOGIN_PATH`… `codeLoginPath`/`codeLoginBody`, suppression du compte `DELETE_ACCOUNT_PATH` / `deleteAccount`,
  appareils, application d'authentification, clés d'accès, identité ;
  les chemins `/api/auth/…` gardent leur texte exact pour l'aiguillage de l'app, `route-logic.ts`), les
  notifications (`notifSettingsRequest` : `?endpoint=` du navigateur ou en-tête `X-Chapote-Device` de l'app), le
  lancement (`LAUNCH_STATUS_PATH`, formulaire bêta ; `launchCalls(t, lang)`) et l'application (configuration,
  tiroirs, légal, nouveautés du site ou de l'app, avis `sendGeneralFeedback` / `sendAbandonFeedback`, profil). Restent
  dans chaque projet : WebAuthn et Web Push (site), connexion par le navigateur intégré, jeton d'appareil, empreinte
  et appels sans session (app) ;
- `comments.ts` : **logique des commentaires** (regroupement par vidéo `byVideo`, `applyChanges`, carte complétée
  après une action `keepListFields`, `personalize`, statut traité `STATUS_LABEL` / `statusDone` (« Traité » pour
  `ignored` partout), ce qu'une carte permet `commentRules`, badge « Traité MCP » `agentBadge`, règles de mots-clés :
  limites `KEYWORD_*`, `parseWords`, `cleanVariants`, `ruleName`, `ruleWebOnly`). Les libellés et l'ordre des actions
  restent à chaque écran (le site montre tout, l'app une action principale et un menu « … ») ;
- `planning-calendar.ts` : **logique du calendrier du planning** (états et pastilles, titre court, filtres des
  plateformes, filtre d'état à choix multiple `failed` / `inapp` / `done` / `planned` et anciennes valeurs relues
  (`action` de l'app, `app` du site), regroupement des cartes et versions d'essai, publication et groupe d'une
  carte, jours, résumé de la période, recherche) ; `planning-actions.ts` : menu d'actions d'une carte (actions,
  confirmations, étapes et leurs appels `execWith(api)`, droits `rightsOf` (rôle inconnu = admin, le serveur
  revérifie), `hasMoreThanOpen`, marque de nature `kindBadge`, messages). L'affichage (icônes, `cardKey`, textes de
  ligne de l'app) reste dans chaque projet ;
- `stats.ts` : **écran Stats** (phrase de résumé, évolutions, gains par réseau, parts `shareOf` (0-1) et `sharePct`
  (0-100 arrondi), meilleurs moments, « À retenir » et sa destination `insightTarget` (chaque projet en fait son
  adresse), détail par groupe ou par compte), pas des graduations `niceStep` et totaux des vidéos `sumField`,
  `interactions`, `engagement`. Les courbes elles-mêmes restent à chaque projet (app : aires empilées `chartModel` ;
  site : lignes, valeurs négatives, `ViewsChart`) ;
- `waitlist.ts` : **liste d'attente** (prénom du ticket `nameFromEmail` / `waitlistFirstName`, `greetName`, choix
  du questionnaire `BETA_ROLES` / `BETA_ACCOUNTS` / `BETA_PRICES`, pseudos des réseaux `validHandle` (même règle que
  l'API, vérifiée avant l'envoi par le site ET l'app) et `handleError`). Le déroulé écran par écran du site
  (`pages/waitlist-wizard.ts`, chrono) reste au site ;
- `notif-settings.ts` : **réglages des notifications** (rubriques `byCategory`, mode important `importantOf`, comptes
  coupés `offCount` / `toggleOff`, compte de l'adresse `normalizeAccountKey` (chaîne, à ne pas confondre avec
  `parseAccountKey` de account-key.ts qui rend un objet), filtres, sections par groupe ; outils de la liste : ceux de
  `listTools`, accounts.ts) ;
- `sharing.ts` : **partage** (niveaux `ROLES` / `ROLE_NAME`, `RESERVED`, `STATUS_NAME`, comptes partageables et
  ajoutables, filtres, sections par groupe, personnes, paramètres de /partage `readParams` / `views`, retour sur un
  groupe après une connexion `groupReturn`). Le drapeau de ce retour (sessionStorage : `markGroupConnect`,
  `takeGroupConnect`) reste au site, `cm/src/components/groups-logic.ts` ;
- `reconnect.ts` : **reconnexion en lot** (file, avancement, retours, relecture `syncQueue`, lecture de la file
  gardée `parseQueue`). Le stockage reste à chaque projet : `cm/src/pages/reconnect-store.ts` (sessionStorage) et
  `mobile/src/features/accounts/reconnect-store.ts` (AsyncStorage) ;
- `security.ts` : **sécurité** (origine d'une connexion `appLabel`, `shownCount`, `recoveryFirst`, re-vérification
  `needsStepUp`, code tapé `totpCode` / `codeReady`) ; `base64url.ts` : `bytesToB64url` / `b64urlToBytes` /
  `b64urlToBytesStrict` sans btoa ni atob, absents sous Hermes (réexportés par security.ts ; Web Push du site
  l'importe seul, dans le chunk principal). Restent au site `isAuthFlow` (`securite-logic.ts`) et WebAuthn (`webauthn.ts`), à l'app
  `baseFor` / `CM_AUTH` (`route-logic.ts`) ;
- `upload-plan.ts` : envoi par morceaux (`partPlan` : même règle que le serveur, le dernier morceau plus court)
  et `COVER_MAX_BYTES` (8 Mo, vérifié avant l'envoi par l'app). L'envoi lui-même et ses reprises
  (3 sur le site, 4 dans l'app avec le 401) restent dans chaque projet ;
- `rights.ts` : droits d'auteur (`RIGHTS_LABEL`, `RIGHTS_WARNING`, `isRisky`) ;
- `account-deletion.ts` : **« Supprimer mon compte »** (règle 5.1.1(v) de l'App Store : suppression lancée dans le
  site ou l'app par `DELETE /api/auth/me`, revérification : mot de passe `deletionNeedsPassword`, sinon connexion de
  moins de 15 minutes pour Google ou Apple `deletionSsoHint` ; avertissement, message de fin, délai `DELETION_DAYS`,
  adresse `PRIVACY_EMAIL`, repli par e-mail seulement si le serveur ne sait pas supprimer ou ne répond pas
  `deletionFallsBackToEmail` / `deletionRequest` / `deletionFallback`). Le formulaire et la déconnexion restent à
  chaque écran ;
- `flags.ts` : **étiquettes des commentaires** (docs/CM_FLAGS.md : mode de réponse le plus strict, libellés système
  traduits `systemLabel`, texte d'une puce, puces à confirmer d'une IA, touches 1-9 de la vue « Trier », plan
  d'enregistrement `flagSavePlan`, couleurs `FLAG_PALETTE` / `flagTone`) ;
- `references.ts` : **références et réponses par mot-clé** ({pseudo}, {url_music}… : clés citées, insertion au
  curseur, contrôle d'une clé et d'une valeur comme le serveur, état d'une règle de mot-clé `keywordState`, « Traité
  MCP » `AgentAction` / `CommentAgent` / `agentActionLabel`) ;
- `library.ts` : **bibliothèque** (pastille d'une carte vidéo `assetBadge`, ligne d'un dossier Drive `sourceLine`,
  tris `ASSET_SORTS` / `assetNaturalOrder`) ; le reste de la logique de l'app (recette, brouillons) reste dans
  `mobile/src/features/library/logic.ts` ;
- **Nouvelle publication** (Composer du site, `cm/src/pages/Composer.tsx`, et écran `mobile/src/app/new.tsx` de l'app ;
  même registre pour les parcours et Proto Cut) : `compose-kinds.ts` (natures vidéo / image / texte / carrousel :
  qui accepte quoi d'après `/config.post_kinds`, sinon le registre, natures proposées `offeredKinds` (comptes qui
  peuvent publier), phrase « Pas de « X » sur Y » `kindProblem`, limites d'image et de carrousel, problèmes de fichier
  `mediaProblems` / `mediaProblemText`, sujet et lien Threads, format Facebook) ; `composer.ts` (**règles par
  plateforme** `COMPOSER_RULES` / `composerRules(p)` : réglages de départ, options lues `optionsFromApi` et envoyées
  `optionsToApi` (une seule forme des options par réseau, champs du site), réglages communs de l'étape 1 (enfants,
  IA), réglages à faire à la main, problèmes et récapitulatif ; règles TikTok des panneaux `tiktokPatch`,
  `tiktokPrivacyAllowed`, `tiktokBadge`, `tiktokBranded`, `TIKTOK_INTERACTIONS` ; listes YouTube, Threads, Facebook ;
  `trialMax` ; `COMPOSER_TEXTS`) ; `compose-flow.ts` (problèmes rangés par étape `stepProblems`, problèmes et
  récapitulatif d'un compte, étape des réglages `needSettings`, espace des comptes `postOrg`, compte indisponible,
  corps de `POST /api/cm/posts` `buildBody` / `buildTarget`, réglages de départ, brouillon de l'assistant
  `commonFromProposal` / `applyProposalOptions`, comptes d'un groupe) ; `compose-dates.ts` (cases de date, créneaux de
  15 minutes, règles d'heure `slotIssue` (app) et `leadIssue` (site, 14 minutes), légende, titre tiré du fichier,
  publications voisines). Les problèmes d'heure et de limite d'âge sortent en codes (`FlowIssue`) que chaque projet
  dit avec ses mots (`say`) ; tout le reste est déjà traduit par le `t` reçu. Restent dans chaque projet : les panneaux
  d'options (`cm/src/composer/*.tsx`, `mobile/src/features/planning/Panels.tsx` et `lib/platforms-ui.tsx`), l'envoi
  des versions d'essai Instagram (fichiers du navigateur ou du téléphone : `TrialVersion`), l'heure proposée au départ
  (site : dans l'heure, au quart d'heure ; app : premier créneau), les mots des problèmes en codes, les noms de
  fichiers de l'app, et la carte « Public, droits et IA » (le site la montre pour toutes les natures, l'app pour une
  vidéo : les droits n'y partent que pour une vidéo). Tests : `compose-kinds.test.ts`, `composer.test.ts` (un corps
  envoyé par divergence réglée), `compose-flow.test.ts`, `compose-dates.test.ts` ;
- `platforms.ts` : registre des plateformes (ordre, routes, capacités, liens), `PLATFORM_LABEL`, `META_PLATFORMS`,
  `POST_KINDS` ; `groups.ts` : règles des groupes, `GROUP_COLORS` et leurs noms `COLOR_LABEL` ;
- `sso.ts` : connexion par un fournisseur (Google, Apple) : contrat de « Se connecter avec Apple » (nonce, nom de la
  1re autorisation, code d'autorisation envoyé pour la révocation à la suppression du compte, annulation, boutons à
  montrer : sur le site d'après /api/cm/public-config, dans l'app iOS dès que l'identifiant d'app est
  `APPLE_APP_BUNDLE_ID` `appleAppEnabled`), nom du fournisseur `SSO_NAME`, comptes sans mot de passe ;
- `i18n.ts` : moteur de traduction (recherche dans le dictionnaire, modèles {nom} essayés du plus précis au moins
  précis, jamais dans l'ordre du dictionnaire, langue d'un tag, locale) et le seul type `Translate` du module ; chaque projet garde la détection de la langue (navigateur / téléphone) et son état ;
- `text.ts` : recherche sans accents (`fold`), règles d'e-mail large et stricte ;
- `dates.ts` : jours en heure locale (clé AAAA-MM-JJ, semaine, champ datetime-local), temps d'une image (m:ss.cc) ;
- `format.ts` : nombres, dates, durées, tailles, pourcentages, « il y a », fin de maintenance (`makeFormat({ locale, t })`,
  dont `cm/src/format.ts` et `mobile/src/lib/format.ts` ne sont que des façades) et libellés de statut ;
- `i18n-en.ts` (`EN_SHARED`) et ses parties `i18n-en-<domaine>.ts` (commun, publication, planning, bibliotheque,
  comptes, commentaires, stats, reglages, lancement, notifications) : le **dictionnaire anglais commun**, tous les
  textes affichés à la fois par le site et par l'app, une seule traduction. Chaque projet le place sous son
  dictionnaire propre (`{ ...EN_SHARED, ...propres }` dans `cm/src/i18n/index.ts` et `mobile/src/lib/i18n.ts`) ;
  une clé n'est que dans un fichier commun, et un dictionnaire propre ne la répète pas. Un texte qui devient commun
  (affiché des deux côtés, ou passé à t par un fichier de ce module) va ici et quitte les dictionnaires propres ;
  une traduction propre différente reste possible si sa ligne le déclare : `// propre : <raison>`.
  `i18n-en.test.ts` vérifie que les textes du module (PLANNING_TEXTS, AGENT_ACTION_LABEL, COMPOSER_TEXTS, DATE_PART_LABEL, `unavailable`, stats.ts,
  account-deletion.ts, format.ts, STATUS, METRIC_LABEL, replis d'api-base.ts, RIGHTS_*, STATUS_LABEL, choix de la liste
  d'attente, niveaux et statuts du partage, couleurs de groupe `COLOR_LABEL`, `appLabel`, états d'un compte) y sont et qu'aucune clé n'est dans deux fichiers communs ;
- `i18n-check.ts` : cœur de `npm run i18n:check` des deux projets (clés manquantes, t avec ${…} ; clés en double dans
  les dictionnaires propres ou dans le commun ; clé propre qui répète la commune ou la surcharge sans
  `// propre : <raison>` ; t d'un fichier de `src/core/` absent du dictionnaire commun ; côté app, chaque
  dictionnaire de `src/i18n/en/` importé par `lib/i18n.ts`, et `...EN_SHARED` étalé dans EN ; dans le dépôt
  complet (code des deux projets visible), clé commune citée ni par le site ni par l'app `unusedSharedKeys`, sauf
  `// serveur : <raison>`) ; les scripts `scripts/i18n-check.mjs` ne lisent que les fichiers.
  `projectKeys` donne aux tests toutes les clés d'un projet (propre + commun, lecture des fichiers passée par le test).

Chaque projet se construit seul (l'image Docker du site ne voit que `cm/`) : on modifie `shared/cm-core/`, puis
`node shared/sync.mjs` recopie les fichiers dans `cm/src/core/` et `mobile/src/core/` (copies marquées « ne pas
modifier »). La CI (`cm-web`, `mobile`) lance `node shared/sync.mjs --check` et refuse une copie pas à jour ; les
tests `*.test.ts` du module tournent dans les deux projets.
