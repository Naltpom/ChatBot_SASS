// FICHIER COPIÉ depuis shared/cm-core/references.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Références des publications et réponses par mot-clé (docs/CM.md « Références ») : règles communes au site (cm/) et
// à l'app (mobile/). Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et
// mobile/src/core/.
// Sans interface : clés citées dans un message ({pseudo}, {url_music}…), insertion d'une clé au curseur, contrôle d'une
// clé et d'une valeur (mêmes règles que le serveur : api/src/services/cm_references.py), lecture de l'état d'un
// commentaire pour une règle de mot-clé (`keyword.state`) et du « Traité MCP » (`agent`), emplacements de références
// d'une fiche (état, effet d'une valeur manquante, tri, écriture). Les textes rendus sont des clés françaises, traduites
// par l'appelant ; les emplacements rendent des sortes, sans texte.

/** {pseudo} = la personne qui commente : jamais une référence. */
export const PSEUDO = 'pseudo'
/** Clé d'une référence : une lettre minuscule puis 1 à 39 lettres, chiffres ou « _ » (ex. url_music). */
export const REF_KEY_RE = /^[a-z][a-z0-9_]{1,39}$/
const PLACEHOLDER = /\{([a-z][a-z0-9_]{1,39})\}/g
export type RefKind = 'url' | 'text'
/** Valeur la plus longue acceptée par le serveur. */
export const REF_VALUE_MAX = 1000

/** Clés citées ({cle}) dans ces textes, dans l'ordre, sans doublon (pseudo compris). */
export function placeholders(texts: readonly (string | null | undefined)[]): string[] {
  const out: string[] = []
  for (const s of texts) for (const m of (s || '').matchAll(PLACEHOLDER)) if (!out.includes(m[1])) out.push(m[1])
  return out
}

/** Références citées (sans {pseudo}). */
export const refKeysOf = (texts: readonly (string | null | undefined)[]) => placeholders(texts).filter(k => k !== PSEUDO)

/** Clés citées qui ne sont ni {pseudo} ni une référence connue (le serveur refuse : 400 unknown_reference). */
export function unknownRefs(texts: readonly (string | null | undefined)[], known: readonly string[]): string[] {
  return refKeysOf(texts).filter(k => !known.includes(k))
}

/** Erreur d'une clé saisie : 'invalid' (forme), 'reserved' (pseudo) ; null si elle convient. */
export function refKeyError(key: string): 'invalid' | 'reserved' | null {
  const k = key.trim().toLowerCase()
  if (k === PSEUDO) return 'reserved'
  return REF_KEY_RE.test(k) ? null : 'invalid'
}

/** Erreur d'une valeur : 'too_long', 'not_url' (lien https:// sans espace attendu) ; null si elle convient (vide =
 *  effacer, toujours permis). */
export function refValueError(kind: RefKind, value: string): 'too_long' | 'not_url' | null {
  const v = value.trim()
  if (!v) return null
  if (v.length > REF_VALUE_MAX) return 'too_long'
  if (kind === 'url' && (!v.toLowerCase().startsWith('https://') || /\s/.test(v))) return 'not_url'
  return null
}

/** Valeurs à envoyer (PATCH /posts {references}) : seulement celles qui changent ; vide → null (effacée). */
export function refChanges(before: Readonly<Record<string, string>>, after: Readonly<Record<string, string>>): Record<string, string | null> {
  const out: Record<string, string | null> = {}
  for (const [k, raw] of Object.entries(after)) {
    const v = raw.trim()
    if (v === (before[k] || '').trim()) continue
    out[k] = v || null
  }
  return out
}

/** Insère `{key}` à la place de la sélection [start, end) ; renvoie le texte et la position du curseur après. */
export function insertKey(text: string, start: number, end: number, key: string): { text: string; caret: number } {
  const a = Math.max(0, Math.min(start, text.length)), b = Math.max(a, Math.min(end, text.length))
  const token = `{${key}}`
  return { text: text.slice(0, a) + token + text.slice(b), caret: a + token.length }
}

// ---- État d'un commentaire pour une règle de mot-clé (GET /inbox/comments → keyword.state)
export type KeywordStateKind =
  | 'will_send' | 'manual' | 'missing_reference' | 'reply_never' | 'already_sent' | 'queued' | 'sent' | 'failed'
  | 'message_too_long' | 'no_public_reply' | 'unknown'
