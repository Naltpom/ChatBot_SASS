// Règles de Réglages → Connexions IA, sans React (testées : ai-connections-logic.test.ts) : présence de la rubrique,
// ligne d'état du sommaire, libellés d'une connexion et d'une entrée du journal, pages du journal. Les textes rendus
// sont des clés françaises, traduites par t() dans la page (liste : AI_CONNECTIONS_TEXTS).
import { APPS, type AppId } from '../../core/apps.ts'
import {
  aiConnectionsView, claudeCodeCommand, connectionApps, journalErrorText, mcpConnectorUrl,
  type AiConnection, type AiConnections, type AiConnectionsView, type AiJournalEntry, type McpLevel,
} from '../../core/mcp-access.ts'

/** Texte à traduire et ses valeurs, pour t(). */
export type Text = [string, Record<string, string | number>]

export const JOURNAL_PAGE = 20

/** État de la rubrique dans les Réglages : `failed` (lecture impossible hors 404) garde la page ouverte pour y
 *  montrer l'erreur, sans ligne dans le sommaire. */
export interface McpStatus { view: AiConnectionsView; count: number; failed?: boolean }
export const mcpStatusOf = (r: AiConnections | null): McpStatus =>
  ({ view: aiConnectionsView(r), count: r?.connections.length ?? 0 })
export const MCP_STATUS_FAILED: McpStatus = { view: 'hidden', count: 0, failed: true }

export const inSummary = (s: McpStatus | null): boolean => s != null && s.view !== 'hidden'
/** Ouverture de /reglages/connexions-ia : attendre la réponse, renvoyer au sommaire, ou afficher. */
export function sectionGate(s: McpStatus | null): 'wait' | 'away' | 'show' {
  if (s == null) return 'wait'
  return s.view === 'hidden' && !s.failed ? 'away' : 'show'
}

const STATUS = {
  paused: 'MCP temporairement coupé pour tous',
  userOff: 'MCP non disponible pour ce compte',
  none: 'Aucune connexion',
  one: '1 connexion',
  many: '{n} connexions',
} as const
/** Ligne d'état du sommaire ; null : pas de ligne. */
export function summaryLine(s: McpStatus | null): Text | null {
  if (!s || s.view === 'hidden') return null
  if (s.view === 'paused') return [STATUS.paused, {}]
  if (s.view === 'user_off') return [STATUS.userOff, {}]
  if (s.count === 0) return [STATUS.none, {}]
  return s.count === 1 ? [STATUS.one, {}] : [STATUS.many, { n: s.count }]
}

/** Adresse du connecteur et commande Claude Code, copiées telles quelles. */
export function connectorTexts(origin: string): { url: string; command: string } {
  const url = mcpConnectorUrl(origin)
  return { url, command: claudeCodeCommand(url) }
}

const NO_NAME = 'Assistant sans nom'
const LOOPBACK = 'Une application de cet ordinateur ({host})'
const LOOPBACK_RE = /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i
export const connectionName = (c: Pick<AiConnection, 'client_name'>): Text =>
  c.client_name?.trim() ? [c.client_name.trim(), {}] : [NO_NAME, {}]
/** Hôte de retour ; la boucle locale est un programme de l'ordinateur de la personne (Claude Code). */
export function hostLabel(host: string | null): Text | null {
  if (!host) return null
  return LOOPBACK_RE.test(host) ? [LOOPBACK, { host }] : [host, {}]
}

const LEVEL: Record<McpLevel, string> = { read: 'Lecture seule', write: 'Lecture et actions' }
const isAppId = (a: string): a is AppId => Object.hasOwn(APPS, a)
/** Apps confiées et leur niveau (clé à traduire) : « Content Manager », « Lecture seule ». */
export function appLines(c: Pick<AiConnection, 'apps'>): { app: string; name: string; level: string }[] {
  return connectionApps(c).map(({ app, level }) => ({ app, name: isAppId(app) ? APPS[app].name : app, level: LEVEL[level] ?? level }))
}

type Tone = 'ok' | 'warn' | 'danger' | 'muted'
const JOURNAL_STATUS: Record<AiJournalEntry['status'], { label: string; tone: Tone }> = {
  ok: { label: 'Réussi', tone: 'ok' },
  error: { label: 'Erreur', tone: 'danger' },
  denied: { label: 'Refusé', tone: 'warn' },
}
/** Statut d'un appel ; valeur inconnue : le texte reçu, en gris. */
export const journalStatus = (s: string): { label: string; tone: Tone } =>
  JOURNAL_STATUS[s as AiJournalEntry['status']] ?? { label: s, tone: 'muted' }
export const journalError = (e: Pick<AiJournalEntry, 'error_code'>): string | null =>
  e.error_code ? journalErrorText(e.error_code) : null

const MS = '{n} ms'
const SECONDS = '{n} s'
export function durationLabel(ms: number | null): Text | null {
  if (ms == null) return null
  return ms < 1000 ? [MS, { n: Math.round(ms) }] : [SECONDS, { n: (ms / 1000).toFixed(1) }]
}

/** Page suivante du journal ajoutée à la liste, sans doublon (une entrée arrivée entre deux pages). */
export function appendJournal(list: AiJournalEntry[], page: AiJournalEntry[]): AiJournalEntry[] {
  const seen = new Set(list.map(e => e.id))
  return [...list, ...page.filter(e => !seen.has(e.id))]
}

/** Après une révocation : connexion retirée de la liste (`id` absent : toutes). */
export function withoutConnection(r: AiConnections, id?: number): AiConnections {
  return { ...r, connections: id == null ? [] : r.connections.filter(c => c.id !== id) }
}

/** Textes rendus par ce module, à traduire. */
export const AI_CONNECTIONS_TEXTS: readonly string[] = [
  ...Object.values(STATUS), NO_NAME, LOOPBACK, ...Object.values(LEVEL),
  ...Object.values(JOURNAL_STATUS).map(s => s.label), MS, SECONDS,
]
