// Application web installée (écran d'accueil iPhone et Android : public/manifest.webmanifest), sans React
// (testé dans pwa.test.ts). Sur iPhone et iPad, Safari ne donne les notifications (Web Push, iOS 16.4 et plus)
// qu'à Chapote CM ajouté à l'écran d'accueil et ouvert depuis son icône : dans un onglet, on l'explique au lieu
// de dire « pas disponible ».

/** iPhone, iPad ou iPod (l'iPad récent se présente comme un Mac : on le reconnaît à son écran tactile). */
export function isIosDevice(ua: string, maxTouchPoints = 0): boolean {
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1)
}

/** Ouvert depuis l'icône de l'écran d'accueil (fenêtre de l'app, sans barre d'adresse). */
export function isStandalone(): boolean {
  if (typeof window === 'undefined') return false
  try {
    if (window.matchMedia?.('(display-mode: standalone)').matches) return true
  } catch { /* navigateur ancien */ }
  return (navigator as Navigator & { standalone?: boolean }).standalone === true
}

/** Aide à afficher quand ce navigateur ne reçoit pas les notifications :
 *  `install` : iPhone / iPad dans un onglet → ajouter Chapote CM à l'écran d'accueil ;
 *  `update`  : iPhone / iPad déjà installé mais iOS trop ancien (avant 16.4) ;
 *  null      : rien de propre à l'iPhone (message habituel). */
export function iosPushHelp(o: { ios: boolean; standalone: boolean; supported: boolean }): 'install' | 'update' | null {
  if (!o.ios || o.supported) return null
  return o.standalone ? 'update' : 'install'
}

/** Même chose pour cet appareil. */
export function iosPushHelpHere(supported: boolean): 'install' | 'update' | null {
  if (typeof navigator === 'undefined') return null
  return iosPushHelp({ ios: isIosDevice(navigator.userAgent || '', navigator.maxTouchPoints || 0), standalone: isStandalone(), supported })
}
