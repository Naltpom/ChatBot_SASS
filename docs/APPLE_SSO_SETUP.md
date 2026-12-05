# « Se connecter avec Apple » — mise en place

Connexion à l'app iOS « Chapote CM » avec un identifiant Apple, par jeton d'identité : l'app obtient un jeton signé
par Apple, l'API le vérifie (`POST /api/auth/apple`) et ouvre la session comme pour Google. Le code est en place ; il
reste à créer les identifiants chez Apple, à déclarer cinq variables dans la liste `environment:` du service `api` des
fichiers compose et à poser leurs valeurs dans le `.env` du serveur.

## 0. En bref

1. Apple Developer : App ID `fr.chapote.cm` avec la capacité « Sign in with Apple », clé « Sign in with Apple »
   (fichier `.p8` + Key ID), Team ID. Services ID facultatif : l'API accepte alors aussi les jetons et codes émis
   pour ce Services ID ; le site n'a pas de bouton Apple (section 6).
2. Variables du service `api` : `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` (obligatoires),
   `APPLE_CLIENT_IDS` (défaut `fr.chapote.cm`), `APPLE_WEB_SERVICE_ID` (site, facultatif). Les ajouter à la liste
   `environment:` du service `api` de `docker-compose.prod.yml` et `docker-compose.yml`
   (`- APPLE_CLIENT_IDS=${APPLE_CLIENT_IDS:-fr.chapote.cm}` pour garder le défaut), valeurs dans le `.env` du serveur.
3. Relais privé d'e-mail : déclarer chez Apple les domaines et adresses d'envoi de Chapote.
4. `GET https://cm.chapote.fr/api/cm/public-config` affiche les identifiants Apple ; essai dans l'app iOS.
5. Build EAS iOS (et Android, même `version`) ; soumission App Store seulement une fois les variables posées et la
   suppression de compte branchée sur la révocation du jeton chez Apple (section 7).

## 1. Ce qui est inerte sans configuration

Apple n'est actif que si `APPLE_TEAM_ID`, `APPLE_KEY_ID` et `APPLE_PRIVATE_KEY` sont toutes posées, et qu'il reste au
moins une audience (`APPLE_CLIENT_IDS` ou `APPLE_WEB_SERVICE_ID`). La clé est exigée même pour se connecter : sans
elle, l'API ne peut pas échanger le code d'autorisation contre un jeton de rafraîchissement, donc ne pourrait pas
révoquer l'accès à la suppression du compte. Apple demande qu'une app permette de supprimer le compte (App Review
Guidelines, règle 5.1.1(v) : https://developer.apple.com/app-store/review/guidelines/#data-collection-and-storage) et,
pour un compte Sign in with Apple, de révoquer ses jetons par l'API REST (page « Revoke tokens », sous
`developer.apple.com/documentation/sign_in_with_apple`) : à relire dans ces pages pour la soumission.

Tant que ce n'est pas le cas :

- `POST /api/auth/apple` répond 503 (« Connexion avec Apple non configurée ») ;
- `GET /api/cm/public-config` renvoie `"apple_client_ids": []` et `"apple_web_client_id": null` ;
- aucun bouton Apple dans l'app.

## 2. Variables

| variable | rôle | format | secret |
|---|---|---|---|
| `APPLE_TEAM_ID` | équipe Apple Developer, émetteur du `client_secret` signé par l'API | 10 caractères, ex. `TEAM000000` | non, mais à garder hors dépôt |
| `APPLE_KEY_ID` | identifiant de la clé « Sign in with Apple » | 10 caractères, ex. `KEY0000000` | non, mais à garder hors dépôt |
| `APPLE_PRIVATE_KEY` | clé privée de l'équipe : signe le `client_secret` de l'échange du code et de la révocation | contenu PEM du fichier `.p8` (`-----BEGIN PRIVATE KEY-----` … `-----END PRIVATE KEY-----`), retours à la ligne réels ou écrits `\n` | **oui** |
| `APPLE_CLIENT_IDS` | audiences acceptées des jetons de l'app : identifiants de bundle iOS | liste séparée par des virgules ou des espaces ; défaut `fr.chapote.cm` | non (servie par `public-config`) |
| `APPLE_WEB_SERVICE_ID` | Services ID du site, accepté aussi comme audience | ex. `fr.chapote.cm.web` ; vide = jetons et codes émis pour le Services ID refusés par l'API | non (servie par `public-config`) |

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
Facultatif : l'API accepte alors aussi les jetons et codes émis pour ce Services ID ; le site n'a pas de bouton Apple
(section 6).

*Identifiers → Services IDs → +* : identifiant au choix (ex. `fr.chapote.cm.web`) → `APPLE_WEB_SERVICE_ID`.
Cocher **Sign in with Apple** → *Configure* :

- Primary App ID : `fr.chapote.cm` ;
- Domains and Subdomains : `cm.chapote.fr` ;
- Return URLs : `https://cm.chapote.fr/connexion`, exactement. À l'échange d'un code émis pour le Services ID,
  l'API envoie `CM_URL` suivi de `/connexion` comme `redirect_uri` (`_redirect_for`, `api/src/services/apple_oauth.py`) :
  la Return URL doit lui être identique.

Les Return URLs doivent, à notre connaissance, être en `https` sur un domaine déclaré, sans `localhost` (à vérifier
dans « Configure Sign in with Apple for the web », sous `developer.apple.com/documentation/sign_in_with_apple`).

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
2. Sur un iPhone, build iOS qui contient le module (section 5) : écran de connexion → « Continuer avec Apple » →
   la session s'ouvre. Première connexion : compte créé, ou rapproché d'un compte existant de la même adresse.
3. Journal de l'API : aucune ligne « Apple : échange du code d'autorisation en échec » (clé mal collée, Apple
   injoignable ou réponse inattendue) ni « Apple : jeton de rafraîchissement non gardé » (écriture en base en échec).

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
  2. la suppression de compte qui révoque le jeton chez Apple (section 7).

## 6. Site

Le site lit `appleWebClientId` dans la session (`cm/src/session.tsx`, à partir de `apple_web_client_id`) ; la page
`/connexion` n'affiche pas de bouton Apple. `cm.chapote.fr` ouvre `/api/auth/apple` (routes d'authentification de
`cm/nginx.conf`) : l'app l'appelle sur cm.chapote.fr, comme Google.

## 7. Révocation et suppression de compte

À chaque connexion, tant que l'identité Apple n'en a pas, l'API échange le code d'autorisation contre un jeton de
rafraîchissement et le garde chiffré avec l'audience du jeton (identifiant de bundle ou Services ID) qui l'a obtenu
(`apple_identities`).
`revoke_refresh_token` (`api/src/services/apple_oauth.py`) révoque ce jeton chez Apple : la suppression d'un compte
qui a une identité Apple doit l'appeler. Aucune route de suppression de compte ne l'appelle.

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
- **503** : une des trois variables obligatoires manque côté API, ou `APPLE_CLIENT_IDS` est vide sans Services ID.
- **401 « Jeton Apple émis pour une autre application »** : l'identifiant de la build ou le Services ID n'est pas dans
  `APPLE_CLIENT_IDS` / `APPLE_WEB_SERVICE_ID`.
- **422 « Apple n'a pas transmis d'adresse e-mail vérifiée »** : première connexion sans adresse ; la personne se
  connecte avec son e-mail.
- **E-mails non reçus par une adresse `privaterelay.appleid.com`** : expéditeur non déclaré (section 3.E).
