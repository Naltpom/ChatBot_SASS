// Traductions des textes du MCP utilisateur passés à t() par variable (`npm run i18n:check` ne les voit pas) : textes
// de core/socle/mcp-access.ts (source de l'état MCP, MCP par défaut, onglet MCP de Réglages → IA & MCP) et choix des réglages de l'administration.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MCP_ACCESS_TEXTS, mcpSourceText, type McpSource } from './core/socle/mcp-access.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

const CHOICES = ['Par défaut', 'Activée', 'Désactivée']

const SOURCES: McpSource[] = ['app', 'user', 'default']
const sourceTexts = [...new Set(SOURCES.flatMap(source => [true, false].flatMap(on =>
  [null, true, false].map(override => mcpSourceText({ source, on, override })[0]))))]

test('chaque source de l’état MCP a sa traduction anglaise', () => {
  assert.equal(sourceTexts.length, 8)
  assert.deepEqual(sourceTexts.filter(s => !MCP_ACCESS_TEXTS.includes(s)), [])
  assert.deepEqual(sourceTexts.filter(s => !keys.has(s)), [])
})

test('textes de core/socle/mcp-access.ts et choix des réglages MCP : traduits', () => {
  assert.deepEqual([...MCP_ACCESS_TEXTS, ...CHOICES].filter(s => !keys.has(s)), [])
})
