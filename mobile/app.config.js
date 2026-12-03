// Version du code natif : Expo Go (EXPO_GO=1, mises à jour de test) ou build de l'app (connexion Google
// native, notifications Android, partage). Une mise à jour ne va qu'aux apps de même version native.
// Firebase (« chapote-cm-push », notifications Android) : fichier google-services.json hors dépôt, donné par
// la variable GOOGLE_SERVICES_JSON (chemin) au moment de la build ; sans lui, pas de notifications Android.
// Mesure d'audience (PostHog, src/lib/analytics.ts) : clé du projet donnée par EXPO_PUBLIC_POSTHOG_KEY (variables EAS
// de l'environnement de la build ou de la mise à jour) ; sans elle, rien n'est envoyé. EXPO_PUBLIC_POSTHOG_DEV=1 :
// mesure aussi en développement et pour le staff (essais).
const fs = require('fs')
module.exports = ({ config }) => {
  const android = { ...config.android }
  const file = process.env.GOOGLE_SERVICES_JSON || (fs.existsSync(__dirname + '/google-services.json') ? './google-services.json' : null)
  if (file) android.googleServicesFile = file
  else delete android.googleServicesFile
  const extra = { ...config.extra }
  if (process.env.EXPO_PUBLIC_POSTHOG_KEY) extra.posthogKey = process.env.EXPO_PUBLIC_POSTHOG_KEY
  if (process.env.EXPO_PUBLIC_POSTHOG_DEV) extra.posthogDev = process.env.EXPO_PUBLIC_POSTHOG_DEV
  return { ...config, android, extra, runtimeVersion: process.env.EXPO_GO === '1' ? 'exposdk:58.0.0' : { policy: 'appVersion' } }
}
