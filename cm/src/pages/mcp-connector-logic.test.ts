import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { LEVEL_TEXT, OTHER_ASSISTANTS } from '../core/socle/mcp-access.ts'
import { MCP_TOOLS_TEXTS } from '../core/apps/accueil/landing/mcp-tools.ts'
import { CONNECTOR_URL, assistantGuides, pageTexts } from './mcp-connector-logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('adresse du connecteur de production', () => {
  assert.equal(CONNECTOR_URL, 'https://cm.chapote.fr/mcp')
})

test('un guide par assistant : Claude, Claude Code, VS Code, Cursor, puis les autres assistants', () => {
  const guides = assistantGuides()
  assert.deepEqual(guides.map(g => g.id), ['claude', 'claude-code', 'vscode', 'cursor', ...OTHER_ASSISTANTS.map(a => a.id)])
  const byId = Object.fromEntries(guides.map(g => [g.id, g]))
  assert.ok(byId.claude.link?.href.startsWith('https://claude.ai/'))
  assert.ok(byId.claude.link?.href.includes(encodeURIComponent(CONNECTOR_URL)))
  assert.equal(byId['claude-code'].command, `claude mcp add --transport http cm ${CONNECTOR_URL}`)
  assert.equal(byId['claude-code'].link, null)
  assert.ok(byId.vscode.link?.href.startsWith('vscode:mcp/install?'))
  assert.ok(byId.cursor.link?.href.startsWith('cursor://'))
  for (const g of guides) assert.ok(g.steps.length > 0, `${g.id} : au moins une étape`)
})

test('textes passés à t() par variable : traduits', () => {
  const texts = [...pageTexts(), ...MCP_TOOLS_TEXTS, ...Object.values(LEVEL_TEXT)]
  assert.deepEqual(texts.filter(s => !keys.has(s)), [])
})
