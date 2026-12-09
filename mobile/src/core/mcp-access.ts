// FICHIER COPIÉ depuis shared/cm-core/mcp-access.ts : ne le modifiez pas ici (node shared/sync.mjs).
// MCP utilisateur de cm, commun au site et à l'app : canal mcp des fonctionnalités (fiche d'une personne, réglages
// globaux), interrupteur global et « Connexions IA » de la personne. Contrat : docs/CM_MCP_UTILISATEUR.md. Sans
// interface ; les textes rendus sont en français, traduits par t() côté site et app (liste : MCP_ACCESS_TEXTS).
import { overrideChoice, type OverrideChoice } from './network-admin.ts'

/** D'où vient l'état au canal mcp : fermée dans l'app ou ouverte comme dans l'app (`app`), exception mcp de la
 *  personne (`user`), réglage global mcp (`default`). */
export type McpSource = 'app' | 'user' | 'default'
/** État canal mcp d'une fonctionnalité pour une personne. `override` et `note` : son exception mcp, gardée même quand
 *  l'app ferme la fonctionnalité ; `default` : réglage global mcp (null : suit l'app). */
export interface McpFeatureState {
  on: boolean; source: McpSource; override: boolean | null; note: string | null; default: boolean | null
}
/** « MCP disponible » d'une personne (jamais réglé : éteint, sans auteur ni date). */
export interface McpAccess { enabled: boolean; set_by_id: number | null; updated_at: string | null }
/** Interrupteur global du MCP (mode urgence), coupé par défaut. */
export interface McpGlobal { enabled: boolean; note: string | null; set_by_id: number | null; updated_at: string | null }
export type FeatureChannel = 'app' | 'mcp'

export const MCP_TOOL_APPS = ['content', 'community'] as const
export type McpToolApp = typeof MCP_TOOL_APPS[number]
export type McpLevel = 'read' | 'write'

export interface AiConnection {
  id: number; client_name: string | null; redirect_host: string | null; apps: Record<string, McpLevel>
  created_at: string | null; last_used_at: string | null; expires_at: string | null
}
/** `mcp_global_enabled` absent : serveur qui ne l'envoie pas, le MCP est alors ouvert. */
export interface AiConnections { mcp_enabled: boolean; mcp_global_enabled?: boolean; connections: AiConnection[] }
export interface AiJournalEntry {
  id: number; at: string | null; client: string | null; tool: string; status: 'ok' | 'error' | 'denied'
  error_code: string | null; duration_ms: number | null; items: number | null; object: string | null
}

// ---------- Adresses ----------
export const ADMIN_MCP_PATH = '/api/cm/admin/mcp'
export const adminUserMcpPath = (userId: number): string => `/api/cm/admin/users/${userId}/mcp`
const channelQuery = (channel?: FeatureChannel) => (channel === 'mcp' ? '?channel=mcp' : '')
export const adminFeaturePath = (key: string, channel?: FeatureChannel): string =>
  `/api/cm/admin/features/${encodeURIComponent(key)}${channelQuery(channel)}`
export const adminUserFeaturePath = (userId: number, key: string, channel?: FeatureChannel): string =>
  `/api/cm/admin/users/${userId}/features/${encodeURIComponent(key)}${channelQuery(channel)}`
export const aiConnectionsPath = (): string => '/api/cm/ai-connections'
export const aiConnectionPath = (id: number): string => `${aiConnectionsPath()}/${id}`
export function aiJournalPath(cursor?: string | number | null, limit?: number): string {
  const p = new URLSearchParams()
  if (cursor != null && cursor !== '') p.set('cursor', String(cursor))
  if (limit != null) p.set('limit', String(limit))
  const s = p.toString()
  return `${aiConnectionsPath()}/journal${s ? `?${s}` : ''}`
}

// ---------- Canal mcp d'une fonctionnalité ----------
/** Fermée dans l'app : le réglage mcp ne peut rien ouvrir. */
export const mcpLocked = (s: Pick<McpFeatureState, 'on' | 'source'>): boolean => s.source === 'app' && !s.on
export const mcpChoiceOf = (s: Pick<McpFeatureState, 'override'>): OverrideChoice => overrideChoice(s.override)

