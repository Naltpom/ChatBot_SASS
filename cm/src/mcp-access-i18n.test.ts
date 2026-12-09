// Traductions des textes du MCP utilisateur passés à t() par variable (`npm run i18n:check` ne les voit pas) dans
// l'administration : source de l'état MCP (mcpSourceText de core/mcp-access.ts), choix et confirmations des réglages.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { MCP_ACCESS_TEXTS, mcpSourceText, type McpSource } from './core/mcp-access.ts'
import { mcpDefaultConfirm } from './pages/admin/users-logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const CHOICES = ['Par défaut', 'Activée', 'Désactivée', 'Suit l’app', 'Ouvert pour tous', 'Fermé pour tous']

const SOURCES: McpSource[] = ['app', 'user', 'default']
const sourceTexts = [...new Set(SOURCES.flatMap(source => [true, false].flatMap(on =>
  [null, true, false].map(override => mcpSourceText({ source, on, override })[0]))))]

test('chaque source de l’état MCP a sa traduction anglaise', () => {
  assert.equal(sourceTexts.length, 8)
  assert.deepEqual(sourceTexts.filter(s => !MCP_ACCESS_TEXTS.includes(s)), [])
  assert.deepEqual(sourceTexts.filter(s => !keys.has(s)), [])
})

test('choix et confirmations des réglages MCP : textes traduits', () => {
  const confirms = (['on', 'off'] as const).flatMap(c => { const a = mcpDefaultConfirm(c); return a ? [a.message, a.label] : [] })
  assert.equal(confirms.length, 4)
  assert.deepEqual([...CHOICES, ...confirms].filter(s => !keys.has(s)), [])
})
