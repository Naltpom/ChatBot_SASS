// FICHIER COPIÉ depuis shared/cm-core/socle/keyword-targets.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Formulaire d'une règle de mot-clé d'après les capacités que l'API annonce par réseau (GET /inbox/keyword-targets) :
// aucun réseau nommé, un réseau s'ouvre aux mots-clés dès que l'API l'annonce. Textes : clés françaises passées au
// `t` du projet, listées par KEYWORD_TEXTS.
import type { Translate } from './planning-actions.ts'
import { placeholders } from './references.ts'

export type KeywordTrigger = 'comment' | 'dm'
export const KEYWORD_TRIGGERS: readonly KeywordTrigger[] = ['comment', 'dm']
export const DEFAULT_KEYWORD_TRIGGERS: readonly KeywordTrigger[] = ['comment']

/** dm : `messages` de la règle ; public : `public_replies`. */
export type KeywordChannel = 'dm' | 'public'
export const KEYWORD_CHANNELS: readonly KeywordChannel[] = ['dm', 'public']

export interface KeywordPlatform { triggers: string[]; replies: { comment?: string[]; dm?: string[] } }
/** `platforms` absent (serveur plus ancien) : aucun compte n'est proposé. */
export interface KeywordTargets { accounts: string[]; groups: number[]; platforms?: Record<string, KeywordPlatform> }

type Targets = KeywordTargets | null | undefined
interface AccountRef { platform: string; id: number }
interface GroupRef { id: number; accounts: readonly AccountRef[] }

export type KeywordTextNeed = 'required' | 'optional' | 'unused'
export interface KeywordTextNeeds {
  channels: Record<KeywordChannel, KeywordTextNeed>
  anyOf: KeywordChannel[][]
}

export type KeywordRuleProblem =
  | 'no_target' | 'no_trigger' | 'dm_missing' | 'public_missing' | 'text_missing' | 'dm_needs_auto' | 'dm_plain_missing'

const isTrigger = (t: string): t is KeywordTrigger => (KEYWORD_TRIGGERS as readonly string[]).includes(t)
const platformOfKey = (key: string) => key.slice(0, Math.max(0, key.lastIndexOf(':')))
const keyOf = (a: AccountRef) => `${a.platform}:${a.id}`

export function platformTriggers(targets: Targets, platform: string): KeywordTrigger[] {
  const caps = targets?.platforms?.[platform]
  return caps ? KEYWORD_TRIGGERS.filter(t => caps.triggers.includes(t)) : []
}

export function keywordChannels(targets: Targets, platform: string, trigger: KeywordTrigger): KeywordChannel[] {
  if (!platformTriggers(targets, platform).includes(trigger)) return []
  const list = targets?.platforms?.[platform]?.replies[trigger] ?? []
  return KEYWORD_CHANNELS.filter(c => list.includes(c))
}

export const isKeywordPlatform = (targets: Targets, platform: string): boolean => platformTriggers(targets, platform).length > 0

/** Lecture des règles : droits non comptés. */
export const keywordCapableAccounts = <A extends AccountRef>(targets: Targets, accounts: readonly A[]): A[] =>
  accounts.filter(a => isKeywordPlatform(targets, a.platform))

export function keywordAccounts<A extends AccountRef>(targets: Targets, accounts: readonly A[]): A[] {
  const allowed = new Set(targets?.accounts ?? [])
  return keywordCapableAccounts(targets, accounts).filter(a => allowed.has(keyOf(a)))
}

export const keywordMembers = <A extends AccountRef>(targets: Targets, g: { accounts: readonly A[] }): A[] =>
  keywordCapableAccounts(targets, g.accounts)

export function keywordGroups<G extends GroupRef>(targets: Targets, groups: readonly G[]): G[] {
  const allowed = new Set(targets?.groups ?? [])
  return groups.filter(g => allowed.has(g.id) && keywordMembers(targets, g).length > 0)
}

export function selectionPlatforms(targets: Targets, accountKeys: readonly string[], groups: readonly GroupRef[]): string[] {
  const all = [...accountKeys.map(platformOfKey), ...groups.flatMap(g => g.accounts.map(a => a.platform))]
  return [...new Set(all)].filter(p => isKeywordPlatform(targets, p))
}

export function keywordTriggers(targets: Targets, platforms: readonly string[]): KeywordTrigger[] {
  const offered = new Set(platforms.flatMap(p => platformTriggers(targets, p)))
  return KEYWORD_TRIGGERS.filter(t => offered.has(t))
}

