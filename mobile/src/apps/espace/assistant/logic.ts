// Règles de Réglages → IA & MCP, onglet MCP, propres à l'app, sans React (testées dans logic.test.ts). Libellés communs au
// site et à l'app : core/mcp-access.ts. Les textes sont en français, passés à t() par l'écran avec leurs valeurs.
import { durationText, type AiJournalEntry, type Translate } from '../../../core/socle/mcp-access.ts'

/** Texte français et ses valeurs, prêts pour t(). */
export type Text = [string, Record<string, string | number>?]

/** Ligne de détails du journal : client, objet, nombre d'éléments, durée (ceux qui sont connus). Client et objet
 *  sont des valeurs de l'API, montrées telles quelles ; `tr` traduit les autres textes (t() de l'app). */
export function journalDetails(e: Pick<AiJournalEntry, 'client' | 'object' | 'items' | 'duration_ms'>, tr: Translate, loc: string): string {
  const parts: string[] = []
  if (e.client) parts.push(e.client)
  if (e.object) parts.push(e.object)
  if (e.items != null) parts.push(e.items === 1 ? tr('1 élément') : tr('{n} éléments', { n: e.items }))
  if (e.duration_ms != null) parts.push(tr(...durationText(e.duration_ms, loc)))
  return parts.join(' · ')
}

/** Retour après « Tout révoquer ». */
export function revokedText(n: number): Text {
  if (n === 0) return ['Aucune connexion à révoquer.']
  return n === 1 ? ['Connexion révoquée.'] : ['{n} connexions révoquées.', { n }]
}

/** « Tout révoquer » : proposé à partir de deux connexions, une seule se révoque sur sa ligne. */
export const canRevokeAll = (count: number): boolean => count >= 2
