# cm.chapote.fr : deux interfaces, un socle commun (décision, règles et audit, 03/12/2026)

> Statut : **décidé le 03/12/2026, après l'essai : deux interfaces (le site `cm/` et l'app `mobile/`), et tout ce qui
> n'est pas de la vue en commun dans `shared/cm-core`** (piste B, §0). Les règles à suivre sont au §7, ce qu'il reste
> pour iOS au §8. L'audit chiffré (§1-2) et la comparaison des pistes (§3) sont gardés pour mémoire.

## 0. Décision de Nathan (03/12/2026, après l'essai)

- **Deux interfaces, pas une.**
  - Le **site** `cm/` (React + Vite) : web sur ordinateur et sur téléphone.
  - L'**app** `mobile/` (Expo / React Native) : **Android ET iOS, un seul code**.
- **Elles peuvent différer.** Une fonction peut exister sur le web seulement, et le web peut en faire plus. Refaire
  chaque écran à l'identique serait trop de travail et un trop grand retour en arrière.
- **Tout ce qui n'est pas de la vue est en commun dans `shared/cm-core`** : types et appels de l'API, logique pure
  (calculs, validations, formats, règles des plateformes) et traductions anglaises communes. C'est la piste B,
  **sans catalogue de composants miroir** : chaque interface dessine ses écrans à sa façon.
- **La PWA iOS du site est gardée** : cm.chapote.fr s'installe sur l'écran d'accueil d'un iPhone (manifest, icônes,
  meta Apple, Web Push d'une PWA installée à partir d'iOS 16.4).
- **« Se connecter avec Apple » est ajouté**, sur le site et dans l'app iOS (`POST /api/auth/apple`).
- **Supprimer son compte se fait dans l'app** (et sur le site) : `DELETE /api/auth/me`, avec revérification. L'e-mail
  n'est plus qu'un repli.
- **L'essai « v2 » (l'app Expo servie sur le web) est abandonné** (§0 bis). On n'ajoute aucune variante `.web` à l'app.

## 0 bis. Essai v2 (Expo web) : abandonné

L'app exportée pour le web pesait 843 Ko au premier chargement, contre 250 Ko pour le site, et s'affichait 3,5 s plus tard en 4G lente.
Il fallait en plus réécrire le transport, l'envoi, les dates et les notifications en variantes `.web`, sans Web Push ni clés d'accès, avec des retours OAuth qui arrivaient sur cm.chapote.fr.
Garder deux interfaces avec un socle commun coûte moins cher : les fichiers de l'essai et le service `cm-v2` ont été supprimés.

## 1. Le problème, chiffré (audit du 03/12/2026, avant la mise en commun)

Une modification se faisait deux fois (site `cm/` et app `mobile/`), bientôt trois avec iOS si rien ne changeait.

