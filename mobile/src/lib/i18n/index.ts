// Langue de l'app (français ou anglais), commune au site et à l'app (cm/src/i18n/index.ts : mêmes règles).
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')        → « New post » en anglais
//   t('{n} comptes', { n: 3 })       → « 3 accounts » ; {n} est remplacé dans les deux langues
// Traductions anglaises : src/i18n/en/*.ts (même clé = le texte français). Texte absent : affiché en français
// (`npm run i18n:check` liste les manquants).
// Choix : Réglages → Apparence → Langue (« Comme le téléphone » par défaut), enregistré sur le compte.
import common from '../i18n/en/common'
import part1 from '../i18n/en/part1'
import part2 from '../i18n/en/part2'
import part3 from '../i18n/en/part3'
import part4 from '../i18n/en/part4'
import part5 from '../i18n/en/part5'
import securite from '../i18n/en/security'
import notifications from '../i18n/en/notifications'
import partage from '../i18n/en/sharing'
import comptes from '../i18n/en/accounts'
import navigation from '../i18n/en/navigation'
import admin from '../i18n/en/admin'
import adminApp from '../i18n/en/admin-app'
import launch from '../i18n/en/launch'
import meta from '../i18n/en/meta'
import planningMenu from '../i18n/en/planning-menu'
import apps from '../i18n/en/apps'
import predictions from '../i18n/en/predictions'
import clip from '../i18n/en/clip'
import podcasts from '../i18n/en/podcasts'
import chain from '../i18n/en/chain'
import chainForm from '../i18n/en/chain-form'
import threadsKinds from '../i18n/en/threads-kinds'
import aiConnections from '../i18n/en/ai-connections'
import youtube from '../i18n/en/youtube'
import youtubePlanning from '../i18n/en/youtube-planning'
import postKinds from '../i18n/en/post-kinds'
import kindInfo from '../i18n/en/kind-info'
import applyOthers from '../i18n/en/apply-others'
import stats from '../i18n/en/stats'

export type Lang = 'fr' | 'en'
export type LangPref = 'system' | Lang

// Clip Maker en premier : un texte déjà traduit ailleurs dans l'app garde cette traduction.
const EN: Record<string, string> = { ...clip, ...common, ...part1, ...part2, ...part3, ...part4, ...part5,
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
