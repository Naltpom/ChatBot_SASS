// Langue de l'interface : réglage de la personne (ou langue du navigateur) et langue imposée par l'adresse de la page.
// Sans dictionnaire ni import.meta.glob : testé par node --test (lang-state.test.ts).
//
// Choix de la langue : réglage « Langue » (Réglages → Préférences) : « Automatique » par défaut (français si le
// navigateur est en français, sinon anglais), enregistré sur le compte. Pages publiques qui ont une version anglaise :
// langue donnée par l'adresse (lang-path.ts, ou `?lang=` de public-pages.ts), sans changer le réglage.
import { pathLang } from '../../lang-path.ts'

export type Lang = 'fr' | 'en'
export type LangPref = 'system' | Lang

// Hors navigateur (pré-rendu du build, scripts/prerender.mjs) : français, quelle que soit la langue de la machine.
// Robots des moteurs de recherche (Googlebot se présente en en-US) : la version française, celle du HTML pré-rendu.
// Pas seulement « bot » : le test en direct de Search Console (Google-InspectionTool), GoogleOther,
// Google-Extended, Lighthouse / PageSpeed et les aperçus de liens n'ont pas ce mot.
const BOT = /bot|crawl|spider|slurp|lighthouse|google-|googleother|inspectiontool|headlesschrome|facebookexternalhit|embedly|preview/i
const nav = () => (typeof window !== 'undefined' && typeof navigator !== 'undefined' && !BOT.test(navigator.userAgent || '')
  && navigator.language) || 'fr-FR'
export const systemLang = (): Lang => (nav().toLowerCase().startsWith('fr') ? 'fr' : 'en')
export const resolve = (pref: LangPref | undefined | null): Lang => (pref === 'fr' || pref === 'en' ? pref : systemLang())

function initial(): Lang {
  try { return resolve(JSON.parse(localStorage.getItem('cm.appearance') || 'null')?.language) } catch { return systemLang() }
}
let lang: Lang = initial()
/** Langue imposée par l'adresse de la page ; le réglage `lang` n'est pas touché. */
let forced: Lang | null = typeof window !== 'undefined' ? pathLang(window.location.pathname) : null

export const getLang = (): Lang => forced ?? lang
/** Langue du réglage (ou du navigateur), sans celle qu'impose l'adresse de la page : celle que l'API enregistre. */
export const settingLang = (): Lang => (pinned ? 'fr' : lang)

// Hydratation d'une page pré-rendue (main.tsx) : réglage et locale du build (français, fr-FR ou en-US), pour un
// premier rendu identique au HTML ; les vrais ensuite.
let pinned = false
export function pinBuildSettings(on: boolean) { pinned = on }

/** `<html lang>` dans la langue affichée. */
export function showLang() {
  if (typeof document !== 'undefined') document.documentElement.lang = getLang()
}
// Au chargement, avant React : la langue de la page pré-rendue ou de l'app dès le premier affichage.
showLang()

/** Change la langue tout de suite (la page se recharge pour tout réafficher). */
export function applyLang(next: Lang, reload = true) {
  if (next === lang) return
  lang = next
  showLang()
  if (reload) window.location.reload()
}

/** Langue de la page affichée, d'après son adresse (ou son `?lang=`, `fromQuery`) : appelé par la coque pendant son
 *  rendu, avant celui des pages, pour que tout le rendu soit dans la même langue ; `<html lang>` suit par showLang()
 *  dans un effet de la coque. Les composants rendus au-dessus de la coque (fournisseurs) ne suivent pas : ils gardent
 *  la langue de leur dernier rendu. */
export function followPath(pathname: string, fromQuery: Lang | null = null) {
  forced = pathLang(pathname) ?? fromQuery
}

/** `fn` exécuté avec la langue `l` imposée (pré-rendu d'une page anglaise), puis la langue d'avant remise. */
export function withLang<T>(l: Lang, fn: () => T): T {
  const before = forced
  forced = l
  try { return fn() } finally { forced = before }
}

/** Locale des dates et nombres : celle du navigateur si elle est dans la langue choisie, sinon fr-FR / en-US. */
export function locale(): string {
  const n = pinned ? 'fr-FR' : nav()
  const l = getLang()
  return n.toLowerCase().startsWith(l) ? n : l === 'fr' ? 'fr-FR' : 'en-US'
}
