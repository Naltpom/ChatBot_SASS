// Page publique /types-de-publication, sans React (testée : types-publication-logic.test.ts) : une section par type de
// core/post-kinds.ts, et pour chacune toutes les plateformes du référentiel avec les phrases de `kindRules`, la même
// fonction que la fenêtre (i) du formulaire. La page ne dit pas ce qui est ouvert aujourd'hui : /fonctionnalites le dit.
import { isPlatform, type Platform, type PostKind } from '../core/platforms.ts'
import {
  BY_ACCOUNT, POST_KIND_ORDER, kindDescription, kindLabel, kindPlatforms, readableDuration, uploadRules,
  type KindRule, type RuleValue,
} from '../core/post-kinds.ts'

export type Translate = (text: string, values?: Record<string, string | number>) => string
export type FormatNumber = (n: number) => string

const KB = 1024
const MB = KB ** 2
const GB = KB ** 3
const SIZE_TEXTS = { gb: '{n} Go', mb: '{n} Mo', kb: '{n} Ko', b: '{n} o' } as const

/** Taille lisible en unités binaires, comme l'API : la plus grande unité atteinte, une décimale au plus. Les limites
 *  du référentiel tombent juste (1 Go, 300 Mo, 75 Ko) : une unité qui arrondirait (« 0,3 Go », « 0 Mo ») les fausserait. */
export function byteSize(bytes: number): { text: string; n: number } {
  for (const [text, unit] of [[SIZE_TEXTS.gb, GB], [SIZE_TEXTS.mb, MB], [SIZE_TEXTS.kb, KB]] as const) {
    if (bytes >= unit) return { text, n: Math.round((bytes / unit) * 10) / 10 }
  }
  return { text: SIZE_TEXTS.b, n: bytes }
}

function valueText(v: RuleValue, t: Translate, num: FormatNumber): string {
  if (v.unit === 'list') return v.value.join(', ')
  if (v.unit === 'sec') { const d = readableDuration(v.value); return t(d.text, { n: num(d.n) }) }
  if (v.unit === 'bytes') { const s = byteSize(v.value); return t(s.text, { n: num(s.n) }) }
  return num(v.value)
}

/** Une phrase de règle traduite ; `byAccount` : la limite réelle dépend du compte (mention à part, `BY_ACCOUNT`). */
export interface RuleLine { text: string; byAccount: boolean }

export function ruleLine(rule: KindRule, t: Translate, num: FormatNumber): RuleLine {
  const values = Object.fromEntries(Object.entries(rule.values).map(([k, v]) => [k, valueText(v, t, num)]))
  return { text: t(rule.text, values), byAccount: rule.byAccount }
}

export interface PlatformRules { platform: Platform; label: string; rules: RuleLine[] }
export interface KindSection { kind: PostKind; label: string; description: string; platforms: PlatformRules[] }

/** Sections dans l'ordre du référentiel ; libellés et descriptions restent des clés, traduites par la page. */
export function kindSections(t: Translate, num: FormatNumber): KindSection[] {
  return POST_KIND_ORDER.map(kind => ({
    kind,
    label: kindLabel(kind),
    description: kindDescription(kind),
    platforms: kindPlatforms(kind).flatMap(p => (isPlatform(p.platform)
      ? [{ platform: p.platform, label: p.label, rules: p.rules.map(r => ruleLine(r, t, num)) }]
      : [])),
  }))
}

/** Phrases de la ligne globale : taille d'un fichier envoyé à Chapote CM, tous types et réseaux confondus. */
export const uploadLines = (t: Translate, num: FormatNumber): RuleLine[] => uploadRules().map(r => ruleLine(r, t, num))

/** Textes passés à t() par variable, pour le test des traductions. */
export const pageTexts = (): string[] => [...Object.values(SIZE_TEXTS), BY_ACCOUNT]
