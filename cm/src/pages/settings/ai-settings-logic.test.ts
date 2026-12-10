import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MCP_STATUS_FAILED, type McpStatus } from './ai-connections-logic.ts'
import { aiInSummary, aiPageGate, isAiSettingsPage, shownAiTabs, siteAiTabs, tabForKey } from './ai-settings-logic.ts'

const ready: McpStatus = { view: 'ready', count: 1 }
const hidden: McpStatus = { view: 'hidden', count: 0 }

test('onglets : MCP montré et assistant proposé', () => {
  assert.deepEqual(siteAiTabs(true, ready), ['mcp', 'chatbot'])
  assert.deepEqual(siteAiTabs(true, hidden), ['chatbot'])
  assert.deepEqual(siteAiTabs(false, ready), ['mcp'])
  assert.deepEqual(siteAiTabs(false, { view: 'user_off', count: 2 }), ['mcp'])
  assert.deepEqual(siteAiTabs(false, hidden), [])
  assert.deepEqual(siteAiTabs(null, null), [])
})

test('lecture du MCP en échec : onglet gardé pour l’erreur, sans entrée du sommaire à elle seule', () => {
  assert.deepEqual(siteAiTabs(false, MCP_STATUS_FAILED), ['mcp'])
  assert.equal(aiInSummary(false, MCP_STATUS_FAILED), false)
  assert.equal(aiInSummary(true, MCP_STATUS_FAILED), true)
})

test('sommaire : une seule entrée si l’assistant est proposé ou si le MCP est montré', () => {
  assert.equal(aiInSummary(true, hidden), true)
  assert.equal(aiInSummary(false, ready), true)
  assert.equal(aiInSummary(null, ready), true)
  assert.equal(aiInSummary(false, hidden), false)
  assert.equal(aiInSummary(null, null), false)
})

test('ouverture de /reglages/ia : attendre les deux réponses, puis afficher ou revenir au sommaire', () => {
  assert.equal(aiPageGate(null, ready), 'wait')
  assert.equal(aiPageGate(true, null), 'wait')
  assert.equal(aiPageGate(false, hidden), 'away')
  assert.equal(aiPageGate(true, hidden), 'show')
  assert.equal(aiPageGate(false, ready), 'show')
  assert.equal(aiPageGate(false, MCP_STATUS_FAILED), 'show')
})

test('panneau MCP sans rubrique (404) : son onglet est retiré, l’onglet Chatbot reste', () => {
  assert.deepEqual(shownAiTabs(['mcp', 'chatbot'], false), ['mcp', 'chatbot'])
  assert.deepEqual(shownAiTabs(['mcp', 'chatbot'], true), ['chatbot'])
  assert.deepEqual(shownAiTabs(['mcp'], true), [])
  assert.deepEqual(shownAiTabs(['chatbot'], true), ['chatbot'])
})

test('adresse de la page', () => {
  assert.equal(isAiSettingsPage('/reglages/ia'), true)
  assert.equal(isAiSettingsPage('/reglages/ia/'), true)
  assert.equal(isAiSettingsPage('/reglages/iaa'), false)
  assert.equal(isAiSettingsPage('/reglages/assistant-ia'), false)
})

test('onglets au clavier : flèches en boucle, Début, Fin, autre touche sans effet', () => {
  const tabs = ['mcp', 'chatbot'] as const
  assert.equal(tabForKey(tabs, 'mcp', 'ArrowRight'), 'chatbot')
  assert.equal(tabForKey(tabs, 'chatbot', 'ArrowRight'), 'mcp')
  assert.equal(tabForKey(tabs, 'mcp', 'ArrowLeft'), 'chatbot')
  assert.equal(tabForKey(tabs, 'chatbot', 'Home'), 'mcp')
  assert.equal(tabForKey(tabs, 'mcp', 'End'), 'chatbot')
  assert.equal(tabForKey(tabs, 'mcp', 'Enter'), null)
  assert.equal(tabForKey([], 'mcp', 'ArrowRight'), null)
})
