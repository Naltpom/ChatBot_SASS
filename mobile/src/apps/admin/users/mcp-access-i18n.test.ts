// Traductions des textes du MCP utilisateur passés à t() par variable (`npm run i18n:check` ne les voit pas) : textes
// de core/socle/mcp-access.ts (source du canal mcp, MCP par défaut, onglet MCP de Réglages → IA & MCP) et états de apps/admin/users/mcp-logic.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { MCP_ACCESS_TEXTS, mcpSourceText, type McpSource } from '../../../core/socle/mcp-access.ts'
import { mcpAccessStateText, mcpGlobalStateText } from './mcp-logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const SOURCES: McpSource[] = ['app', 'user', 'default']
const sourceTexts = [...new Set(SOURCES.flatMap(source => [true, false].flatMap(on =>
  [null, true, false].map(override => mcpSourceText({ source, on, override })[0]))))]

test('chaque source du canal mcp de core/socle/mcp-access.ts a sa traduction anglaise', () => {
  assert.equal(sourceTexts.length, 8)
  assert.deepEqual(sourceTexts.filter(s => !MCP_ACCESS_TEXTS.includes(s)), [])
  assert.deepEqual(sourceTexts.filter(s => !keys.has(s)), [])
})

test('chaque texte de core/socle/mcp-access.ts a sa traduction anglaise', () => {
  assert.deepEqual(MCP_ACCESS_TEXTS.filter(s => !keys.has(s)), [])
})

test('états de l’interrupteur global et de « MCP disponible » : traduits', () => {
  const at = '2026-12-01T10:00:00Z'
  const texts = [
    ...[true, false].flatMap(enabled => [null, at].flatMap(updated_at => [
      mcpGlobalStateText({ enabled, updated_at }).text, mcpAccessStateText({ enabled, updated_at }).text,
    ])),
    mcpAccessStateText(undefined).text,
  ]
  assert.deepEqual(texts.filter(s => !keys.has(s)), [])
})
