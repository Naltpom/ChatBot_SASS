// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/ai-settings.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Réglages → IA & MCP, commun au site et à l'app : onglet MCP (assistants externes reliés à Chapote CM) puis onglet
// Chatbot (assistant intégré). Un onglet sans objet n'est pas proposé ; sans onglet, la rubrique n'existe pas.
// Sans interface.

export const AI_SETTINGS_TABS = ['mcp', 'chatbot'] as const
export type AiSettingsTab = typeof AI_SETTINGS_TABS[number]

export const AI_SETTINGS_TAB_LABEL: Readonly<Record<AiSettingsTab, string>> = { mcp: 'MCP', chatbot: 'Chatbot' }

/** Adresse de la rubrique sur le site, onglet compris s'il est donné. */
export const aiSettingsWebPath = (tab?: AiSettingsTab): string => (tab ? `/reglages/ia?onglet=${tab}` : '/reglages/ia')

/** Onglets proposés, dans l'ordre : MCP si sa rubrique est montrée, Chatbot si l'assistant est proposé. */
export function aiSettingsTabs(shown: Readonly<Record<AiSettingsTab, boolean>>): AiSettingsTab[] {
  return AI_SETTINGS_TABS.filter(k => shown[k])
}

/** Onglet ouvert : celui de l'adresse s'il est proposé, sinon le premier ; null : aucun onglet. */
export function aiSettingsTab(tabs: readonly AiSettingsTab[], asked: string | null | undefined): AiSettingsTab | null {
  return tabs.find(k => k === asked) ?? tabs[0] ?? null
}

/** Barre d'onglets seulement à partir de deux onglets : un seul s'affiche sans elle. */
export const showAiSettingsTabBar = (tabs: readonly AiSettingsTab[]): boolean => tabs.length > 1
