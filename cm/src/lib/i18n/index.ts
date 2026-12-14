// Langue de l'interface (français ou anglais), commune au site et à l'app.
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')                    → « New post » en anglais
//   t('{n} comptes', { n: 3 })                   → « 3 accounts » ; {n} est remplacé dans les deux langues
// Les traductions anglaises sont dans i18n/en/*.ts (un fichier par partie du site, même clé = le texte français),
// réunies par i18n/en.ts et chargées par loadEn() avant tout affichage en anglais.
// Texte absent du dictionnaire : affiché en français (scripts : `npm run i18n:check` liste les manquants).
//
// Réglage, langue de l'adresse et locale : lang-state.ts.
import { getLang, type LangPref } from './lang-state.ts'

export {
  applyLang, followPath, getLang, locale, pinBuildSettings, resolve, settingLang, showLang, systemLang, withLang, type Lang,
  type LangPref,
} from './lang-state.ts'

let EN: Record<string, string> | null = null
let pending: Promise<void> | null = null

export const enLoaded = (): boolean => EN !== null

export function loadEn(): Promise<void> {
  pending ??= import('./en.ts').then(m => { EN = m.default }, e => { pending = null; throw e })
  return pending
}

// Modèles : une clé avec {nom} reconnaît aussi un texte déjà rempli (« Vidéo trop longue (3 min au plus). »
// trouve « Vidéo trop longue ({max} au plus). ») : utile pour les messages construits dans les fichiers de logique.
let patterns: [RegExp, string, string[]][] | null = null
const found = new Map<string, string | null>()
function lookup(fr: string): string | undefined {
  if (!EN) return undefined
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
  let s = getLang() === 'en' ? (lookup(fr) ?? fr) : fr
  if (vars) s = s.replaceAll(/\{(\w+)\}/g, (m, k) => (k in vars && vars[k] != null ? String(vars[k]) : m))
  return s
}

export const LANGS: { id: LangPref; label: string }[] = [
  { id: 'system', label: 'Automatique' }, { id: 'fr', label: 'Français' }, { id: 'en', label: 'English' },
]
