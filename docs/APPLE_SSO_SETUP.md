# « Se connecter avec Apple » — mise en place

Connexion à l'app iOS « Chapote CM » et au site cm.chapote.fr avec un identifiant Apple, par jeton d'identité :
l'app (module natif) ou le site (Sign in with Apple JS, fenêtre surgissante) obtient un jeton signé par Apple, l'API
le vérifie (`POST /api/auth/apple`) et ouvre la session comme pour Google. Le code est en place ; il reste à créer les
identifiants chez Apple, à déclarer cinq variables dans la liste `environment:` du service `api` des fichiers compose
et à poser leurs valeurs dans le `.env` du serveur.

## 0. En bref

1. Apple Developer : App ID `fr.chapote.cm` avec la capacité « Sign in with Apple », clé « Sign in with Apple »
   (fichier `.p8` + Key ID), Team ID. Pour le site, un Services ID (section 3.C) : domaine `cm.chapote.fr`, Return
   URL `https://cm.chapote.fr/connexion` ; sans lui, le site n'affiche pas le bouton Apple.
2. Variables du service `api` : `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` (obligatoires),
   `APPLE_CLIENT_IDS` (défaut `fr.chapote.cm`), `APPLE_WEB_SERVICE_ID` (Services ID, obligatoire pour le site). Les
   ajouter à la liste `environment:` du service `api` de `docker-compose.prod.yml` et `docker-compose.yml`
   (`- APPLE_CLIENT_IDS=${APPLE_CLIENT_IDS:-fr.chapote.cm}` pour garder le défaut), valeurs dans le `.env` du serveur.
3. Relais privé d'e-mail : déclarer chez Apple les domaines et adresses d'envoi de Chapote.
4. `GET https://cm.chapote.fr/api/cm/public-config` affiche les identifiants Apple ; essai sur le site (bouton
   « Continuer avec Apple » de `/connexion`, console sans violation CSP) et dans l'app iOS (section 4).
5. Build EAS iOS (et Android, même `version`) ; soumission App Store seulement une fois les variables posées, la
   suppression de compte (`DELETE /api/auth/me`) déployée et la révocation du jeton chez Apple vérifiée sur un compte
   d'essai (section 7). Le site n'a pas de build à refaire : le bouton suit la configuration publique au chargement de
   la page.

## 1. Ce qui est inerte sans configuration

Apple n'est actif que si `APPLE_TEAM_ID`, `APPLE_KEY_ID` et `APPLE_PRIVATE_KEY` sont toutes posées, et qu'il reste au
moins une audience (`APPLE_CLIENT_IDS` ou `APPLE_WEB_SERVICE_ID`). Le site demande en plus `APPLE_WEB_SERVICE_ID` :
l'app peut avoir son bouton sans que le site ait le sien. La clé est exigée même pour se connecter : sans
elle, l'API ne peut pas échanger le code d'autorisation contre un jeton de rafraîchissement, donc ne pourrait pas
révoquer l'accès à la suppression du compte. Apple demande qu'une app permette de supprimer le compte (App Review
Guidelines, règle 5.1.1(v) : https://developer.apple.com/app-store/review/guidelines/#data-collection-and-storage) et,
pour un compte Sign in with Apple, de révoquer ses jetons par l'API REST (page « Revoke tokens », sous
`developer.apple.com/documentation/sign_in_with_apple`) : à relire dans ces pages pour la soumission.

Tant que ce n'est pas le cas :

- `POST /api/auth/apple` répond 503 (« Connexion avec Apple non configurée ») ;
- `GET /api/cm/public-config` renvoie `"apple_client_ids": []` et `"apple_web_client_id": null` ;
- aucun bouton Apple dans l'app ni sur le site.

Tant que `apple_web_client_id` vaut `null` (Apple coupé, ou `APPLE_WEB_SERVICE_ID` vide), le site ne charge pas le
script d'Apple et n'affiche rien d'Apple : ni bouton sur `/connexion` et `/inscription`, ni phrase Apple sur
`/mot-de-passe-oublie`.

## 2. Variables

