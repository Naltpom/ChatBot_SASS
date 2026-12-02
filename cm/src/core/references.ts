// FICHIER COPIÉ depuis shared/cm-core/references.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Références des publications et réponses par mot-clé (docs/CM.md « Références ») : règles communes au site (cm/) et
// à l'app (mobile/). Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et
// mobile/src/core/.
// Sans interface : clés citées dans un message ({pseudo}, {url_music}…), insertion d'une clé au curseur, contrôle d'une
// clé et d'une valeur (mêmes règles que le serveur : api/src/services/cm_references.py), lecture de l'état d'un
// commentaire pour une règle de mot-clé (`keyword.state`) et du « Traité MCP » (`agent`). Les textes rendus sont des
// clés françaises, traduites par l'appelant.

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
  | 'message_too_long' | 'unknown'
const STATE_KINDS: readonly KeywordStateKind[] = [
  'will_send', 'manual', 'missing_reference', 'reply_never', 'already_sent', 'queued', 'sent', 'failed', 'message_too_long',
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
/** Qui a traité : le nom du client (« routine », « claude »…) ; « human » = une personne via le site ou l'app (null :
 *  l'appelant affiche « une personne »). */
export const agentBy = (a: Pick<CommentAgent, 'by'>): string | null => (a.by && a.by !== 'human' ? a.by : null)
