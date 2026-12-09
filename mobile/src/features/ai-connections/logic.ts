// Règles de Réglages → Connexions IA, sans React (testées dans logic.test.ts). Les textes sont en français, passés à
// t() par l'écran avec leurs valeurs.
import { APPS, type AppId } from '../../core/apps.ts'
import { connectionApps, type AiConnection, type AiConnectionsView, type AiJournalEntry, type McpLevel } from '../../core/mcp-access.ts'

/** Texte français et ses valeurs, prêts pour t(). */
export type Text = [string, Record<string, string | number>?]

export const LEVEL_TEXT: Record<McpLevel, string> = { read: 'Lecture', write: 'Lecture et écriture' }
export const JOURNAL_STATUS: Record<AiJournalEntry['status'], { text: string; tone: 'ok' | 'danger' | 'warn' }> = {
  ok: { text: 'Réussi', tone: 'ok' },
  error: { text: 'Erreur', tone: 'danger' },
  denied: { text: 'Refusé', tone: 'warn' },
}

/** Nom d'une app de cm ; app inconnue : son identifiant tel quel. */
export const appName = (app: string): string => (app in APPS ? APPS[app as AppId].name : app)

/** Apps confiées à une connexion et leur niveau, dans l'ordre de connectionApps. */
export function connectionAppsText(c: Pick<AiConnection, 'apps'>): { app: string; level: string }[] {
  return connectionApps(c).map(({ app, level }) => ({ app: appName(app), level: LEVEL_TEXT[level] ?? level }))
}

/** Durée d'un appel : en millisecondes sous la seconde, sinon en secondes à un chiffre après la virgule, écrites
 *  dans la langue `loc`. */
export function durationText(ms: number, loc: string): Text {
  if (ms < 1000) return ['{n} ms', { n: Math.round(ms) }]
  return ['{n} s', { n: (Math.round(ms / 100) / 10).toLocaleString(loc) }]
}

/** Ligne de détails du journal : client, objet, nombre d'éléments, durée (ceux qui sont connus). Client et objet
 *  sont des valeurs de l'API, montrées telles quelles ; `tr` traduit les autres textes (t() de l'app). */
export function journalDetails(e: Pick<AiJournalEntry, 'client' | 'object' | 'items' | 'duration_ms'>,
  tr: (text: string, values?: Record<string, string | number>) => string, loc: string): string {
  const parts: string[] = []
  if (e.client) parts.push(e.client)
  if (e.object) parts.push(e.object)
  if (e.items != null) parts.push(e.items === 1 ? tr('1 élément') : tr('{n} éléments', { n: e.items }))
  if (e.duration_ms != null) parts.push(tr(...durationText(e.duration_ms, loc)))
  return parts.join(' · ')
}

/** Pages du journal mises bout à bout, sans doublon si une ligne revient d'une page à l'autre. */
export function appendJournal(current: AiJournalEntry[], page: AiJournalEntry[]): AiJournalEntry[] {
  const seen = new Set(current.map(e => e.id))
  return [...current, ...page.filter(e => !seen.has(e.id))]
}

/** Retour après « Tout révoquer ». */
export function revokedText(n: number): Text {
  if (n === 0) return ['Aucune connexion à révoquer.']
  return n === 1 ? ['Connexion révoquée.'] : ['{n} connexions révoquées.', { n }]
}

/** État de la rubrique sur le sommaire des Réglages ; null quand la rubrique est absente. */
export function settingsSummary(view: AiConnectionsView, count: number): Text | null {
  if (view === 'hidden') return null
  if (view === 'paused') return ['MCP temporairement coupé pour tous']
  if (count === 0) return ['Aucune connexion']
  return count === 1 ? ['1 connexion'] : ['{n} connexions', { n: count }]
}

/** « Tout révoquer » : proposé à partir de deux connexions, une seule se révoque sur sa ligne. */
export const canRevokeAll = (count: number): boolean => count >= 2
