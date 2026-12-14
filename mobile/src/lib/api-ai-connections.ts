// Connexions IA de la personne connectée (Réglages → IA & MCP, onglet MCP) : assistants reliés au MCP de cm, révocation,
// journal des appels. Routes de api/src/routers/cm_ai_connections.py (docs/CM_MCP_UTILISATEUR.md).
import { ApiError, call, callPage, type Page } from './http'
import { aiConnectionPath, aiConnectionsPath, aiJournalPath, type AiConnections, type AiJournalEntry } from '../core/socle/mcp-access.ts'

/** null : l'API ne sert pas les connexions IA (404), la rubrique n'existe pas. */
export async function getAiConnections(): Promise<AiConnections | null> {
  try {
    return await call<AiConnections>(aiConnectionsPath())
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null
    throw e
  }
}
export const revokeAiConnection = (id: number) => call<{ ok: boolean }>(aiConnectionPath(id), { method: 'DELETE' })
export const revokeAllAiConnections = () => call<{ revoked: number }>(aiConnectionsPath(), { method: 'DELETE' })
export const getAiJournal = (cursor: string | null): Promise<Page<AiJournalEntry>> => callPage<AiJournalEntry>(aiJournalPath(cursor))