| variable | rôle | format | secret |
|---|---|---|---|
| `APPLE_TEAM_ID` | équipe Apple Developer, émetteur du `client_secret` signé par l'API | 10 caractères, ex. `TEAM000000` | non, mais à garder hors dépôt |
| `APPLE_KEY_ID` | identifiant de la clé « Sign in with Apple » | 10 caractères, ex. `KEY0000000` | non, mais à garder hors dépôt |
| `APPLE_PRIVATE_KEY` | clé privée de l'équipe : signe le `client_secret` de l'échange du code et de la révocation | contenu PEM du fichier `.p8` (`-----BEGIN PRIVATE KEY-----` … `-----END PRIVATE KEY-----`), retours à la ligne réels ou écrits `\n` | **oui** |
| `APPLE_CLIENT_IDS` | audiences acceptées des jetons de l'app : identifiants de bundle iOS | liste séparée par des virgules ou des espaces ; défaut `fr.chapote.cm` | non (servie par `public-config`) |
| `APPLE_WEB_SERVICE_ID` | Services ID du site, accepté aussi comme audience ; affiche le bouton Apple du site | ex. `fr.chapote.cm.web` ; vide = pas de bouton sur le site, jetons et codes émis pour le Services ID refusés par l'API | non (servie par `public-config`) |

Où les poser : les déclarer dans la liste `environment:` du service `api` des fichiers compose
(`docker-compose.prod.yml`, et `docker-compose.yml` pour le développement), qui listent les variables une à une (pas
d'`env_file`) ; leurs valeurs vont dans le `.env` du serveur, hors dépôt.

Deux pièges :

- `APPLE_CLIENT_IDS` : une variable présente mais vide remplace le défaut, et l'app perd son bouton. Écrire
  `- APPLE_CLIENT_IDS=${APPLE_CLIENT_IDS:-fr.chapote.cm}`, pas `${APPLE_CLIENT_IDS:-}`. Une valeur posée remplace
  aussi le défaut : y garder `fr.chapote.cm`.
- `APPLE_PRIVATE_KEY` dans le `.env` : sur une seule ligne, entre apostrophes, les retours à la ligne écrits `\n` :

  ```dotenv
  APPLE_TEAM_ID=TEAM000000
  APPLE_KEY_ID=KEY0000000
  APPLE_PRIVATE_KEY='-----BEGIN PRIVATE KEY-----\n…\n…\n-----END PRIVATE KEY-----'
  APPLE_WEB_SERVICE_ID=fr.chapote.cm.web
  ```

L'API ne contrôle pas la clé au démarrage : une clé mal collée laisse la connexion marcher mais aucun jeton de
rafraîchissement n'est gardé (journal « Apple : échange du code d'autorisation en échec », `exchange_code` de
`api/src/services/apple_oauth.py`). « Apple : jeton de rafraîchissement non gardé » (`keep_refresh_token`) signale une
écriture en base en échec. Le jeton de rafraîchissement est chiffré en base avec `ENCRYPTION_KEY`, déjà obligatoire
en production.

Après modification : `docker compose -f docker-compose.prod.yml up -d api` pour recréer le conteneur.

## 3. Chez Apple Developer

*developer.apple.com → Account → Certificates, Identifiers & Profiles.*

### 3.A — Adhésion et Team ID
Adhésion active au programme Apple Developer. Le Team ID est dans *Membership details* → `APPLE_TEAM_ID`.

### 3.B — App ID de l'app iOS
*Identifiers → App IDs* : `fr.chapote.cm` (le `bundleIdentifier` de `mobile/app.json`), capacité **Sign in with
Apple** cochée, en « Enable as a primary App ID ». D'après la doc Expo « iOS capabilities »
(https://docs.expo.dev/build-reference/ios-capabilities/), EAS Build synchronise à chaque `eas build` les capacités du
portail avec les entitlements de l'app (`ios.usesAppleSignIn` dans `mobile/app.json`), sauf si
`EXPO_NO_CAPABILITY_SYNC=1` : vérifier quand même dans le portail qu'elle est cochée.

Préversion : l'app iOS n'a pas de préversion installable à côté (voir `mobile/README.md`). Si un App ID
`fr.chapote.cm.preview` est créé, lui donner la même capacité et l'ajouter à `APPLE_CLIENT_IDS`
(`fr.chapote.cm fr.chapote.cm.preview`). Sans cela, la préversion n'a pas de bouton : voulu, ses jetons portent un
autre identifiant et seraient refusés. Expo Go non plus n'a pas de bouton, pour la même raison.

### 3.C — Services ID du site
Obligatoire pour le site : sans lui, `apple_web_client_id` reste `null` et le site n'affiche pas le bouton Apple.
L'app n'en a pas besoin.

*Identifiers → Services IDs → +* : identifiant au choix (ex. `fr.chapote.cm.web`) → `APPLE_WEB_SERVICE_ID`.
Cocher **Sign in with Apple** → *Configure* :

- Primary App ID : `fr.chapote.cm` ;
- Domains and Subdomains : `cm.chapote.fr` ;
- Return URLs : `https://cm.chapote.fr/connexion`, exactement, qui sert aussi à l'inscription (`/inscription` ouvre
  la même fenêtre avec la même adresse de retour).