/** Codes inconnus de ce front écartés. */
export const ruleTriggers = (triggers: readonly string[] | null | undefined): KeywordTrigger[] =>
  (triggers ?? DEFAULT_KEYWORD_TRIGGERS).filter(isTrigger)

/** Un compte retiré peut emporter son déclencheur. */
export const effectiveTriggers = (targets: Targets, platforms: readonly string[], chosen: readonly string[]): KeywordTrigger[] =>
  keywordTriggers(targets, platforms).filter(t => chosen.includes(t))

/** Un canal seul possible pour un réseau est exigé ; plusieurs canaux possibles demandent au moins l'un d'eux. */
export function keywordTextNeeds(targets: Targets, platforms: readonly string[], triggers: readonly string[]): KeywordTextNeeds {
  const channels: Record<KeywordChannel, KeywordTextNeed> = { dm: 'unused', public: 'unused' }
  const anyOf: KeywordChannel[][] = []
  for (const p of platforms) {
    for (const t of effectiveTriggers(targets, [p], triggers)) {
      const set = keywordChannels(targets, p, t)
      if (set.length === 1) channels[set[0]] = 'required'
      else if (set.length > 1) {
        for (const c of set) if (channels[c] === 'unused') channels[c] = 'optional'
        if (!anyOf.some(s => s.length === set.length && s.every(c => set.includes(c)))) anyOf.push(set)
      }
    }
  }
  return { channels, anyOf }
}

export function keywordRuleProblem(targets: Targets, rule: {
  accounts: readonly string[]; groups: readonly GroupRef[]; triggers: readonly string[]
  messages?: readonly string[]; public_replies?: readonly string[]; auto?: boolean
}): KeywordRuleProblem | null {
  if (!rule.accounts.length && !rule.groups.length) return 'no_target'
  const platforms = selectionPlatforms(targets, rule.accounts, rule.groups)
  if (!effectiveTriggers(targets, platforms, rule.triggers).length) return 'no_trigger'
  const filled: Record<KeywordChannel, boolean> = {
    dm: (rule.messages ?? []).some(m => m.trim()),
    public: (rule.public_replies ?? []).some(m => m.trim()),
  }
  const needs = keywordTextNeeds(targets, platforms, rule.triggers)
  if (!KEYWORD_CHANNELS.some(c => needs.channels[c] !== 'unused')) return 'no_trigger'
  if (needs.channels.dm === 'required' && !filled.dm) return 'dm_missing'
  if (needs.channels.public === 'required' && !filled.public) return 'public_missing'
  if (needs.anyOf.some(set => !set.some(c => filled[c]))) return 'text_missing'
  if (rule.triggers.includes('dm')) {
    if (rule.auto === false) return 'dm_needs_auto'
    // Un message privé reçu ne donne ni le pseudo ni la publication.
    const msgs = (rule.messages ?? []).filter(m => m.trim())
    if (msgs.length && !msgs.some(m => !placeholders([m]).length)) return 'dm_plain_missing'
  }
  return null
}

const PROBLEM_TEXT: Record<KeywordRuleProblem, string> = {
  no_target: 'Choisissez les comptes ou les groupes où ce mot-clé s’applique.',
  no_trigger: 'Choisissez ce qui déclenche la réponse : commentaires ou messages privés reçus.',
  dm_missing: 'Écrivez le message privé.',
  public_missing: 'Écrivez la réponse publique.',
  text_missing: 'Écrivez le message privé ou la réponse publique.',
  dm_needs_auto: 'Les messages privés reçus n’ont pas de liste à contacter : cochez « Auto ».',
  dm_plain_missing: 'Pour les messages privés reçus, écrivez un message sans pseudo ni référence.',
}
export const keywordProblemText = (code: KeywordRuleProblem, t: Translate): string => t(PROBLEM_TEXT[code])

// Codes d'échec posés par le moteur ; une autre erreur est le message de la plateforme, affiché tel quel.
const ERROR_TEXT: Record<string, string> = {
  dm_window_closed: 'délai de réponse de la plateforme dépassé',
  quota: 'plafond d’envois atteint',
  reconnect_required: 'compte à reconnecter',
}
export const keywordErrorText = (error: string | null | undefined, t: Translate): string =>
  error && Object.hasOwn(ERROR_TEXT, error) ? t(ERROR_TEXT[error]) : error || t('Erreur')

export const KEYWORD_TEXTS: readonly string[] = [...Object.values(PROBLEM_TEXT), ...Object.values(ERROR_TEXT), 'Erreur']
