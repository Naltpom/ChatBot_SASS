// Deux zones sur cm.chapote.fr : la vitrine à la racine, l'app sous APP_BASE. Seul fichier qui connaît le préfixe :
// le routeur de l'app le reçoit en basename, donc le code de l'app, l'API, les e-mails, les notifications et l'app
// mobile n'écrivent que des chemins sans préfixe (/planning, /partage?invitation=…), que ces règles placent.
// Pur (testé : app-base.test.ts).

export const APP_BASE = '/app'

export type Zone = 'site' | 'app'

const underBase = (pathname: string) => pathname === APP_BASE || pathname.startsWith(`${APP_BASE}/`)

/** Zone de l'adresse ouverte, et l'adresse à afficher : un chemin d'app sans préfixe (lien d'un e-mail, d'une
 *  notification, retour OAuth enregistré chez un réseau) reçoit le préfixe ; une page de la vitrine reste telle quelle. */
export function openAddress(pathname: string, isSite: (path: string) => boolean): { zone: Zone; pathname: string } {
  if (underBase(pathname)) return { zone: 'app', pathname }
  return isSite(pathname) ? { zone: 'site', pathname } : { zone: 'app', pathname: `${APP_BASE}${pathname}` }
}

/** Chemin du routeur (sans préfixe) d'une adresse du navigateur, pour une adresse gardée puis rouverte par le routeur. */
export const routerPath = (pathname: string): string => underBase(pathname) ? pathname.slice(APP_BASE.length) || '/' : pathname

/** Adresse complète où partir quand un lien mène dans l'autre zone (chemin du routeur, sans préfixe), sinon null.
 *  Dans l'app, `/` est l'accueil de l'app. */
export function zoneExit(zone: Zone, path: string, isSite: (path: string) => boolean): string | null {
  if (zone === 'site') return isSite(path) ? null : `${APP_BASE}${path}`
  return path !== '/' && isSite(path) ? path : null
}