Deux valeurs doivent être identiques à cette Return URL :

- côté site, le `redirectURI` donné à Apple : origine de la page suivie de `/connexion`
  (`APPLE_REDIRECT_PATH`, `cm/src/apps/espace/settings/apple-button-logic.ts`). Apple refuse la demande dans sa fenêtre
  (`invalid_request`) si l'adresse n'est pas déclarée ;
- côté API, le `redirect_uri` envoyé à l'échange d'un code émis pour le Services ID : `CM_URL` suivi de `/connexion`
  (`_redirect_for`, `api/src/services/apple_oauth.py`). Une différence laisse la connexion marcher mais l'échange
  échoue : aucun jeton de rafraîchissement, donc pas de révocation possible (section 7).

Préproduction ou tout autre domaine qui sert le site : ajouter son domaine dans *Domains and Subdomains* et sa Return
URL (`https://<domaine>/connexion`) au même Services ID, et donner au `CM_URL` de son API la même origine.

Les Return URLs doivent, à notre connaissance, être en `https` sur un domaine déclaré, sans `localhost` (à vérifier
dans « Configure Sign in with Apple for the web », sous `developer.apple.com/documentation/sign_in_with_apple`) : le
parcours complet ne s'essaie pas en local.

### 3.D — Clé « Sign in with Apple »
*Keys → +* : nom libre, **Sign in with Apple** coché → *Configure* → Primary App ID `fr.chapote.cm` → *Register*.
Télécharger le `.p8` (une seule fois possible) : son contenu → `APPLE_PRIVATE_KEY`. Le Key ID affiché →
`APPLE_KEY_ID`. Clé perdue ou exposée : la révoquer dans ce même écran, en créer une autre, remplacer les deux
variables.

### 3.E — Relais privé d'e-mail
Une personne peut masquer son adresse : Apple donne alors une adresse `…@privaterelay.appleid.com`, qui ne transmet
que les e-mails d'expéditeurs déclarés. *Services → Sign in with Apple for Email Communication → Configure* :

- domaine : `chapote.fr`. Apple demande que les e-mails passent le contrôle SPF et recommande DKIM, à confirmer dans
  « Configure private email relay service » (aide du compte Apple Developer, ou recherche à partir de
  `developer.apple.com/documentation/sign_in_with_apple`) ;
- adresses d'envoi de l'API : la valeur de `SMTP_FROM`, ou à défaut `SMTP_USER` (e-mails système),
  `hello@chapote.fr` (`HELLO_FROM` de `api/src/services/email_service.py` : bienvenue, invitations), la valeur de
  `MUSIC_EMAIL_FROM` (boutique, défaut `music@chapote.fr`).

Le domaine `chapote.fr` déclaré (avec SPF) devrait couvrir toutes ses adresses, dont celles des boîtes
d'emails.chapote.fr qui écrivent aux utilisateurs ; les adresses déclarées une à une ne serviraient alors qu'aux
expéditeurs hors de ce domaine (à confirmer dans « Configure private email relay service »). Un expéditeur non couvert
ne joint pas les adresses relais.

## 4. Vérifier