const STATE_KINDS: readonly KeywordStateKind[] = [
  'will_send', 'manual', 'missing_reference', 'reply_never', 'already_sent', 'queued', 'sent', 'failed', 'message_too_long',
  'no_public_reply',
]
/** « missing_reference:url_music » → { kind: 'missing_reference', detail: 'url_music' } ; « failed:<erreur> » → l'erreur. */
export function keywordState(state: string | null | undefined): { kind: KeywordStateKind; detail: string | null } {
  const s = state || ''
  const i = s.indexOf(':')
  const head = i < 0 ? s : s.slice(0, i)
  const detail = i < 0 ? null : s.slice(i + 1) || null
  return { kind: (STATE_KINDS as readonly string[]).includes(head) ? head as KeywordStateKind : 'unknown', detail }
}

/** Raison d'un commentaire écarté par l'aperçu d'une règle (GET …/preview → skipped[].reason) : même lecture. */
export const skipReason = keywordState

// ---- « Traité MCP » (agent_* : client du jeton de service ou du MCP), séparé du statut « Traité interface »
export type AgentAction = 'flagged' | 'replied' | 'private_replied' | 'hidden' | 'skipped'
export interface CommentAgent { processed_at: string; by: string | null; action: AgentAction | string | null; note?: string | null }
/** Libellé français de la dernière action d'un agent (clé de traduction) ; action inconnue : null. */
export const AGENT_ACTION_LABEL: Readonly<Record<AgentAction, string>> = {
  flagged: 'étiqueté', replied: 'répondu', private_replied: 'réponse privée', hidden: 'masqué', skipped: 'rien à faire',
}
export function agentActionLabel(action: string | null | undefined): string | null {
  return action && action in AGENT_ACTION_LABEL ? AGENT_ACTION_LABEL[action as AgentAction] : null
}
/** Libellé (clé de traduction) d'un assistant du MCP utilisateur, noté `mcp:<personne>` : cet identifiant ne dit rien
 *  à la personne. */
export const AGENT_BY_ASSISTANT = 'Assistant IA'
/** Qui a traité : `AGENT_BY_ASSISTANT` pour un assistant du MCP utilisateur, sinon le nom du client (« routine »,
 *  « claude »…) ; « human » = une personne via le site ou l'app (null : l'appelant affiche « une personne »). */
export function agentBy(a: Pick<CommentAgent, 'by'>): string | null {
  if (!a.by || a.by === 'human') return null
  return a.by.startsWith('mcp:') ? AGENT_BY_ASSISTANT : a.by
}

// Emplacements de références d'une fiche (publication, média en ligne, ou comptes choisis à la création) et écriture de
// leurs valeurs en lot. `account` : « <plateforme>:@<pseudo> » ou « <plateforme>:<id> », comme `PUT /references/values` (`account`).
/** Où la valeur lue a été trouvée : la publication, sa publication principale (version d'essai), ou le média. */
export type RefSlotSource = 'post' | 'main' | 'media'
/** Règle de mot-clé visible du lecteur qui couvre un compte de la fiche et cite la clé ; `blocks` : sans valeur, aucune
 *  de ses variantes de message privé n'est utilisable. Seule liste limitée aux règles visibles du lecteur. */
export interface RefSlotRule { id: number; words: string[]; blocks: boolean }
export interface RefSlot {
  key: string
  label: string
  kind: RefKind
  value: string | null
  source: RefSlotSource | null
  rules: RefSlotRule[]
}
/** Où s'écrivent les valeurs de la fiche ; un média relié à une publication cm s'écrit sur la publication. */
export type RefWriteTarget =
  | { post_id: number; account?: never; media_id?: never }
  | { account: string; media_id: string; post_id?: never }
export interface RefSlots {
  /** Toutes les clés du tiroir, dans l'ordre du tiroir. */
  slots: RefSlot[]
  can_edit: boolean
  /** Au moins une règle du tiroir, visible du lecteur ou non, couvre un compte Instagram de la fiche. */
  read_by_rules: boolean
  /** null à la création : les valeurs partent avec la publication. */
  target: RefWriteTarget | null
  /** Le tiroir a au moins une règle, visible du lecteur ou non, qui cite une clé, même si aucune ne couvre les comptes
   *  de la fiche. */
  cited_by_rules: boolean
}
export type RefSlotsQuery = { org_id?: number | null } & (
  | { post_id: number; account?: never; media_id?: never; accounts?: never }
  | { account: string; media_id: string; post_id?: never; accounts?: never }
  | { accounts: readonly string[]; post_id?: never; account?: never; media_id?: never }
)

/** `accounts` vide donne `accounts=` : l'appelant ne demande pas les emplacements tant qu'aucun compte n'est choisi. */
export function refSlotsPath(q: RefSlotsQuery): string {
  const params: [string, string][] = q.post_id != null ? [['post_id', String(q.post_id)]]
    : q.media_id != null ? [['account', q.account], ['media_id', q.media_id]]
    : [['accounts', q.accounts.join(',')]]
  if (q.org_id != null) params.push(['org_id', String(q.org_id)])
  return `/api/cm/references/slots?${params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`
}
export const REF_VALUES_PATH = '/api/cm/references/values'

