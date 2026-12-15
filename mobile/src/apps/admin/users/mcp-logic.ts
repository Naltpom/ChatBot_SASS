// Règles d'affichage du MCP utilisateur dans l'administration de l'app (sans React, testées : mcp-logic.test.ts).
// Décision du canal mcp et textes de source : core/mcp-access.ts. Libellés en français, traduits avec t() à l'affichage.
import { mcpGlobalNote, type McpAccess, type McpGlobal } from '../../../core/socle/mcp-access.ts'

/** Note modifiée par rapport à celle enregistrée (espaces autour ignorés). */
export const mcpNoteChanged = (g: Pick<McpGlobal, 'note'>, draft: string): boolean => mcpGlobalNote(draft) !== (g.note || null)

/** État de l'interrupteur global avec sa date (`{date}`, à formater) ; jamais réglé : coupé. */
export function mcpGlobalStateText(g: Pick<McpGlobal, 'enabled' | 'updated_at'>): { text: string; date: string | null } {
  if (!g.updated_at) return { text: 'Jamais allumé : coupé', date: null }
  return { text: g.enabled ? 'Allumé le {date}' : 'Coupé le {date}', date: g.updated_at }
}

/** « MCP disponible » d'une personne avec la date du dernier changement (`{date}`, à formater). */
export function mcpAccessStateText(a: Pick<McpAccess, 'enabled' | 'updated_at'> | null | undefined): { text: string; date: string | null } {
  if (!a?.updated_at) return { text: 'Jamais allumé', date: null }
  return { text: a.enabled ? 'Allumé le {date}' : 'Éteint le {date}', date: a.updated_at }
}
