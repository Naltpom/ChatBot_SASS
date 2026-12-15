// Appels de Réglages → IA & MCP, onglet MCP (api/src/routers/cm_ai_connections.py, docs/CM_MCP_UTILISATEUR.md) :
// connexions de la personne au MCP de cm, révocation, journal des appels.
import { ApiError, call, callPage, type Page } from '../../../lib/api'
import {
  aiConnectionPath, aiConnectionsPath, aiJournalPath, type AiConnections, type AiJournalEntry,
} from '../../../core/socle/mcp-access.ts'

/** null : 404, la rubrique n'existe pas pour cette personne. */
export async function getAiConnections(): Promise<AiConnections | null> {
  try { return await call<AiConnections>(aiConnectionsPath()) }
  catch (e) { if (e instanceof ApiError && e.status === 404) return null; throw e }
}
export const revokeAiConnection = (id: number) => call<{ ok: boolean }>(aiConnectionPath(id), { method: 'DELETE' })
export const revokeAllAiConnections = () => call<{ revoked: number }>(aiConnectionsPath(), { method: 'DELETE' })
export const getAiJournal = (cursor: string | null, limit: number): Promise<Page<AiJournalEntry>> =>
  callPage<AiJournalEntry>(aiJournalPath(cursor, limit))
