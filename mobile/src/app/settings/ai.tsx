// Réglages → IA & MCP, comme /reglages/ia du site : onglet MCP (features/ai-connections/McpPanel.tsx) puis onglet
// Chatbot (features/assistant/AssistantPanel.tsx) ; `?onglet=mcp|chatbot` ouvre l'onglet demandé. Un onglet sans objet
// n'est pas proposé, un seul s'affiche sans barre ; aucun : retour aux Réglages. Panneaux montés et cachés : changer
// d'onglet ne relit rien.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useState } from 'react'
import { View } from 'react-native'
import { AI_SETTINGS_TAB_LABEL, aiSettingsTab, aiSettingsTabs, showAiSettingsTabBar, type AiSettingsTab } from '../../core/ai-settings.ts'
import { aiConnectionsView } from '../../core/mcp-access.ts'
import { AssistantPanel } from '../../features/assistant/AssistantPanel'
import { McpPanel } from '../../features/ai-connections/McpPanel'
import { getAiPublic } from '../../lib/api'
import { getAiConnections } from '../../lib/api-ai-connections'
import { t } from '../../lib/i18n'
import { Loading, SCREEN_MAX_WIDTH, Seg } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'

export default function AiSettings() {
  const { c } = useTheme()
  const router = useRouter()
  const { onglet } = useLocalSearchParams<{ onglet?: string }>()
  // null : pas encore de réponse.
  const [chatbot, setChatbot] = useState<boolean | null>(null)
  const [mcp, setMcp] = useState<boolean | null>(null)
  useEffect(() => {
    // Assistant proposé ou non, sans appeler son API privée, qui répond 404 sinon.
    getAiPublic().then(r => setChatbot(!!r.enabled)).catch(() => setChatbot(false))
    // Lecture en échec : l'onglet reste, son panneau y montre l'erreur.
    getAiConnections().then(r => setMcp(aiConnectionsView(r) !== 'hidden')).catch(() => setMcp(true))
  }, [])
  const ready = chatbot != null && mcp != null
  const tabs = ready ? aiSettingsTabs({ mcp, chatbot }) : []
  const tab = aiSettingsTab(tabs, onglet)
  const bar = showAiSettingsTabBar(tabs)
  useEffect(() => {
    if (!ready || tabs.length) return
    if (router.canGoBack()) router.back()
    else router.replace('/settings')
  }, [ready, tabs.length, router])
  const mcpHidden = useCallback(() => setMcp(false), [])

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {!tab ? <Loading /> : null}
      {bar && tab ? (
        <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, width: '100%', maxWidth: SCREEN_MAX_WIDTH, alignSelf: 'center' }}>
          <Seg label={t('IA & MCP')} value={tab} onChange={(k: AiSettingsTab) => router.setParams({ onglet: k })}
            options={tabs.map(k => [k, t(AI_SETTINGS_TAB_LABEL[k])] as [AiSettingsTab, string])} />
        </View>
      ) : null}
      {tabs.map(k => (
        // Sans rôle « tabpanel » : React Native n'a pas d'aria-controls pour le relier à son onglet ; Seg annonce l'onglet
        // choisi (tablist, tab, selected).
        <View key={k} style={{ flex: 1, display: k === tab ? 'flex' : 'none' }}>
          {k === 'mcp' ? <McpPanel onHidden={mcpHidden} /> : <AssistantPanel />}
        </View>
      ))}
    </View>
  )
}
