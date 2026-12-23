// Langue de l'app (français ou anglais), commune au site et à l'app (cm/src/lib/i18n/index.ts : mêmes règles).
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')        → « New post » en anglais
//   t('{n} comptes', { n: 3 })       → « 3 accounts » ; {n} est remplacé dans les deux langues
// Traductions anglaises : lib/i18n/en/*.ts et les i18n.en.ts de core/ (même clé = le texte français). Texte absent : affiché en français
// (`npm run i18n:check` liste les manquants).
// Choix : Réglages → Apparence → Langue (« Comme le téléphone » par défaut), enregistré sur le compte.
import common from './en/common'
import planning from './en/planning'
import onboarding from './en/onboarding'
import inbox from './en/inbox'
import assistant from './en/assistant'
import library from './en/library'
import settings from './en/settings'
import storage from './en/storage'
import keywords from './en/keywords'
import auth from './en/auth'
import securite from './en/security'
import notifications from './en/notifications'
import partage from './en/sharing'
import comptes from './en/accounts'
import navigation from './en/navigation'
import admin from './en/admin'
import adminApp from './en/admin-app'
import launch from './en/launch'
import meta from './en/meta'
import planningMenu from './en/planning-menu'
import apps from './en/apps'
import predictions from './en/predictions'
import clip from './en/clip'
import podcasts from './en/podcasts'
import chain from './en/chain'
import chainForm from './en/chain-form'
import threadsKinds from './en/threads-kinds'
import aiConnections from './en/ai-connections'
import youtube from './en/youtube'
import youtubePlanning from './en/youtube-planning'
import postKinds from './en/post-kinds'
import kindInfo from './en/kind-info'
import applyOthers from '../../core/apps/content/composer/i18n.en'
import stats from './en/stats'
import widgets from './en/widgets'

export type Lang = 'fr' | 'en'
export type LangPref = 'system' | Lang

// Widgets puis Clip Maker en premier : un texte déjà traduit ailleurs dans l'app garde cette traduction.
const EN: Record<string, string> = { ...widgets, ...clip, ...common, ...planning, ...onboarding, ...inbox, ...assistant, ...library, ...settings, ...storage, ...keywords, ...auth,
  ...securite, ...notifications, ...partage, ...comptes, ...navigation, ...admin, ...adminApp, ...launch, ...meta, ...planningMenu, ...apps, ...predictions, ...podcasts, ...chain, ...chainForm, ...threadsKinds, ...aiConnections, ...youtube, ...youtubePlanning, ...postKinds, ...kindInfo, ...applyOthers, ...stats }

// Langue du téléphone : donnée par ui/theme.tsx (expo-localization) au démarrage. Ce fichier n'importe rien de
// natif pour rester utilisable dans les tests (node --test), où tout est en français.
let device = 'fr-FR'
export function setDeviceTag(tag: string | null | undefined) { if (tag) device = tag }
const deviceTag = () => device
export const systemLang = (): Lang => (deviceTag().toLowerCase().startsWith('fr') ? 'fr' : 'en')
export const resolve = (pref: LangPref | null | undefined): Lang => (pref === 'fr' || pref === 'en' ? pref : systemLang())

let lang: Lang = systemLang()
export const getLang = (): Lang => lang
/** Appelé par ThemeProvider (choix relu ou changé) ; l'app se réaffiche entièrement (clé de langue). */
export function setLang(l: Lang) { lang = l }

// Modèles : une clé avec {nom} reconnaît aussi un texte déjà rempli (« Vidéo trop longue (3 min au plus). »
// trouve « Vidéo trop longue ({max} au plus). ») : utile pour les messages construits dans les fichiers de logique.
let patterns: [RegExp, string, string[]][] | null = null
const found = new Map<string, string | null>()
function lookup(fr: string): string | undefined {
  const hit = EN[fr]
  if (hit !== undefined) return hit
  if (found.has(fr)) return found.get(fr) ?? undefined
  if (!patterns) {
    patterns = []
    for (const [k, v] of Object.entries(EN)) {
      // Assez de texte fixe (12 caractères) : un modèle court (« {n} compte ») capterait n'importe quoi.
      if (!/\{\w+\}/.test(k) || k.replaceAll(/\{\w+\}/g, '').trim().length < 12) continue
      const names: string[] = []
      const rx = k.split(/(\{\w+\})/).map(p => {
        const m = /^\{(\w+)\}$/.exec(p)
        if (m) { names.push(m[1]); return '([\\s\\S]+?)' }
        return p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      }).join('')
      patterns.push([new RegExp(`^${rx}$`), v, names])
    }
  }
  for (const [rx, v, names] of patterns) {
    const m = rx.exec(fr)
    if (!m) continue
    const out = v.replaceAll(/\{(\w+)\}/g, (x, n) => { const i = names.indexOf(n); return i >= 0 ? (lookup(m[i + 1]) ?? m[i + 1]) : x })
    found.set(fr, out)
    return out
  }
  found.set(fr, null)
  return undefined
}

/** Le texte dans la langue choisie ; {nom} remplacés par les valeurs données. */
export function t(fr: string, vars?: Record<string, string | number | null | undefined>): string {
  let s = lang === 'en' ? (lookup(fr) ?? fr) : fr
  if (vars) s = s.replaceAll(/\{(\w+)\}/g, (m, k) => (k in vars && vars[k] != null ? String(vars[k]) : m))
  return s
}

/** Locale des dates et nombres : celle du téléphone si elle est dans la langue choisie, sinon fr-FR / en-US. */
export function locale(): string {
  const tag = deviceTag()
  return tag.toLowerCase().startsWith(lang) ? tag : lang === 'fr' ? 'fr-FR' : 'en-US'
}
