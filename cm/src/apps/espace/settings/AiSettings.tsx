// Réglages → IA & MCP (/reglages/ia) : onglet MCP (AiConnections.tsx) puis onglet Chatbot (../AssistantSettings.tsx),
// onglet gardé dans l'adresse (`?onglet=`). Settings.tsx n'ouvre la page qu'avec au moins un onglet ; un seul s'affiche
// sans barre. Panneaux montés et cachés : changer d'onglet ne perd ni la page du journal ni un message. Le panneau MCP
// qui lit que sa rubrique n'existe pas retire son onglet ; sans onglet restant, retour au sommaire.
import { useCallback, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Navigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { AI_SETTINGS_TAB_LABEL, aiSettingsTab, showAiSettingsTabBar, type AiSettingsTab } from '../../../core/apps/espace/settings/ai-settings.ts'
import { t } from '../../../lib/i18n'
import AssistantSettings from './AssistantSettings'
import type { SettingsCtx } from './SettingsPage'
import AiConnectionsSettings from './AiConnections'
import { shownAiTabs, tabForKey } from './ai-settings-logic'
import { SetHead } from './shared'

const PANEL_STYLE = { display: 'flex', flexDirection: 'column', gap: 16, minWidth: 0 } as const

export default function AiSettings() {
  const ctx = useOutletContext<SettingsCtx>()
  const [mcpGone, setMcpGone] = useState(false)
  const aiTabs = shownAiTabs(ctx.aiTabs, mcpGone)
  const mcpHidden = useCallback(() => setMcpGone(true), [])
  const [params, setParams] = useSearchParams()
  const tab = aiSettingsTab(aiTabs, params.get('onglet'))
  const panelOf = (k: AiSettingsTab) => (k === 'mcp' ? <AiConnectionsSettings onHidden={mcpHidden} /> : <AssistantSettings />)
  // Remplacer l'entrée d'historique : le retour quitte la rubrique au lieu de repasser par chaque onglet.
  const pick = (next: AiSettingsTab) => setParams(cur => {
    const q = new URLSearchParams(cur)
    q.set('onglet', next)
    return q
  }, { replace: true })
  if (!tab) return <Navigate to="/reglages" replace />
  const tabbed = showAiSettingsTabBar(aiTabs)
  // Même arbre avec ou sans barre : le retrait de l'onglet MCP ne remonte pas le panneau Chatbot (lecture et saisie gardées).
  return (
    <>
      <SetHead title={t('IA & MCP')} />
      {tabbed && <Tabs tabs={aiTabs} tab={tab} onPick={pick} />}
      {aiTabs.map(k => <Panel key={k} k={k} on={k === tab} tabbed={tabbed}>{panelOf(k)}</Panel>)}
    </>
  )
}

/** Sans barre d'onglets, pas de rôle d'onglet : un tabpanel sans tablist est faux pour les lecteurs d'écran. */
function Panel({ k, on, tabbed, children }: { k: AiSettingsTab; on: boolean; tabbed: boolean; children: ReactNode }) {
  const tabAttrs = tabbed ? { role: 'tabpanel', 'aria-labelledby': `ai-tab-${k}` } : {}
  return (
    <section id={`ai-panel-${k}`} {...tabAttrs} hidden={!on} style={on ? PANEL_STYLE : undefined}>
      {children}
    </section>
  )
}

/** Le focus suit l'onglet choisi au clavier ; seul l'onglet ouvert est dans l'ordre de tabulation. */
function Tabs({ tabs, tab, onPick }: { tabs: AiSettingsTab[]; tab: AiSettingsTab; onPick: (k: AiSettingsTab) => void }) {
  const refs = useRef<Partial<Record<AiSettingsTab, HTMLButtonElement | null>>>({})
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const next = tabForKey(tabs, tab, e.key)
    if (!next) return
    e.preventDefault()
    onPick(next)
    refs.current[next]?.focus()
  }
  return (
    <div className="picker-tabs" role="tablist" aria-label={t('IA & MCP')} onKeyDown={onKey} style={{ maxWidth: 560 }}>
      {tabs.map(k => (
        <button key={k} ref={el => { refs.current[k] = el }} type="button" role="tab" id={`ai-tab-${k}`} aria-controls={`ai-panel-${k}`}
                aria-selected={tab === k} tabIndex={tab === k ? 0 : -1} onClick={() => onPick(k)}>
          {t(AI_SETTINGS_TAB_LABEL[k])}
        </button>
      ))}
    </div>
  )
}
