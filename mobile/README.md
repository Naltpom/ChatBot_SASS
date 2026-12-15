# Chapote CM — application mobile (Expo)

App Android / iOS (téléphones et tablettes) de cm.chapote.fr. Elle appelle la même API que le site
(`/api/cm/…`, `/api/tiktok/…`, `/api/youtube/…`, `/api/auth/…`) ; le site (`cm/`) n'est pas modifié.

## Connexion
- **Navigateur intégré** : page `https://cm.chapote.fr/api/cm/mobile/connect` (« Autoriser »), retour dans l'app
  avec un code à usage unique lié à un challenge PKCE (`src/lib/auth.ts`).
- **E-mail / mot de passe** (+ code de double authentification) : `/api/auth/login`, puis `/api/cm/mobile/devices`.
- L'appareil garde un jeton longue durée dans le coffre du téléphone (expo-secure-store) ; il obtient des sessions
  d'une heure (`/api/cm/mobile/refresh`) envoyées dans l'en-tête `Cookie` (`src/lib/http.ts`). Déconnexion et liste
  des appareils dans Réglages. Côté serveur : `api/src/cm/apps/espace/mobile/router.py`.
- Comptes TikTok / Google / Instagram : connexions du site, ouvertes dans le navigateur (aucun changement sur les
  portails des plateformes).

## Administration (admins de CM)
Réglages → **Administration** (ligne visible seulement pour un admin de CM ; l'API refuse les autres) : les mêmes
rubriques que cm.chapote.fr/admin, mêmes routes `/api/cm/admin/…` (`src/lib/api-admin.ts`, écrans `src/app/admin/`,
règles testées `src/apps/admin/logic.ts`) : tableau de bord, user stories (liste, fiche, état et priorité,
commentaires, historique, création), nouveautés de « Quoi de neuf », utilisateurs (accès, rôle d'admin, exceptions et
réglage global des fonctionnalités), diffusion par plateforme, niveaux des notifications, textes légaux (brouillon,
publication), RGPD. Proto Cut s'ouvre sur le site (lien connecté au même compte).
- **Re-vérification** : la session du téléphone n'a pas la marque « second facteur » ; à la première réponse 403
  `twofa_session_required`, la fenêtre « Confirmez que c'est vous » (`src/apps/espace/settings/stepup.tsx`) demande le code de
  l'application, un code de secours ou l'empreinte de ce téléphone, puis `POST /api/cm/mobile/step-up` rend une session
  vérifiée d'une heure (le renouvellement suivant la retire) et l'appel est relancé.
- Démo web : `?demo=admin` (ajouter `&stepup=1` pour la fenêtre de re-vérification) ; captures dans `docs/captures/cm-mobile-admin/`.

## Notifications
Vidéo publiée, échec, brouillon TikTok, nouveaux commentaires (`api/src/services/cm_push.py`, Expo Push).
Réglables par téléphone dans Réglages. Android dans Expo Go : pas de notifications distantes (build nécessaire).

## Développer
```bash
cd mobile
npm install
npx expo start          # Expo Go
npm run typecheck       # TypeScript
npm test                # logique pure (node --test)
```

## Publier une version de test (Expo Go)
```bash
EXPO_GO=1 EXPO_TOKEN=… eas update --branch preview --environment preview --message "…" --non-interactive
```
`runtimeVersion` vaut `{ policy: 'appVersion' }` (`app.config.js`) : une mise à jour ne va qu'aux builds de même
`version`. `EXPO_GO=1` le passe à `exposdk:58.0.0` pour qu'Expo Go (SDK 58) ouvre la mise à jour.

## Nouvelle version sur le store
`src/lib/store-update.tsx` (module `expo-in-app-updates`) : peu après l'ouverture puis au retour dans l'app (1×/heure),
l'app demande au store s'il y a une version plus récente et affiche « Une mise à jour est disponible » + **Télécharger**.
- Android : téléchargement Google Play sans quitter l'app, puis installation et réouverture automatiques.
  Priorité 4 ou 5 dans la Play Console (« in-app update priority ») = mise à jour obligatoire (pas de « Plus tard »).
- iOS : la page App Store de l'app s'ouvre par-dessus l'app (Apple ne permet pas de télécharger ni de rouvrir l'app).
- « Plus tard » : plus proposée pendant 24 h. Ne marche que pour une app installée depuis le store (piste de test
  interne comprise) ; module natif, donc actif à partir de la prochaine build (désactivé sans erreur avant).

