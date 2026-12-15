// Règles de Réglages → IA & MCP propres au site, sans React (testées : ai-settings-logic.test.ts) : onglets proposés,
// présence dans le sommaire, ouverture de la page, onglets au clavier. Ordre et choix de l'onglet : core/ai-settings.ts.
import { aiSettingsTabs, type AiSettingsTab } from '../../../core/apps/espace/settings/ai-settings.ts'
import { inSummary, sectionGate, type McpStatus } from './ai-connections-logic.ts'

/** `ai` : l'assistant est-il proposé (null : pas encore de réponse). Une lecture du MCP en échec garde son onglet pour
 *  y montrer l'erreur. */
export const siteAiTabs = (ai: boolean | null, mcp: McpStatus | null): AiSettingsTab[] =>
  aiSettingsTabs({ mcp: sectionGate(mcp) === 'show', chatbot: ai === true })

/** Ligne du sommaire : assistant proposé ou MCP montré ; une lecture du MCP en échec n'y met pas de ligne. */
export const aiInSummary = (ai: boolean | null, mcp: McpStatus | null): boolean => ai === true || inSummary(mcp)

export const isAiSettingsPage = (pathname: string): boolean => /^\/reglages\/ia\/?$/.test(pathname)

/** Ouverture de /reglages/ia : attendre les deux réponses, renvoyer au sommaire sans onglet, ou afficher. */
export function aiPageGate(ai: boolean | null, mcp: McpStatus | null): 'wait' | 'away' | 'show' {
  if (ai == null || mcp == null) return 'wait'
  return siteAiTabs(ai, mcp).length ? 'show' : 'away'
}

/** Onglets affichés : sans MCP une fois que son panneau a lu que la rubrique n'existe pas ; aucun : retour au sommaire. */
export const shownAiTabs = (tabs: readonly AiSettingsTab[], mcpGone: boolean): AiSettingsTab[] =>
  mcpGone ? tabs.filter(k => k !== 'mcp') : [...tabs]

/** Onglet atteint au clavier : flèches gauche et droite en boucle, Début, Fin ; null : touche sans effet. */
export function tabForKey<T>(tabs: readonly T[], current: T, key: string): T | null {
  const i = tabs.indexOf(current), n = tabs.length
  if (n === 0) return null
  const j = key === 'ArrowRight' ? (i + 1) % n : key === 'ArrowLeft' ? (i + n - 1) % n : key === 'Home' ? 0 : key === 'End' ? n - 1 : -1
  return j < 0 ? null : tabs[j]
}