1. `curl -s https://cm.chapote.fr/api/cm/public-config` doit montrer :

   ```json
   {"apple_client_ids": ["fr.chapote.cm", "fr.chapote.cm.web"], "apple_web_client_id": "fr.chapote.cm.web", …}
   ```

   (`fr.chapote.cm.web` : le Services ID choisi ; sans Services ID, `apple_client_ids` vaut `["fr.chapote.cm"]` et
   `apple_web_client_id` `null`). Une liste vide : une des trois variables obligatoires manque, ou `APPLE_CLIENT_IDS`
   est vide sans Services ID.
2. Site, `APPLE_WEB_SERVICE_ID` posé, page rechargée :
   - `/connexion` : « Continuer avec Apple » sous le bouton Google, au-dessus de la clé d'accès ; `/inscription` :
     « S'inscrire avec Apple » sous Google ; `/mot-de-passe-oublie` : après l'envoi, la phrase pour les comptes Apple ;
   - clic : la fenêtre d'Apple s'ouvre, la page ne change pas d'adresse ; après l'autorisation, la session s'ouvre
     (ou l'écran de vérification en deux étapes). Première connexion : compte créé, ou rapproché d'un compte
     existant de la même adresse ;
   - console du navigateur pendant tout le parcours : aucune violation de la Content-Security-Policy.
     `curl -sI https://cm.chapote.fr/connexion` montre `https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/`
     dans `script-src`.
3. Sur un iPhone, build iOS qui contient le module (section 5) : écran de connexion → « Continuer avec Apple » →
   la session s'ouvre. Première connexion : compte créé, ou rapproché d'un compte existant de la même adresse.
4. Journal de l'API : aucune ligne « Apple : échange du code d'autorisation en échec » (clé mal collée, Return URL
   différente de `CM_URL` + `/connexion` pour le site, Apple injoignable ou réponse inattendue) ni « Apple : jeton de
   rafraîchissement non gardé » (écriture en base en échec).

## 5. App mobile

- Le bouton n'existe que sur iOS. Il s'affiche si le serveur liste l'identifiant de la build
  (`Application.applicationId`) dans `apple_client_ids` et si l'appareil propose Sign in with Apple.
- Module natif `expo-apple-authentication`, plugin du même nom et `ios.usesAppleSignIn` dans `mobile/app.json` : il
  faut une build EAS iOS. Une mise à jour OTA seule ne suffit pas : sur une build sans le module, le bouton reste
  masqué, sans erreur.
- `runtimeVersion` suit la `version` de l'app (`policy: 'appVersion'`) : la build Android se refait à la même
  `version`, pour que les mises à jour OTA suivantes atteignent les deux plateformes.
- Soumettre l'iOS à l'App Store seulement une fois deux préalables remplis :
  1. les variables posées en production. La règle 4.8 « Login Services » des App Review Guidelines
     (https://developer.apple.com/app-store/review/guidelines/#login-services) demande qu'une app qui propose une
     connexion tierce comme Google offre aussi une option équivalente qui protège la vie privée ; Apple la remplit, à
     condition que le bouton soit visible pendant la revue ;
  2. la suppression de compte dans l'app (Réglages → Mon compte → Supprimer mon compte, `DELETE /api/auth/me`)
     déployée sur l'API et dans l'app, et la révocation du jeton chez Apple vérifiée (section 7). Pour la revue, un
     compte de démonstration non administrateur, sans abonnement ni équipe qui a d'autres membres : sinon la
     suppression est refusée (403 ou 409, `docs/ACCOUNT_DELETION.md`).

## 6. Site

Le site lit `appleWebClientId` dans la session (`cm/src/lib/session.tsx`, à partir de `apple_web_client_id`, une fois au
chargement de la page). S'il est posé :

- `/connexion` affiche « Continuer avec Apple » sous le bouton Google, `/inscription` « S'inscrire avec Apple » sous
  Google, et `/mot-de-passe-oublie`, après l'envoi, rappelle qu'un compte Apple n'a pas de mot de passe à
  réinitialiser. Le bouton (`cm/src/apps/espace/settings/AppleButton.tsx`) charge le script d'Apple une seule fois, dans la
  langue du site, et reste désactivé tant qu'il n'est pas prêt ;
- la réponse d'Apple passe par `POST /api/auth/apple`, comme Google : session ouverte ou vérification en deux étapes.
  `cm.chapote.fr` ouvre cette route (routes d'authentification de `cm/nginx.conf`) ; l'app l'appelle aussi sur
  cm.chapote.fr.

Content-Security-Policy (`cm/nginx.conf`) : la seule source ajoutée pour Apple est
`https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/`, dans `script-src`. Rien dans `frame-src` ni
`connect-src` : la page n'intègre aucun cadre d'Apple et n'appelle pas appleid.apple.com.

Fenêtre surgissante obligatoire (`usePopup: true`, `appleInitConfig` de `cm/src/apps/espace/settings/apple-button-logic.ts`) :
Apple ouvre sa fenêtre, puis renvoie la réponse à la page par `postMessage`, sans que la page change d'adresse. La
demande (nonce et `state`) est préparée avant le clic, pour que la fenêtre s'ouvre pendant le clic : Safari bloque une
fenêtre ouverte plus tard. Deux contraintes à garder :

- pas de mode redirection : Apple y poste la réponse (`form_post`) vers la Return URL, et nginx répond 405 à ce POST
  (`location /`, `try_files … /app.html` de `cm/nginx.conf`) : rien ne la traite ;
- pas d'en-tête `Cross-Origin-Opener-Policy: same-origin` sur le site : il couperait le lien entre la page et la
  fenêtre d'Apple, et la réponse n'arriverait plus.

Mon compte et Sécurité, sur le site (`/reglages/compte`, `/reglages/securite`) comme dans l'app : un compte Apple
(`auth_source = "apple"`) n'a ni formulaire de mot de passe, ni « Créer un mot de passe », ni « Mot de passe
oublié ? » ; une phrase dit que la connexion passe par Apple (`passwordSection`, `shared/cm-core/socle/sso.ts`).

## 7. Révocation et suppression de compte

À chaque connexion, tant que l'identité Apple n'en a pas, l'API échange le code d'autorisation contre un jeton de
rafraîchissement et le garde chiffré avec l'audience du jeton (identifiant de bundle ou Services ID) qui l'a obtenu
(`apple_identities`).
`revoke_refresh_token` (`api/src/services/apple_oauth.py`) révoque ce jeton chez Apple, avec un `client_secret` signé
pour l'audience gardée avec lui.

« Supprimer mon compte » (`DELETE /api/auth/me`, contrat complet : `docs/ACCOUNT_DELETION.md`) l'appelle à deux
moments :

- à la fermeture du compte, juste après le commit (`revoke_apple`, `api/src/services/account_deletion.py`) : jeton
  accepté par Apple, il est effacé ; refusé ou Apple injoignable, la suppression réussit quand même et le jeton est
  gardé ;
- à la purge, au ménage horaire (`api/src/services/account_purge.py`) : chaque jeton gardé est retenté ; tant qu'il
  reste, la purge du compte est repoussée d'heure en heure jusqu'à 6 jours après la demande, puis elle se fait quand
  même et un e-mail part à rgpd@chapote.fr pour finir la révocation à la main.

Pour que la révocation marche : `APPLE_TEAM_ID`, `APPLE_KEY_ID` et `APPLE_PRIVATE_KEY` posées (sans elles,
`revoke_refresh_token` rend toujours un échec), la clé valide, et l'audience du jeton (identifiant de bundle ou
Services ID) toujours déclarée chez Apple sous la même équipe. Une identité Apple dont aucune connexion n'a pu
échanger le code (clé mal collée, Return URL différente pour le site) n'a pas de jeton : rien à révoquer, la purge
n'attend pas. Journal en cas d'échec, jamais le jeton :

- « Apple : révocation en échec (<classe de l'erreur>) » (`apple_oauth.revoke_refresh_token`) ;
- « Apple : accès du compte <id> non révoqué, jeton gardé » (`account_deletion.revoke_apple`, à la fermeture comme à
  la purge) ;
- « Apple : révocation du compte <id> interrompue (<classe de l'erreur>), jeton gardé » (base de données ou
  déchiffrement en échec) ;
- à la purge forcée, si l'e-mail à rgpd@chapote.fr n'a pas pu partir : « Purge du compte <id> faite sans révocation
  Apple et e-mail à l'adresse RGPD pas envoyé : à prévenir à la main ».

## 8. Retour arrière

Retirer `APPLE_TEAM_ID`, `APPLE_KEY_ID` ou `APPLE_PRIVATE_KEY` (ou les vider) puis recréer le conteneur : Apple
redevient inerte (503, listes vides dans `public-config`, plus de bouton).

Les comptes créés par Apple, ou les comptes à mot de passe rapprochés par Apple, ont `auth_source = "apple"` (le mot
de passe d'un compte rapproché est devenu un secret aléatoire) ; un compte Google reste « google ». Comme pour Google,
ces comptes « apple » n'ont pas de mot de passe local : `POST /api/auth/password` refuse (« Compte géré par Apple »),
`POST /api/auth/password/forgot` n'envoie aucun lien (réponse neutre) et `/password/reset` refuse un lien. Sans
Apple, il leur reste Google si leur adresse est un compte Google (le compte passe alors en `auth_source` « google »),
une clé d'accès ou une connexion biométrique déjà enregistrée. Un compte à adresse relais privée sans clé d'accès ni
connexion biométrique n'a aucun moyen de connexion en libre-service.

## 9. Dépannage

- **Pas de bouton dans l'app** : `public-config` sans `fr.chapote.cm` (variable manquante, ou `APPLE_CLIENT_IDS`
  vide), build sans le module, ou build d'un autre identifiant (préversion, Expo Go).
- **Pas de bouton sur le site** : `apple_web_client_id` vaut `null` dans `public-config` (`APPLE_WEB_SERVICE_ID`
  absent ou vide, ou une des trois variables obligatoires manque), ou page ouverte avant que `APPLE_WEB_SERVICE_ID`
  soit posé et l'API redémarrée : la recharger.
- **Bouton du site grisé, « Connexion avec Apple indisponible pour le moment »** : le script d'Apple n'a pas chargé.
  Console : une violation CSP sur `appleid.cdn-apple.com` signale une `script-src` sans la source de la section 6
  (image du service `cm` dont la CSP n'a pas cette source : la reconstruire ; ou en-tête réécrit par un proxy
  devant) ; sans violation, un bloqueur de contenu ou un réseau qui coupe appleid.cdn-apple.com. Toute autre
  violation CSP pendant le parcours (cadre, appel réseau vers Apple) est à relever avant d'ajouter une source.
- **Fenêtre d'Apple bloquée** : bloqueur de fenêtres du navigateur ou d'une extension ; à notre connaissance, Apple
  rejette alors la demande (`popup_blocked_by_browser`) et le site affiche « Connexion avec Apple impossible : réessayez
  ou utilisez votre e-mail. ». Autoriser les fenêtres pour cm.chapote.fr. Une fenêtre fermée par la personne
  n'affiche rien, le bouton redevient actif.
- **`invalid_request` ou `invalid_client` dans la fenêtre d'Apple** (section 3.C), à notre connaissance :
  - `invalid_request` : la Return URL `https://<domaine>/connexion` ou le domaine de la page ne sont pas déclarés
    au Services ID ;
  - `invalid_client` : `APPLE_WEB_SERVICE_ID` n'est pas l'identifiant d'un Services ID déclaré chez Apple avec
    « Sign in with Apple », ou ce Services ID n'existe pas.
- **Connexion réussie mais « Apple : échange du code d'autorisation en échec » au journal, pour le site** : `CM_URL`
  + `/connexion` diffère de la Return URL déclarée (`redirect_uri` refusé par Apple), ou clé mal collée.
- **« Réponse d'Apple inattendue : réessayez. »** : réponse sans jeton ou `state` différent de la demande ; aucun
  appel n'est fait à l'API. Réessayer ; si cela persiste, une extension ou une autre fenêtre interfère.
- **503** : une des trois variables obligatoires manque côté API, ou `APPLE_CLIENT_IDS` est vide sans Services ID.
- **401 « Jeton Apple émis pour une autre application »** : l'identifiant de la build ou le Services ID n'est pas dans
  `APPLE_CLIENT_IDS` / `APPLE_WEB_SERVICE_ID`.
- **422 « Apple n'a pas transmis d'adresse e-mail vérifiée »** : première connexion sans adresse ; la personne se
  connecte avec son e-mail.
- **E-mails non reçus par une adresse `privaterelay.appleid.com`** : expéditeur non déclaré (section 3.E).
