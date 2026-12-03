# Chapote CM — application mobile (Expo)

App Android / iOS (téléphones et tablettes) de cm.chapote.fr. Elle appelle la même API que le site
(`/api/cm/…`, `/api/tiktok/…`, `/api/youtube/…`, `/api/auth/…`) ; le site (`cm/`) n'est pas modifié.

## Connexion
- **Navigateur intégré** : page `https://cm.chapote.fr/api/cm/mobile/connect` (« Autoriser »), retour dans l'app
  avec un code à usage unique lié à un challenge PKCE (`src/lib/auth.ts`).
- **E-mail / mot de passe** (+ code de double authentification) : `/api/auth/login`, puis `/api/cm/mobile/devices`.
- L'appareil garde un jeton longue durée dans le coffre du téléphone (expo-secure-store) ; il obtient des sessions
  d'une heure (`/api/cm/mobile/refresh`) envoyées dans l'en-tête `Cookie` (`src/lib/http.ts`). Déconnexion et liste
  des appareils dans Réglages. Côté serveur : `api/src/routers/cm_mobile.py`.
- Comptes TikTok / Google / Instagram : connexions du site, ouvertes dans le navigateur (aucun changement sur les
  portails des plateformes).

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
Web (essai v2.cm.chapote.fr) : `docker build -f mobile/Dockerfile.web mobile` (export Expo web + nginx `nginx.web.conf`, service compose `cm-v2`), voir `docs/CM_ARCHI_WEB_APP.md` § 0 bis.

## Publier une version de test (Expo Go)
```bash
EXPO_TOKEN=… eas update --branch preview --environment preview --message "…" --non-interactive
```
`runtimeVersion` vaut `exposdk:58.0.0` pour qu'Expo Go (SDK 58) ouvre les mises à jour. Pour une build
(notifications Android, partage depuis la galerie, stores), passer à `{ "policy": "appVersion" }` et `eas build`.

## Nouvelle version sur le store
`src/lib/store-update.tsx` (module `expo-in-app-updates`) : peu après l'ouverture puis au retour dans l'app (1×/heure),
l'app demande au store s'il y a une version plus récente et affiche « Une mise à jour est disponible » + **Télécharger**.
- Android : téléchargement Google Play sans quitter l'app, puis installation et réouverture automatiques.
  Priorité 4 ou 5 dans la Play Console (« in-app update priority ») = mise à jour obligatoire (pas de « Plus tard »).
- iOS : la page App Store de l'app s'ouvre par-dessus l'app (Apple ne permet pas de télécharger ni de rouvrir l'app).
- « Plus tard » : plus proposée pendant 24 h. Ne marche que pour une app installée depuis le store (piste de test
  interne comprise) ; module natif, donc actif à partir de la prochaine build (désactivé sans erreur avant).

## Structure
- `src/app/` : écrans (expo-router). Onglets : Planning, Commentaires, + Publier, Stats, Bibliothèque.
- `src/lib/` : API (copie des appels du site), session, connexion, envoi en morceaux, notifications.
- `src/ui/` : thème clair / sombre (couleurs du site, réglage dans l'app), composants communs.
- `src/features/` : composants et logique propres à chaque partie, avec leurs tests.