## Préversion installable à côté
Google Play n'installe qu'une app par package : pour comparer deux versions sur le même téléphone, la préversion est une
2ᵉ app Android, `fr.chapote.cm.preview` (« Chapote CM Préversion », icône à fond violet), construite avec `APP_VARIANT=preview`
(`app.config.js`, profil `preview-store` d'`eas.json`). Même projet EAS ; mises à jour sur son propre canal `preview-store`.
```bash
APP_VARIANT=preview eas build -p android --profile preview-store --auto-submit
APP_VARIANT=preview eas update --channel preview-store --environment preview --message "…" --non-interactive
```
`eas update` ne lit pas l'`env` du profil de build : sans `APP_VARIANT=preview` tapé dans la commande, une mise à jour
porterait la config de la production. Le retour de connexion et l'absence de PostHog n'en dépendent pas : ils suivent
l'identifiant natif de la build (`Application.applicationId`, `src/lib/session-logic.ts`).
Différences de la préversion : schéma `chapotecmpreview`, aucun lien https (pas d'intent filter), pas de PostHog,
Firebase par `GOOGLE_SERVICES_JSON_PREVIEW` (sans lui, pas de notifications Android). Les deux apps s'enregistrent comme
deux appareils : couper « Recevoir ici » sur l'une pour ne pas recevoir chaque notification en double.
La connexion par le navigateur revient dans l'app qui l'a demandée (`chapotecmpreview://auth`, accepté par
`api/src/cm/apps/espace/mobile/router.py`). Restent partagés avec la production : les invitations (`chapotecm://join`) et les liens
vérifiés `/…/callback`, `/reset-password` et `/api/cm/join`, qu'Android ouvre dans la production. Les connexions de
plateformes (TikTok, YouTube, Instagram, Drive) lancées depuis la préversion ne sont pas prises en charge.

**À faire hors du dépôt** :
- Play Console : app « Chapote CM Préversion » (`fr.chapote.cm.preview`), testeurs de la piste « Test interne »,
  déclarations demandées, **premier AAB envoyé à la main** (l'envoi par EAS ne marche qu'ensuite) ; l'envoi reste en
  brouillon (`releaseStatus: draft`), à déployer depuis la Console. Relever SHA-1 et SHA-256 de la clé de signature
  (Intégrité de l'application → Signature de l'application).
- EAS : `eas credentials` pour `fr.chapote.cm.preview` (keystore d'envoi, clé de compte de service FCM V1).
- Firebase (« chapote-cm-push ») : app Android `fr.chapote.cm.preview`, son `google-services.json` en variable fichier
  `GOOGLE_SERVICES_JSON_PREVIEW` de l'environnement EAS `preview`.
- Google Cloud (client `55021064822`) : client OAuth **Android** `fr.chapote.cm.preview` avec le SHA-1 de la clé de
  signature Play (sans lui, la connexion Google échoue).
- Passkeys : l'API n'accepte que les empreintes de `CM_ANDROID_CERT_SHA256` (`api/src/cm/apps/espace/passkey/router.py` ; sans
  la variable, sa liste par défaut, celle de `fr.chapote.cm`) et `app/public/.well-known/assetlinks.json` ne déclare
  que `fr.chapote.cm`. Pour la connexion par passkey dans la préversion : `CM_ANDROID_CERT_SHA256` avec les SHA-256 de
  la production et de la préversion (la variable remplace la liste par défaut), et une entrée `fr.chapote.cm.preview`
  (`get_login_creds`) dans ce fichier.
- Pour ouvrir les liens https dans la préversion : ajouter `fr.chapote.cm.preview` et ses SHA-256 en 2ᵉ entrée des
  `assetlinks.json` de chapote.fr et cm.chapote.fr, puis lui rendre les intent filters de la production dans
  `app.config.js`.
- iOS : hors préversion tant qu'il n'y a ni App ID, ni app App Store Connect, ni client OAuth iOS dédiés.

## Mesure d'audience (PostHog)
`src/lib/analytics.ts` (règles testées : `analytics-logic.ts`) : PostHog, serveur UE (`https://eu.i.posthog.com`), mêmes noms
d'événements que le site, pour le bilan quotidien de la routine.
- **Clé** : variable `EXPO_PUBLIC_POSTHOG_KEY` (clé de projet `phc_…`), lue par `app.config.js` (`extra.posthogKey`). À créer dans
  les variables d'environnement EAS du projet (expo.dev → projet → Environment variables), pour les environnements `preview` et
  `production` d'`eas.json` (builds et `eas update --environment …`), visibilité « Plain text » (la clé est publique).
  Sans clé : rien n'est envoyé. Rien en développement (`__DEV__`), ni dans la version web de démonstration, ni pour le staff de la
  bêta (comme le site), sauf `EXPO_PUBLIC_POSTHOG_DEV=1` (essais).
- **Anonyme, rien sur l'appareil** : persistance en mémoire (un nouvel anonyme à chaque ouverture), pas d'identify ni de profil
  de personne, pas de capture des touches, pas de film des sessions, pas de suivi des erreurs ni des notifications par PostHog.
  Jamais de texte saisi, d'e-mail, de pseudo, de nom ni de jeton ; chemins sans identifiant (`/post/:id`). Pas de consentement à demander.
- **Événements** : `$screen` (un par changement de route), ouverture / arrière-plan / retour de l'app (PostHog), `connexion` {methode},
  `inscription_terminee` {methode}, `liste_attente_action` {action : modifier, effacer, deconnexion, contact}, `liste_attente_question` {ecran}, `liste_attente_ticket`,
  `compte_connexion_debut` / `compte_connecte` / `compte_connexion_echec` {plateforme, raison}, `video_programmee` {plateformes, nb},
  `brouillon_cree`, `commentaire_repondu`, `partage_recu`, `notification_ouverte` {type}, `erreur_api` {chemin, statut} (5xx et réseau,
  client HTTP central `src/lib/http.ts`). Propriétés communes : `plateforme: 'app'`, `os`, `version_app`.
- Paquet `posthog-react-native` en JavaScript seul (ses dépendances Expo sont déjà dans l'app) : passe par une mise à jour OTA.
- **À faire par Nathan, fiches des stores** : App Store Connect → Confidentialité de l'app : « Données d'utilisation → Interactions
  avec le produit » (Usage Data / Product Interaction), utilisées pour l'analyse, **non liées à l'identité**, **pas de pistage** ;
  Google Play Console → Sécurité des données : « Activité dans l'application » (interactions avec l'app), **collectée**,
  **non partagée**, finalité « Analyse ».

## Structure
- `src/app/` : routes minces (expo-router) qui réexportent les écrans. Onglets : Planning, Commentaires, + Publier, Stats, Bibliothèque.
- `src/lib/` : API (copie des appels du site), session, connexion, envoi en morceaux, notifications.
- `src/ui/` : thème clair / sombre (couleurs du site, réglage dans l'app), composants communs, dont `List`
  (`src/ui/list.tsx`) pour les listes longues, sur `@shopify/flash-list` v2, paquet en JavaScript seul (aucun code
  natif) : passe par une mise à jour OTA, sans build pour les stores.
- `src/apps/<app>/<feature>/` : écrans, composants et logique de chaque app (et des zones espace, admin, accueil), avec leurs tests ; `src/shell/` : coque (barre d’onglets, lanceur).
