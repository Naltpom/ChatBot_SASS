// Écran de lancement d'Android 12 et plus : sans image imposée, le système montre l'icône par laquelle l'app a été
// ouverte, donc celle choisie (orange, bleu océan, vert forêt) et non toujours l'orange. L'image de
// expo-splash-screen reste pour Android 11 et moins, dont l'écran de lancement ne reprend pas l'icône.
// Placé avant expo-splash-screen dans app.json : ce plugin s'applique après lui, sur le style qu'il a écrit.
const { withAndroidStyles } = require('expo/config-plugins')

const NAME = 'android:windowSplashScreenAnimatedIcon'

module.exports = function withSplashIcon(config) {
  return withAndroidStyles(config, cfg => {
    const style = cfg.modResults.resources.style?.find(s => s.$.name === 'Theme.App.SplashScreen')
    if (style) style.item = [...(style.item || []).filter(i => i.$.name !== NAME), { $: { name: NAME }, _: '@null' }]
    return cfg
  })
}
