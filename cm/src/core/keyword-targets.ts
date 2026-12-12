// FICHIER COPIÉ depuis shared/cm-core/keyword-targets.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Réponses par mot-clé : ce que le formulaire d'une règle propose et exige (comptes, déclencheurs, textes), d'après
// les capacités que l'API annonce par réseau (GET /inbox/keyword-targets → platforms). Aucun réseau n'est nommé ici :
// un réseau s'ouvre aux mots-clés dès que l'API l'annonce. Codes seulement, les textes sont choisis par l'appelant.

/** Ce qui déclenche une règle : un commentaire, ou un message privé reçu. */
export type KeywordTrigger = 'comment' | 'dm'
export const KEYWORD_TRIGGERS: readonly KeywordTrigger[] = ['comment', 'dm']
/** Règle sans `triggers` (serveur qui ne l'envoie pas) : les commentaires seulement. */
export const DEFAULT_KEYWORD_TRIGGERS: readonly KeywordTrigger[] = ['comment']

/** Comment la règle répond : message privé (`messages` de la règle) ou réponse publique sous le commentaire
 *  (`public_replies`). */
export type KeywordChannel = 'dm' | 'public'
export const KEYWORD_CHANNELS: readonly KeywordChannel[] = ['dm', 'public']

/** Capacités d'un réseau : déclencheurs possibles, et canaux de réponse pour chacun. */
export interface KeywordPlatform { triggers: string[]; replies: { comment?: string[]; dm?: string[] } }
/** Réponse de GET /inbox/keyword-targets : comptes (« plateforme:id ») et groupes que je peux viser, capacités par
 *  réseau (absentes d'un serveur qui ne les envoie pas : aucun compte n'est alors proposé). */
export interface KeywordTargets { accounts: string[]; groups: number[]; platforms?: Record<string, KeywordPlatform> }

type Targets = KeywordTargets | null | undefined
interface AccountRef { platform: string; id: number }
interface GroupRef { id: number; accounts: readonly AccountRef[] }

/** Besoin d'un texte de la règle : exigé, proposé sans être exigé, ou sans effet pour cette sélection. */
export type KeywordTextNeed = 'required' | 'optional' | 'unused'
export interface KeywordTextNeeds {
  channels: Record<KeywordChannel, KeywordTextNeed>
  /** Ensembles de canaux dont au moins un texte doit être écrit (un réseau qui peut répondre de plusieurs façons). */
  anyOf: KeywordChannel[][]
}

/** Ce qui manque pour enregistrer : aucun compte ni groupe, aucun déclencheur qui puisse répondre, un texte exigé, ou
 *  aucun texte d'un ensemble `anyOf`. */
export type KeywordRuleProblem = 'no_target' | 'no_trigger' | 'dm_missing' | 'public_missing' | 'text_missing'

const isTrigger = (t: string): t is KeywordTrigger => (KEYWORD_TRIGGERS as readonly string[]).includes(t)
const platformOfKey = (key: string) => key.slice(0, Math.max(0, key.lastIndexOf(':')))
const keyOf = (a: AccountRef) => `${a.platform}:${a.id}`

/** Déclencheurs connus d'un réseau, dans l'ordre de KEYWORD_TRIGGERS ; réseau absent ou inconnu : aucun. */
export function platformTriggers(targets: Targets, platform: string): KeywordTrigger[] {
  const caps = targets?.platforms?.[platform]
  return caps ? KEYWORD_TRIGGERS.filter(t => caps.triggers.includes(t)) : []
}

/** Canaux de réponse d'un réseau pour un déclencheur, dans l'ordre de KEYWORD_CHANNELS. */
export function keywordChannels(targets: Targets, platform: string, trigger: KeywordTrigger): KeywordChannel[] {
  if (!platformTriggers(targets, platform).includes(trigger)) return []
  const list = targets?.platforms?.[platform]?.replies[trigger] ?? []
  return KEYWORD_CHANNELS.filter(c => list.includes(c))
}

/** Le réseau a-t-il au moins un déclencheur ? */
export const isKeywordPlatform = (targets: Targets, platform: string): boolean => platformTriggers(targets, platform).length > 0

/** Comptes d'un réseau à mots-clés (lecture des règles, droits non comptés). */
export const keywordCapableAccounts = <A extends AccountRef>(targets: Targets, accounts: readonly A[]): A[] =>
  accounts.filter(a => isKeywordPlatform(targets, a.platform))

/** Comptes à proposer dans le formulaire : réseau à mots-clés et compte que je peux viser. */
export function keywordAccounts<A extends AccountRef>(targets: Targets, accounts: readonly A[]): A[] {
  const allowed = new Set(targets?.accounts ?? [])
  return keywordCapableAccounts(targets, accounts).filter(a => allowed.has(keyOf(a)))
}

/** Comptes d'un groupe sur un réseau à mots-clés. */
export const keywordMembers = <A extends AccountRef>(targets: Targets, g: { accounts: readonly A[] }): A[] =>
  keywordCapableAccounts(targets, g.accounts)

/** Groupes à proposer : groupe que je peux viser et qui a au moins un compte sur un réseau à mots-clés. */
export function keywordGroups<G extends GroupRef>(targets: Targets, groups: readonly G[]): G[] {
  const allowed = new Set(targets?.groups ?? [])
  return groups.filter(g => allowed.has(g.id) && keywordMembers(targets, g).length > 0)
}

/** Réseaux à mots-clés d'une sélection (comptes « plateforme:id » et groupes choisis), sans doublon. */
export function selectionPlatforms(targets: Targets, accountKeys: readonly string[], groups: readonly GroupRef[]): string[] {
  const all = [...accountKeys.map(platformOfKey), ...groups.flatMap(g => g.accounts.map(a => a.platform))]
  return [...new Set(all)].filter(p => isKeywordPlatform(targets, p))
}

/** Déclencheurs proposables pour ces réseaux : ceux d'au moins un d'entre eux. */
export function keywordTriggers(targets: Targets, platforms: readonly string[]): KeywordTrigger[] {
  const offered = new Set(platforms.flatMap(p => platformTriggers(targets, p)))
  return KEYWORD_TRIGGERS.filter(t => offered.has(t))
}

/** Déclencheurs d'une règle lue (absents : DEFAULT_KEYWORD_TRIGGERS ; codes inconnus de ce front écartés). */
export const ruleTriggers = (triggers: readonly string[] | null | undefined): KeywordTrigger[] =>
  (triggers ?? DEFAULT_KEYWORD_TRIGGERS).filter(isTrigger)

/** Déclencheurs choisis encore possibles avec ces réseaux (un compte retiré peut emporter le sien). */
export const effectiveTriggers = (targets: Targets, platforms: readonly string[], chosen: readonly string[]): KeywordTrigger[] =>
  keywordTriggers(targets, platforms).filter(t => chosen.includes(t))

/** Textes à écrire pour ces réseaux et ces déclencheurs : un canal seul possible pour un réseau est exigé ; plusieurs
 *  canaux possibles demandent au moins l'un d'eux. */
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

/** Premier manque d'une règle à enregistrer, ou null. Textes vides ou blancs non comptés ; groupes : ceux choisis. */
export function keywordRuleProblem(targets: Targets, rule: {
  accounts: readonly string[]; groups: readonly GroupRef[]; triggers: readonly string[]
  messages?: readonly string[]; public_replies?: readonly string[]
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
  return null
}
