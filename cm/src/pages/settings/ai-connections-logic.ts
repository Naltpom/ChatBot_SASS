// Règles de Réglages → Connexions IA propres au site, sans React (testées : ai-connections-logic.test.ts) : présence de
// la rubrique, ligne du sommaire, textes à copier, liste après une révocation. Libellés communs au site et à l'app :
// core/mcp-access.ts.
import {
  aiConnectionsSummary, aiConnectionsView, claudeCodeCommand, journalErrorText, mcpConnectorUrl,
  type AiConnections, type AiConnectionsView, type AiJournalEntry, type McpText,
} from '../../core/mcp-access.ts'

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

/** Ligne d'état du sommaire ; null : pas de ligne. */
export const summaryLine = (s: McpStatus | null): McpText | null => (s ? aiConnectionsSummary(s.view, s.count) : null)

/** Adresse du connecteur et commande Claude Code, copiées telles quelles. */
export function connectorTexts(origin: string): { url: string; command: string } {
  const url = mcpConnectorUrl(origin)
  return { url, command: claudeCodeCommand(url) }
}

export const journalError = (e: Pick<AiJournalEntry, 'error_code'>): string | null =>
  e.error_code ? journalErrorText(e.error_code) : null

/** Après une révocation : connexion retirée de la liste (`id` absent : toutes). */
export function withoutConnection(r: AiConnections, id?: number): AiConnections {
  return { ...r, connections: id == null ? [] : r.connections.filter(c => c.id !== id) }
}