/** Élément de l'écriture en lot : une seule cible, `post_id`, `ref`, ou `account` + `media_id` ; `value` null = effacée. */
export interface RefValueItem {
  key: string
  value: string | null
  post_id?: number
  ref?: string
  account?: string
  media_id?: string
}
export interface RefValuesIn { org_id?: number | null; items: RefValueItem[] }
/** Résultat d'un élément, dans l'ordre des éléments (`index`) ; `posts` : publications écrites (cible `post_id` ou `ref`). */
export interface RefValueResult {
  index: number
  key: string
  ok: boolean
  changed: boolean
  error?: 'not_found' | 'forbidden' | 'invalid'
  message?: string
  posts?: number[]
}

export type RefSlotState = 'value' | 'inherited' | 'media' | 'missing'
export function slotState(slot: Pick<RefSlot, 'value' | 'source'>): RefSlotState {
  if (!slot.value?.trim()) return 'missing'
  return slot.source === 'main' ? 'inherited' : slot.source === 'media' ? 'media' : 'value'
}

/** Effet d'une valeur manquante sur les règles qui la citent : une règle bloquante suffit pour que rien ne parte.
 *  `words` : mots des règles en cause, dans l'ordre, sans doublon. */
export function slotEffect(slot: Pick<RefSlot, 'value' | 'source' | 'rules'>):
  { kind: 'nothing_sent' | 'variant_without_key'; words: string[] } | null {
  if (slotState(slot) !== 'missing' || !slot.rules.length) return null
  const blocking = slot.rules.filter(r => r.blocks)
  const rules = blocking.length ? blocking : slot.rules
  const words: string[] = []
  for (const r of rules) for (const w of r.words) if (!words.includes(w)) words.push(w)
  return { kind: blocking.length ? 'nothing_sent' : 'variant_without_key', words }
}

/** Clés citées par une règle, puis clés non citées qui ont une valeur, puis les autres (repliées) ; ordre reçu gardé. */
export function sortSlots<S extends Pick<RefSlot, 'value' | 'source' | 'rules'>>(slots: readonly S[]):
  { cited: S[]; withValue: S[]; others: S[] } {
  const out = { cited: [] as S[], withValue: [] as S[], others: [] as S[] }
  for (const s of slots) (s.rules.length ? out.cited : slotState(s) !== 'missing' ? out.withValue : out.others).push(s)
  return out
}

export const showRefsBlock = (featureOn: boolean | null | undefined, res: Pick<RefSlots, 'slots'> | null | undefined) =>
  !!featureOn && !!res && res.slots.length > 0

/** Le tiroir a des règles qui citent une clé, mais aucune ne lit cette fiche (ex. publication TikTok ou YouTube seule). */
export const noRuleReads = (res: Pick<RefSlots, 'read_by_rules' | 'cited_by_rules'>) => !res.read_by_rules && res.cited_by_rules

/** Erreurs de saisie par clé (clés de la fiche seulement) ; objet vide : l'envoi peut partir. */
export function slotsErrors(slots: readonly Pick<RefSlot, 'key' | 'kind'>[], draft: Readonly<Record<string, string>>):
  Record<string, 'too_long' | 'not_url'> {
  const out: Record<string, 'too_long' | 'not_url'> = {}
  for (const s of slots) {
    const err = refValueError(s.kind, draft[s.key] ?? '')
    if (err) out[s.key] = err
  }
  return out
}

/** Valeurs écrites sur la cible elle-même : une valeur héritée de la principale, ou lue sur le média quand la cible est
 *  la publication, n'y est pas ; l'effacer ne changerait rien sur le serveur. Sans cible (création) : aucune. */
export function ownValues(res: Pick<RefSlots, 'slots' | 'target'>): Record<string, string> {
  const out: Record<string, string> = {}
  if (!res.target) return out
  const own: RefSlotSource = res.target.post_id != null ? 'post' : 'media'
  for (const s of res.slots) if (s.source === own && s.value?.trim()) out[s.key] = s.value
  return out
}

/** Éléments de l'écriture en lot pour `refChanges(ownValues(res), draft)`, le brouillon partant de ces mêmes valeurs
 *  propres (une valeur héritée ou lue sur le média s'affiche à part) : vider une valeur propre l'efface, taper la valeur
 *  héritée l'écrit sur la cible. Résultat vide : ne pas appeler le PUT (le serveur refuse une liste vide, 422). */
export function valueItems(target: RefWriteTarget, changes: Readonly<Record<string, string | null>>): RefValueItem[] {
  const where = target.post_id != null ? { post_id: target.post_id } : { account: target.account, media_id: target.media_id }
  return Object.entries(changes).map(([key, value]) => ({ key, value, ...where }))
}
