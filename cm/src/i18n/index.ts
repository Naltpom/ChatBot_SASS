// Langue de l'interface (français ou anglais), commune au site et à l'app.
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')                    → « New post » en anglais
//   t('{n} comptes', { n: 3 })                   → « 3 accounts » ; {n} est remplacé dans les deux langues
// Les traductions anglaises sont dans i18n/en/*.ts (un fichier par partie du site, même clé = le texte français),
// sous lesquelles passe le dictionnaire commun au site et à l'app (core/i18n-en.ts → EN_SHARED, shared/cm-core/).
// Texte absent du dictionnaire : affiché en français (scripts : `npm run i18n:check` liste les manquants).
//
// Le moteur (recherche, modèles {nom}, locale) est commun au site et à l'app : core/i18n.ts (shared/cm-core/).
// Ici, seulement ce qui tient au navigateur : langue du navigateur, réglage relu, rechargement au changement.
//
// Choix de la langue : réglage « Langue » (Réglages → Préférences) : « Automatique » par défaut (français si le
// navigateur est en français, sinon anglais), enregistré sur le compte.
import { langOfTag, langOptions, localeOf, makeT, resolveLang, type Lang, type LangPref, type Translate } from '../core/i18n.ts'
import { EN_SHARED } from '../core/i18n-en.ts'

export type { Lang, LangPref, Translate }

const files = import.meta.glob('./en/*.ts', { eager: true, import: 'default' }) as Record<string, Record<string, string>>
// Le dictionnaire propre du site passe sur le commun ; une surcharge doit être déclarée (`npm run i18n:check`).
const EN: Record<string, string> = { ...EN_SHARED, ...Object.assign({}, ...Object.values(files)) }

// Hors navigateur (pré-rendu du build, scripts/prerender.mjs) : français, quelle que soit la langue de la machine.
// Robots des moteurs de recherche (Googlebot se présente en en-US) : la version française, celle du HTML pré-rendu.
// Pas seulement « bot » : le test en direct de Search Console (Google-InspectionTool), GoogleOther,
// Google-Extended, Lighthouse / PageSpeed et les aperçus de liens n'ont pas ce mot.
const BOT = /bot|crawl|spider|slurp|lighthouse|google-|googleother|inspectiontool|headlesschrome|facebookexternalhit|embedly|preview/i
const nav = () => (typeof window !== 'undefined' && typeof navigator !== 'undefined' && !BOT.test(navigator.userAgent || '')
  && navigator.language) || 'fr-FR'
export const systemLang = (): Lang => langOfTag(nav())
export const resolve = (pref: LangPref | undefined | null): Lang => resolveLang(pref, systemLang())

function initial(): Lang {
  try { return resolve(JSON.parse(localStorage.getItem('cm.appearance') || 'null')?.language) } catch { return systemLang() }
}
let lang: Lang = initial()
if (typeof document !== 'undefined') document.documentElement.lang = lang

export const getLang = (): Lang => lang
/** Change la langue tout de suite (la page se recharge pour tout réafficher). */
export function applyLang(next: Lang, reload = true) {
  if (next === lang) return
  lang = next
  document.documentElement.lang = next
  if (reload) window.location.reload()
}

/** Le texte dans la langue choisie ; {nom} remplacés par les valeurs données (moteur commun : core/i18n.ts). */
export const t: Translate = makeT(EN, getLang)

/** Locale des dates et nombres : celle du navigateur si elle est dans la langue choisie, sinon fr-FR / en-US. */
export const locale = (): string => localeOf(nav(), lang)

/** Options du réglage « Langue » (règle commune, core/i18n.ts : noms de langue jamais traduits). */
export const langChoices = (): [LangPref, string][] => langOptions(t)
