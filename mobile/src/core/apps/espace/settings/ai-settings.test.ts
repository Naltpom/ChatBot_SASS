// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/ai-settings.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { AI_SETTINGS_TABS, aiSettingsTab, aiSettingsTabs, aiSettingsWebPath, showAiSettingsTabBar } from './ai-settings.ts'

test('onglets : MCP puis Chatbot, seulement ceux qui ont un objet', () => {
  assert.deepEqual([...AI_SETTINGS_TABS], ['mcp', 'chatbot'])
  assert.deepEqual(aiSettingsTabs({ mcp: true, chatbot: true }), ['mcp', 'chatbot'])
  assert.deepEqual(aiSettingsTabs({ mcp: false, chatbot: true }), ['chatbot'])
  assert.deepEqual(aiSettingsTabs({ mcp: true, chatbot: false }), ['mcp'])
  assert.deepEqual(aiSettingsTabs({ mcp: false, chatbot: false }), [])
})

test('onglet ouvert : celui de l’adresse s’il est proposé, sinon le premier', () => {
  assert.equal(aiSettingsTab(['mcp', 'chatbot'], 'chatbot'), 'chatbot')
  assert.equal(aiSettingsTab(['mcp', 'chatbot'], 'mcp'), 'mcp')
  assert.equal(aiSettingsTab(['mcp', 'chatbot'], null), 'mcp')
  assert.equal(aiSettingsTab(['mcp', 'chatbot'], 'inconnu'), 'mcp')
  assert.equal(aiSettingsTab(['chatbot'], 'mcp'), 'chatbot')
  assert.equal(aiSettingsTab(['mcp'], 'chatbot'), 'mcp')
  assert.equal(aiSettingsTab([], 'mcp'), null)
})

test('barre d’onglets seulement à partir de deux onglets', () => {
  assert.equal(showAiSettingsTabBar(['mcp', 'chatbot']), true)
  assert.equal(showAiSettingsTabBar(['chatbot']), false)
  assert.equal(showAiSettingsTabBar([]), false)
})

test('adresse du site : onglet dans ?onglet=', () => {
  assert.equal(aiSettingsWebPath(), '/reglages/ia')
  assert.equal(aiSettingsWebPath('chatbot'), '/reglages/ia?onglet=chatbot')
  assert.equal(aiSettingsWebPath('mcp'), '/reglages/ia?onglet=mcp')
})
