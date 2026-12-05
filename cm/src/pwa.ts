// Sur iPhone et iPad, Safari ne donne le Web Push (iOS 16.4 et plus) qu'au site ajouté à l'écran d'accueil et ouvert
// depuis son icône : dans un onglet, on explique comment l'installer au lieu de dire « non disponible ».

/** L'iPad récent se présente comme un Mac : on le reconnaît à son écran tactile. */
export function isIosDevice(ua: string, maxTouchPoints = 0): boolean {
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1)
}

/** Chrome, Firefox, Edge, Opera et les navigateurs intégrés d'iOS gardent « Safari/ » dans leur UA : on les exclut. */
export function isIosSafari(ua: string): boolean {
  return /Version\/[\d.]+.*Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA\/|FBAN|FBAV|Instagram/.test(ua)
}

/** Ouvert depuis l'icône de l'écran d'accueil (fenêtre de l'app, sans barre d'adresse). */
export function isStandalone(): boolean {
  if (typeof window === 'undefined') return false
  try {
    if (window.matchMedia?.('(display-mode: standalone)').matches) return true
  } catch {
    // matchMedia absent ou requête refusée : seul navigator.standalone (Safari iOS) peut encore répondre.
  }
  return typeof navigator !== 'undefined' && (navigator as Navigator & { standalone?: boolean }).standalone === true
}

/** `install` : onglet Safari ; `open-in-safari` : onglet d'un autre navigateur ; `update` : installé, iOS avant 16.4. */
export type IosPushHelp = 'install' | 'open-in-safari' | 'update'

export function iosPushHelp(o: { ios: boolean; safari: boolean; standalone: boolean; supported: boolean }): IosPushHelp | null {
  if (!o.ios || o.supported) return null
  // L'UA d'une app installée n'a pas toujours le jeton Safari : standalone se teste en premier.
  if (o.standalone) return 'update'
  return o.safari ? 'install' : 'open-in-safari'
}

export function iosPushHelpHere(supported: boolean): IosPushHelp | null {
  if (typeof navigator === 'undefined') return null
  const ua = navigator.userAgent || ''
  return iosPushHelp({
    ios: isIosDevice(ua, navigator.maxTouchPoints || 0),
    safari: isIosSafari(ua),
    standalone: isStandalone(),
    supported,
  })
}
