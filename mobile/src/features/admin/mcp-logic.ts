// Règles d'affichage du MCP utilisateur dans l'administration de l'app (sans React, testées : mcp-logic.test.ts).
// Décision du canal mcp et textes de source : core/mcp-access.ts. Libellés en français, traduits avec t() à l'affichage.
import type { McpAccess, McpDefaultChoice, McpGlobal } from '../../core/mcp-access.ts'

/** Longueur maximale de la note de l'interrupteur global (comme l'API). */
export const MCP_NOTE_MAX = 300

/** Note envoyée avec l'interrupteur global : vide, elle est effacée. */
export const mcpGlobalNote = (draft: string): string | null => draft.trim() || null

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

/** « MCP par défaut » ouvert ou fermé pour tous : demandé seulement après confirmation. */
export const mcpDefaultNeedsConfirm = (c: McpDefaultChoice): boolean => c !== 'app'

/** Libellés des trois choix de « MCP par défaut ». */
export const MCP_DEFAULT_LABEL: Record<McpDefaultChoice, string> = { app: 'Suit l’app', on: 'Ouvert', off: 'Fermé' }
