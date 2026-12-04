// Une mise à jour ne va qu'aux apps de même version native : Expo Go (EXPO_GO=1) ou build de l'app.
// Firebase (notifications Android) : google-services.json hors dépôt, chemin donné par GOOGLE_SERVICES_JSON.
// PostHog : clé EXPO_PUBLIC_POSTHOG_KEY (variables EAS) ; sans elle, rien n'est envoyé.
// APP_VARIANT=preview : préversion installable à côté de la production (voir README, « Préversion installable à côté »).
const fs = require('fs')

const PREVIEW_ID = 'fr.chapote.cm.preview'

function googleServicesFile(preview) {
  // Le plugin Firebase refuse un fichier qui ne déclare pas le package de la build : la préversion a le sien.
  if (preview) return process.env.GOOGLE_SERVICES_JSON_PREVIEW || null
  return process.env.GOOGLE_SERVICES_JSON || (fs.existsSync(__dirname + '/google-services.json') ? './google-services.json' : null)
}

function asPreview(config) {
  const { backgroundImage, ...adaptiveIcon } = config.android.adaptiveIcon || {}
  return {
    ...config,
    name: 'Chapote CM Préversion',
    // Schéma propre : le retour de la connexion par le navigateur revient dans la préversion. La page d'invitation
    // de l'API ne vise que chapotecm:// : son bouton ouvre la production (dans la préversion, coller le lien).
    scheme: 'chapotecmpreview',
    ios: { ...config.ios, bundleIdentifier: PREVIEW_ID },
    android: {
      ...config.android,
      package: PREVIEW_ID,
      // Fond uni au lieu de l'image orange : les deux icônes se distinguent sur l'écran d'accueil.
      adaptiveIcon: { ...adaptiveIcon, backgroundColor: '#5E4AE3' },
      // Les assetlinks.json de chapote.fr et cm.chapote.fr ne déclarent que fr.chapote.cm : liens https non vérifiables.
      intentFilters: [],
    },
  }
}

module.exports = ({ config }) => {
  const preview = process.env.APP_VARIANT === 'preview'
  const android = { ...config.android }
  const file = googleServicesFile(preview)
  if (file) android.googleServicesFile = file
  else delete android.googleServicesFile
  const extra = { ...config.extra }
  // Préversion hors mesure d'audience : elle se mélangerait aux chiffres de la production.
  if (process.env.EXPO_PUBLIC_POSTHOG_KEY && !preview) extra.posthogKey = process.env.EXPO_PUBLIC_POSTHOG_KEY
  if (process.env.EXPO_PUBLIC_POSTHOG_DEV) extra.posthogDev = process.env.EXPO_PUBLIC_POSTHOG_DEV
  const result = { ...config, android, extra, runtimeVersion: process.env.EXPO_GO === '1' ? 'exposdk:58.0.0' : { policy: 'appVersion' } }
  return preview ? asPreview(result) : result
}
