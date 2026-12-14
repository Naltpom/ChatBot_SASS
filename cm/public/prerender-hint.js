// Pages pré-rendues (scripts/prerender.mjs), avant React : l'apparence gardée sur ce navigateur (comme
// palette.ts) et, si une session est connue, html.cm-session : la vitrine propose d'ouvrir l'app à la place de
// la connexion (src/landing/accueil/accueil.css). Fichier externe : la CSP n'autorise pas les scripts en ligne.
(function () {
  var root = document.documentElement
  try {
    var a = JSON.parse(localStorage.getItem('cm.appearance') || 'null') || {}
    var p = a.palette || localStorage.getItem('cm.palette')
    if (p === 'ocean' || p === 'forest') root.setAttribute('data-palette', p)
    if (a.theme === 'light' || a.theme === 'dark') root.setAttribute('data-theme', a.theme)
    if (localStorage.getItem('cm.session') === '1') root.classList.add('cm-session')
  } catch (e) { /* stockage indisponible */ }
})()