const MCP_LOCKED_TEXT = 'Fermée dans l’app : fermée aussi pour le MCP'
const MCP_SOURCE_TEXTS = {
  locked: MCP_LOCKED_TEXT,
  lockedKeptOn: `${MCP_LOCKED_TEXT} (exception MCP gardée : activée)`,
  lockedKeptOff: `${MCP_LOCKED_TEXT} (exception MCP gardée : désactivée)`,
  userOn: 'Exception MCP : activée pour cette personne',
  userOff: 'Exception MCP : désactivée pour cette personne',
  defaultOn: 'Réglage MCP global : activée pour tous',
  defaultOff: 'Réglage MCP global : désactivée pour tous',
  app: 'Comme dans l’app : activée',
} as const

/** Phrase qui dit d'où vient l'état mcp (texte et valeurs pour t()). */
export function mcpSourceText(s: Pick<McpFeatureState, 'on' | 'source' | 'override'>): [string, Record<string, string>] {
  const T = MCP_SOURCE_TEXTS
  if (mcpLocked(s)) return [s.override == null ? T.locked : s.override ? T.lockedKeptOn : T.lockedKeptOff, {}]
  if (s.source === 'user') return [s.on ? T.userOn : T.userOff, {}]
  if (s.source === 'default') return [s.on ? T.defaultOn : T.defaultOff, {}]
  return [T.app, {}]
}

/** « MCP par défaut » d'une fonctionnalité : suit l'app, ouvert ou fermé pour tous. */
export type McpDefaultChoice = 'app' | 'on' | 'off'
export const mcpDefaultChoice = (v: boolean | null | undefined): McpDefaultChoice => (v == null ? 'app' : v ? 'on' : 'off')
export const mcpDefaultValue = (c: McpDefaultChoice): boolean | null => (c === 'on' ? true : c === 'off' ? false : null)

// ---------- Connexions IA ----------
/** Rubrique « Connexions IA » : absente (404 de l'API, ou ni « MCP disponible » ni connexion), « MCP disponible »
 *  éteint pour la personne, MCP coupé pour tous, ou utilisable. L'état de la personne passe avant la coupure globale :
 *  rouvrir le MCP pour tous ne lui rendrait pas l'accès. */
export type AiConnectionsView = 'hidden' | 'user_off' | 'paused' | 'ready'
export function aiConnectionsView(r: AiConnections | null | undefined): AiConnectionsView {
  if (!r || (!r.mcp_enabled && r.connections.length === 0)) return 'hidden'
  if (!r.mcp_enabled) return 'user_off'
  return r.mcp_global_enabled === false ? 'paused' : 'ready'
}

/** Apps confiées à une connexion, Content puis Community, une app inconnue ensuite dans l'ordre reçu. */
export function connectionApps(c: Pick<AiConnection, 'apps'>): { app: string; level: McpLevel }[] {
  const known = MCP_TOOL_APPS.filter(a => a in c.apps)
  const others = Object.keys(c.apps).filter(a => !(MCP_TOOL_APPS as readonly string[]).includes(a))
  return [...known, ...others].map(app => ({ app, level: c.apps[app] }))
}

export const mcpConnectorUrl = (origin: string): string => `${origin.replace(/\/+$/, '')}/mcp`
export const claudeCodeCommand = (url: string): string => `claude mcp add --transport http cm ${url}`

const JOURNAL_ERROR_TEXT = new Map<string, string>([
  ['mcp_off', 'MCP non disponible pour ce compte'],
  ['mcp_global_off', 'MCP temporairement coupé pour tous'],
  ['waitlist', 'Compte en liste d’attente'],
  ['scope', 'Action non accordée à cette connexion'],
  ['app_off', 'App fermée aux assistants IA pour ce compte'],
  ['feature_off', 'Fonctionnalité fermée pour ce compte'],
])
/** Texte d'un code d'erreur du journal ; code inconnu : le code tel quel, que t() rend inchangé. */
export const journalErrorText = (code: string): string => JOURNAL_ERROR_TEXT.get(code) ?? code

/** Textes rendus par ce module, à traduire par le site et l'app. */
export const MCP_ACCESS_TEXTS: readonly string[] = [...Object.values(MCP_SOURCE_TEXTS), ...JOURNAL_ERROR_TEXT.values()]