| Mesure | Valeur |
|---|---|
| Code | site `cm/src` ≈ 47 000 lignes, app `mobile/src` ≈ 25 000, commun (`shared/cm-core`) ≈ 2 400 |
| Commits de l'app qui touchent aussi le site | **24 sur 30 (80 %)**, du 29/11 au 03/12 |
| Clients API | 130 routes en commun (95 % de celles de l'app), 104 types en commun, déjà divergents (`Me`, `Stats.source`…) |
| Traductions | même moteur `t('texte FR')` recopié ; 1 486 clés en commun, dont **140 traduites autrement** ; 1 730 clés propres au site, 919 propres à l'app |
| Logique et tests recopiés | waitlist 100 %, notifications 98 %, groupes et partage 98 %, reconnexion 97 %, sécurité 90 % |
| Composer | deux registres parallèles (≈ 2 350 lignes côté site, ≈ 3 200 côté app) |
| Fonctions du site absentes de l'app | étiquettes, parcours d'inscription, assistant de la liste d'attente, stats par jour, YouTube Analytics, export TikTok, TOTP et clés d'accès, brouillons partagés |

Les écrans de l'app sont seulement *ressemblants* à ceux du site : par exemple, la courbe des vues est empilée dans l'app,
non empilée et avec un mode « par jour » sur le site.
**iOS n'ajoute pas de troisième code** : Expo construit Android et iOS à partir du même projet.
En revanche, iOS ajoute une troisième surface à tester et à faire valider par Apple.

Le site est déjà un seul code pour le téléphone et l'ordinateur :
- un seul `Layout` (barre d'onglets en bas sur téléphone, barre latérale sur ordinateur) ;
- une bascule en CSS à 1 024 px ;
- `useDesktop()` dans 4 écrans.

Le web mobile et le desktop ne sont donc pas le problème. Le problème, c'est l'app, qui réécrit chaque écran en React Native.
La décision du §0 accepte cette réécriture de la vue, et retire tout le reste du doublon (§4).

## 2. Méthode

1. **Audit** par 4 agents en lecture seule : architecture du site, architecture de l'app, matrice de duplication par
   fonctionnalité, options d'infrastructure.
2. **Conception** par 3 architectes indépendants, chacun sur une piste imposée.
3. **Critique** de chaque proposition par 3 relecteurs adversariaux : faisabilité technique dans le code, risque de
   migration, produit et stores.
4. **Contre-vérification** dans le code des 6 bugs de parité signalés (§10).
5. **Synthèse**, puis essai de la piste C (§0 bis), puis décision du §0.

## 3. Les trois pistes (pour mémoire)

| Piste | Note (audit) | Une modification d'écran à la fin | Effort estimé | Verdict |
|---|---|---|---|---|
| A. Le web est la source, l'app est une coque : `cm/` sert toutes les surfaces ; l'app = WebView Expo sur cm.chapote.fr + ponts natifs | 7/10 | 1 endroit (`cm/`), 1 à 3 fichiers, sans build ni OTA | ≈ 35-40 j-session | **Écartée (03/12)** : le ressenti natif de l'app prime, et une coque risque le refus d'Apple (règle 4.2) |
| **B. Deux rendus, un socle commun** : API, traductions et logique partagées ; vue écrite deux fois | 5/10 | 2-3 endroits pour une retouche d'interface, 4-5 pour une fonction | 45-60 j | **Retenue (03/12)**, sans catalogue de composants miroir : les deux interfaces ont le droit de différer, ce qui enlève le principal défaut noté par l'audit |
| C. App universelle Expo, servie aussi sur le web | 4,5/10 | 1 projet, mais variantes `*.desktop.tsx` (nouveau doublon) | 65-80 j | **Essayée en v2, abandonnée (03/12)** : trop lourde au premier chargement (§0 bis) |

**Pourquoi C est abandonnée.** Les relecteurs l'avaient vérifié dans le code, et l'essai l'a confirmé :
- premier chargement mesuré à ≈ 750 Ko gzip de JS (843 Ko transférés), contre ≈ 200-250 Ko pour le site ;
- `RefreshControl` (18 usages) n'existe pas dans react-native-web ;
- le desktop régresserait par rapport au CSS actuel, et ses variantes `*.desktop.tsx` recréent un doublon ;
- les parcours d'inscription et Proto Cut restent sur Vite et dépendent du Composer du site, qu'on ne peut donc pas supprimer.

**Pourquoi A est écartée.** Elle donnait « un seul endroit » pour un écran, mais :
- l'app aurait l'ergonomie du web mobile (pas de transitions natives), alors que Nathan veut garder le ressenti natif ;
- Apple refuse souvent un site emballé (règle 4.2, risque estimé à 30-50 % à la première soumission) ;
- déployer le site aurait été déployer l'app, et le pont natif ajoutait sa propre surface de sécurité.

**Pourquoi B.** L'audit lui reprochait de garder chaque vue en double « pour garantir l'identité visuelle ». Cette
identité n'est plus demandée : le site et l'app peuvent différer. Il reste ce qui coûte vraiment quand on le recopie
(types, appels, règles, textes), et c'est ce qui est mis en commun. Les garde-fous de B sont gardés : un module
commun versionné dans le dépôt, des règles écrites (§7) et des contrôles en CI.

## 4. Ce qui est commun : `shared/cm-core`

`shared/cm-core/*.ts` est la **seule source** du code commun. `node shared/sync.mjs` le recopie dans `cm/src/core/` et
`mobile/src/core/` (fichiers à plat, tests compris ; chaque projet se construit seul). Le détail de chaque fichier est
dans `shared/README.md`. Liste lue dans le dossier le 03/12/2026 : 58 modules, chacun avec son test ou presque.

| Domaine | Modules | Ce qu'ils contiennent |
|---|---|---|
| Socle | `types.ts`, `platforms.ts`, `groups.ts`, `spaces.ts`, `rights.ts` | types de base (plateforme, rôle, états), registre des plateformes (capacités, natures, liens, compteur Threads), groupes et couleurs, tiroirs de comptes, droits d'auteur |
| Texte et formats | `text.ts`, `dates.ts`, `format.ts` | recherche sans accents, règles d'e-mail, jours en heure locale, nombres, dates, durées, tailles, pourcentages (`makeFormat`) |
| Traduction | `i18n.ts`, `i18n-en.ts` + 10 parties `i18n-en-<domaine>.ts`, `i18n-check.ts` | moteur `t('texte FR')` et type `Translate` ; dictionnaire anglais commun `EN_SHARED` (≈ 1 480 clés) ; cœur de `npm run i18n:check` |
| Socle de l'API | `api-base.ts`, `api-paths.ts`, `upload-plan.ts` | `ApiError`, lecture des erreurs `apiErrorOf`, `Transport`, périmètre `scopeQuery`, en-têtes ; chemins des médias et des envois ; découpage en morceaux |
| API par domaine | `api-planning.ts`, `api-stats.ts`, `api-accounts.ts`, `api-groups.ts`, `api-library.ts`, `api-drive.ts`, `api-assistant.ts`, `api-sharing.ts`, `api-inbox.ts`, `api-auth.ts`, `api-notifications.ts`, `api-launch.ts`, `api-app.ts` | types de l'API et fabriques d'appels `xxxCalls(t: Transport)`, que chaque projet branche sur son transport ; tests des chemins, méthodes et corps exacts |
| Connexion et compte | `sso.ts`, `security.ts`, `base64url.ts`, `account-deletion.ts` | contrat de « Se connecter avec Apple » (nonce, nom, code, boutons à montrer), sécurité (codes, re-vérification), base64url sans `btoa`, « Supprimer mon compte » |
| Comptes et partage | `accounts.ts`, `account-key.ts`, `reconnect.ts`, `sharing.ts`, `notif-settings.ts` | liste des comptes (états, tri, filtres, outils de liste), clé d'un compte, reconnexion en lot, partage, réglages des notifications |
| Planning | `planning-calendar.ts`, `planning-actions.ts` | états et pastilles, filtres, regroupement, recherche ; menu d'actions d'une carte et ses appels |
| Nouvelle publication | `compose-kinds.ts`, `composer.ts`, `compose-flow.ts`, `compose-dates.ts` | natures, règles par plateforme (options lues et envoyées, problèmes, récapitulatif), problèmes par étape, corps de `POST /api/cm/posts`, cases de date et créneaux |
| Commentaires | `comments.ts`, `flags.ts`, `references.ts` | regroupement, statut traité, règles d'une carte, mots-clés ; étiquettes ; références `{pseudo}`, `{url_music}` |
| Stats, bibliothèque, liste d'attente | `stats.ts`, `library.ts`, `waitlist.ts` | phrases et calculs de l'écran Stats ; pastilles et tris de la bibliothèque ; questionnaire et pseudos de la liste d'attente |

État le soir du 03/12/2026 (fichiers `.ts`/`.tsx`, hors copies `core/` ; mesure faite autrement qu'au §1, donc à
comparer entre elles seulement) :
- `shared/cm-core` : ≈ 7 360 lignes de code et ≈ 4 100 lignes de tests (≈ 2 400 lignes avant) ;
- `cm/src` ≈ 31 400 lignes, `mobile/src` ≈ 18 200 lignes ;
- traductions : ≈ 1 480 clés communes, ≈ 1 600 propres au site, ≈ 720 propres à l'app ; une seule traduction par
  texte commun (les 140 divergences ont été tranchées) ;
- tests : 360 dans `cm/`, 356 dans `mobile/`, dont ceux du module commun, qui tournent dans les deux projets.

## 5. Ce qui reste propre à chaque interface, et pourquoi

**La vue.** Écrans, composants, navigation, styles, animations : React DOM et CSS d'un côté, React Native et
expo-router de l'autre. Les mettre en commun voudrait dire la piste C ou un catalogue de composants miroir (§6).
Exemples assumés : les panneaux d'options du Composer, les courbes (lignes et mode « par jour » sur le site, aires
empilées dans l'app), le menu « … » de l'app quand le site montre toutes les actions.

**Ce qui dépend de la plateforme.**

| | Site (`cm/`) | App (`mobile/`) |
|---|---|---|
| Transport | cookie de session, même origine | jeton d'appareil, renouvellement après 401, choix du domaine `baseFor` (`route-logic.ts`) |
| Fichiers et envois | `File`, `Blob`, `FormData`, 3 reprises | fichiers d'Expo, 4 reprises (401 compris) |
| Stockage | `localStorage`, `sessionStorage` | `AsyncStorage`, `SecureStore` |
| Langue | navigateur, `document.lang` | téléphone, `expo-localization` |
| Connexion | Google (GSI), Apple JS, clés d'accès (WebAuthn), Turnstile | Google et Apple natifs, biométrie, navigateur intégré |
| Notifications | Web Push (`sw-push.js`), y compris la PWA iOS | notifications Expo (FCM sur Android, APNs sur iOS) |
| Autres | aucune | partage depuis la galerie, icônes de l'app, enregistrement dans la galerie |

**Les fonctions du web seulement**, parce qu'elles servent surtout sur un grand écran, à l'équipe, ou qu'elles ne sont
pas encore demandées dans l'app : landing et pages légales (SEO), administration, Proto Cut, Promo, étiquettes des
commentaires, parcours d'inscription cachés, assistant de la liste d'attente, stats par jour, YouTube Analytics,
import d'un export TikTok, entonnoir, connexion des Pages Facebook, ajout d'une clé d'accès.

**Des choix d'écran différents, assumés** (la règle reste commune, chaque interface la dit à sa façon) :
- l'heure proposée au départ (site : dans l'heure, au quart d'heure ; app : premier créneau) et la règle d'heure
  (`leadIssue` pour le site, `slotIssue` pour l'app) ;
- les problèmes d'heure et de limite d'âge sortent en codes (`FlowIssue`), que chaque projet formule ;
- la carte « Public, droits et IA » : pour toutes les natures sur le site, pour la vidéo dans l'app ;
- un commentaire `ignored` s'affiche « Lu » sur le site (ses boutons disent « Marquer comme lu ») et « Traité » dans l'app ;
- quand le message d'un mot-clé ne peut pas partir, le site garde le bouton de réponse privée, l'app le retire ;
- l'envoi des versions d'essai Instagram (fichiers du navigateur ou du téléphone).

**Les textes propres.** Un texte affiché par une seule interface a sa traduction dans le dictionnaire propre du projet
(`cm/src/i18n/en/`, `mobile/src/i18n/en/`).

## 6. Ce qui a été écarté, et pourquoi

| Écarté | Pourquoi |
|---|---|
| Piste A (coque WebView) et son pont `bridge.ts` | ressenti natif, risque de refus d'Apple (§3) |
| Piste C (Expo web, essai v2) et toute nouvelle variante `.web` de l'app | poids et retard au premier chargement, fonctions web à refaire (§0 bis). Les quelques fichiers `.web` d'avant l'essai (captures `?demo`) restent, on n'en ajoute pas |
| Catalogue de composants miroir | ce serait une seconde copie de la vue, pour une identité visuelle qui n'est plus demandée |
| Tables des routes de connexion | elles répondent à deux questions différentes : un 401 de connexion n'est pas une session perdue (site), et quel domaine sert la route (app) |
| Pluriels | 128 appels dans 56 fichiers pour un seul changement visible (n = 0 en anglais) ; à faire au fil de l'eau |
| Fiche d'une publication (textes à copier) | le site rend du texte traduit, l'app des clés ; à reprendre plus tard |
| Recette de la bibliothèque | les phrases de l'app sont des gabarits à refaire en clés (seules les pastilles et les tris sont communs) |
| Textes du registre des plateformes | beaucoup diffèrent, parfois exprès : à trancher texte par texte avec Nathan |
| Liens de navigation | ≈ 20 lignes, adresses différentes des deux côtés |
| Synchronisation de l'apparence | il faut d'abord décider du premier envoi vers un compte vierge (le type `Profile` est commun) |
| Heure proposée par défaut | à trancher par Nathan ; les fonctions de créneau sont communes |
| Envoi des versions d'essai Instagram | touche des publications réelles, sans test, et mêlé à l'envoi des fichiers |

## 7. Règles pour la suite

**Où mettre quoi**
- **Une logique pure** (calcul, validation, format, règle d'une plateforme ou du serveur) : dans
  `shared/cm-core/<domaine>.ts`, avec son `<domaine>.test.ts`. Jamais dans un écran, jamais recopiée à la main.
- **Une nouvelle route de l'API** : son type, son chemin et son appel dans la fabrique de `shared/cm-core/api-<domaine>.ts`,
  avec un test du chemin, de la méthode et du corps. Chaque projet l'exporte depuis son client
  (`export const { … } = xxxCalls(…)` dans `cm/src/api.ts` ou `mobile/src/lib/api.ts`).
  - Sur le site, une fabrique se charge en entier : si l'appel ne sert qu'à une page chargée à la demande, mets-le dans
    une fabrique à part, branchée dans le fichier de cette page.
  - Une route `/api/auth/…` doit aussi entrer dans la liste blanche de `cm/nginx.conf`, et dans `CM_AUTH` de
    `mobile/src/lib/route-logic.ts` si l'app doit la joindre par cm.chapote.fr.
  - Ce qui touche aux fichiers ou à la plateforme (`FormData`, Expo, `keepalive`) reste dans le projet, mais prend
    ses chemins dans `api-paths.ts`.
- **Un nouveau texte** : écrit en français dans le code, `t('…')` littéral (jamais `` t(`${…}`) ``).
  - Affiché par les deux interfaces, ou passé à `t` par un fichier de `shared/cm-core` : anglais dans
    `shared/cm-core/i18n-en-<domaine>.ts`, et nulle part ailleurs.
  - Affiché par une seule interface : anglais dans son dictionnaire propre.
  - Une traduction propre qui diffère du commun porte `// propre : <raison>` ; une clé qui n'arrive que du serveur
    porte `// serveur : <raison>`.
  - Un module commun reçoit `t: Translate` en paramètre ; il n'importe jamais l'i18n d'un projet.
- **Une capacité native** (notification, partage, biométrie…) : dans `mobile/` ; une fonction propre au navigateur
  (Web Push, WebAuthn) : dans `cm/`.

**Quand une fonction peut n'exister que sur le web**
- Toujours permis : le web peut en faire plus. L'app n'a pas à suivre.
- Sa logique et ses appels peuvent rester dans `cm/` tant que seul le site s'en sert. Le jour où l'app en a besoin, on
  les **déplace** dans `shared/cm-core` avant de s'en servir dans l'app, on ne les recopie pas.
- Une fonction de l'app seule n'est permise que si elle est native.
- Une règle commune ne diverge jamais en silence : si un écran doit la dire autrement, on lui passe un paramètre ou un
  code (exemples : `statusDone(c, 'Lu')`, `FlowIssue`).

**Contraintes du module commun**
- Fichiers `.ts` à plat (pas de sous-dossier), imports relatifs avec l'extension `.ts`, ni `enum` ni `namespace`.
- Aucun import de React, de react-native, du DOM (`window`, `document`, `localStorage`, `File`, `Blob`, `FormData`,
  `btoa`) ni d'un fichier de `cm/` ou de `mobile/`.
- On n'ajoute pas de variante `.web` à l'app.

**Commande de copie**
- On modifie `shared/cm-core/` seulement, puis `node shared/sync.mjs`.
- On ne modifie jamais `cm/src/core/` ni `mobile/src/core/` : ce sont des copies, et `sync.mjs` efface ce qui n'y
  vient pas de `shared/`.
- La CI (`cm-web`, `mobile`) lance `node shared/sync.mjs --check` et refuse une copie pas à jour.

**Tests et contrôles** (avant chaque commit qui touche ces dossiers)
- Les tests du module tournent sous Node 22 avec `node --test --experimental-strip-types`, dans les deux projets.
- Commun : `node shared/sync.mjs --check`.
- Site, dans `cm/` : `npm test`, `npm run i18n:check`, `npx tsc --noEmit -p .`, `npm run build`.
- App, dans `mobile/` : `npm test`, `npm run i18n:check`, `npx tsc --noEmit`.
- Une modification de `shared/` se teste dans les DEUX projets, même si un seul écran change.

## 8. iOS : ce qu'il reste avant TestFlight et l'App Store

L'app iOS est l'app Expo actuelle, construite pour iOS (`fr.chapote.cm`, version 1.0.3, build 1). Il n'y a plus de
coque WebView à faire.

**Déjà fait (03/12/2026)**
- « Se connecter avec Apple » (règle 4.8) : bouton officiel dans l'app iOS, sous Google ; route `POST /api/auth/apple`,
  identités Apple, refus des jetons rejoués ; révocation du jeton Apple à la suppression du compte.
- Suppression du compte dans l'app (règle 5.1.1(v)) : `DELETE /api/auth/me`, mot de passe ou connexion récente,
  compte fermé et sessions coupées tout de suite ; l'équipe reçoit un e-mail et efface les données sous 7 jours (à la main).
- Version 1.0.3 (nouvelle version d'exécution), Google natif iOS, Face ID, partage depuis la galerie configuré pour iOS.
- PWA iOS du site : à utiliser en attendant l'app.

**Reste à faire**, dans l'ordre :

1. **Compte développeur** (Nathan) : Apple Developer Program (99 $/an), fiche App Store Connect `fr.chapote.cm`, et
   la partie `ios` de `submit.production` dans `mobile/eas.json` (aujourd'hui Android seulement).
2. **Sign in with Apple configuré** (Nathan) :
   - App ID `fr.chapote.cm` : capacité « Sign in with Apple » ;
   - Services ID du site (domaine cm.chapote.fr, Return URL `https://cm.chapote.fr/connexion`) ;
   - clé `.p8` pour la révocation (`APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY`, jamais commités) ;
   - ajouter ces variables, `APPLE_CLIENT_IDS` et `APPLE_WEB_SERVICE_ID` au service `api` de `docker-compose*.yml` ;
   - migrations alembic `c1a0de5e5539` et `c1a0de5e5540` (après `c1a0de5e5538`, adhésions par app) ;
   - e-mails vers les relais privés d'Apple : déclarer chapote.fr et les adresses d'envoi (SPF, DKIM).
3. **APNs** : une clé APNs donnée à EAS (`eas credentials`). L'API envoie par le service d'Expo (jetons
   `ExponentPushToken`), donc rien à changer côté serveur. À vérifier sur un vrai iPhone : notification reçue, le
   toucher ouvre le bon écran, et encore reçue à J+8 (un appareil qui n'appelle pas `/mobile/refresh` est révoqué au
   bout de 7 jours, sans bruit).
4. **Retour OAuth sur iOS** : connecter un réseau ouvre le navigateur (`openBrowserAsync`), et le retour vers l'app ne
   passe que par les App Links d'Android (`intentFilters` de `app.json`). Sur iOS, il faut des liens universels :
   `ios.associatedDomains` (`applinks:cm.chapote.fr`, `applinks:chapote.fr`) et un fichier
   `apple-app-site-association` servi par cm.chapote.fr (`cm/public/.well-known/`) et par chapote.fr (projet `app/`, à
   arbitrer). Même besoin pour `reset-password` et les invitations `/api/cm/join`. Critère : reconnexion de TikTok,
   YouTube, Instagram et du Drive revenue connectée dans l'app.
5. **Extension de partage** (`expo-share-intent`, une vidéo) : groupe d'apps et profil de provisionnement de
   l'extension, puis essai d'une vidéo de 2 Go partagée depuis Photos, envoyée sans recompression et reprise après une
   coupure. L'extension ne fait que passer le fichier à l'app (sa mémoire est limitée).
6. **Build** : nouveau build EAS iOS (`eas build -p ios`, modules natifs ajoutés : une mise à jour OTA ne suffit
   pas), TestFlight interne, puis externe (revue bêta d'Apple).
7. **Revue App Store** :
   - un compte de démonstration pour les relecteurs (e-mail et mot de passe, sans 2FA) ;
   - politique de confidentialité et étiquettes « App Privacy » ;
   - aucun texte ne cite Android, Google Play ou un prix sans branche de plateforme ; aucun lien d'achat dans l'app ;
   - iPad : `supportsTablet` vaut `true`, donc Apple demande des captures iPad et vérifie l'écran. Recommandation de
     l'audit : pas d'iPad en v1 (passer à `false`), iPad en v1.1 ;
   - la règle 4.2 (site emballé) ne vise plus l'app, qui est native.

## 9. Risques principaux

- **Dérive entre les deux vues** : une retouche d'interface se fait deux fois, et une interface peut oublier l'autre.
  Parade : tout le non-visuel est commun, donc une règle ou un texte ne peut plus diverger. Les différences de vue
  sont permises, celles de règle ne le sont pas (§7).
- **Un changement de `shared/` touche les deux interfaces d'un coup.** Parade : tests du module dans les deux projets,
  et les contrôles des deux projets avant chaque commit.
- **Poids du site** : une fabrique commune se charge en entier. Parade : fabriques coupées par fichier d'arrivée ; le
  chunk principal du site est revenu à son poids d'avant (381 Ko).
- **iOS** : retour OAuth (§8.4), notifications à J+8 (§8.3), revue Apple. Parade : TestFlight avant toute
  publication, et la PWA en attendant.
- **Comptes créés avec Apple** : ils n'ont pas de mot de passe, et chapote.fr comme music.chapote.fr n'ont pas de
  bouton Apple. Ces comptes ne peuvent donc pas s'y connecter (même limite pour un compte Google sans mot de passe).
- **Conflits avec le travail en cours** dans `cm/` et `mobile/` : petites PR, relire un fichier avant de l'éditer.

## 10. Annexe : bugs de parité contre-vérifiés (audit)

| Signalé par l'audit | Verdict |
|---|---|
| Le compteur Threads compte les emojis en UTF-16 dans l'app, en octets UTF-8 sur le site et dans l'API | **Réel, corrigé** : `threadsLength` est dans `shared/cm-core/platforms.ts`, importé des deux côtés, et testé |
| `fmtDuration` et `pct` ne passent pas par `t()` dans l'app | **Réel, corrigé** : `format.ts` commun |
| Repli de `upgradeOf` (texte d'Instagram sur le site, de Threads dans l'app) | Réel, ne touche que des cas presque introuvables ; laissé avec les textes du registre (§6) |
| Types API divergents (`Me`, `Stats.source`, `SeriesValues`) | **Réel, corrigé** : un seul type par réponse dans `api-*.ts` |
| Carte de commentaire remplacée sans `keepListFields` dans l'app | Faux positif à l'audit ; l'app applique quand même `keepListFields` depuis la mise en commun (`comments.ts`) |
| Cache de `useLoad` sans `me.id` sur le site | Faux positif |
