// Traductions de Réglages → Connexions IA passées à t() par variable (`npm run i18n:check` ne les voit pas) : codes
// d'erreur du journal de core/mcp-access.ts et textes de features/ai-connections/logic.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { MCP_ACCESS_TEXTS, mcpSourceText, type McpSource } from '../core/mcp-access.ts'
import { durationText, JOURNAL_STATUS, journalDetails, LEVEL_TEXT, revokedText, settingsSummary } from '../features/ai-connections/logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
const missing = (texts: string[]) => texts.filter(s => !keys.has(s))

test('chaque code d’erreur du journal a sa traduction anglaise', () => {
  // Textes de source de la fiche admin écartés : ils se traduisent avec la fiche.
  const sources = new Set<string>()
  for (const source of ['app', 'user', 'default'] as McpSource[])
    for (const on of [true, false]) for (const override of [null, true, false]) sources.add(mcpSourceText({ source, on, override })[0])
  const journal = MCP_ACCESS_TEXTS.filter(s => !sources.has(s))
  assert.equal(journal.length, 6)
  assert.deepEqual(missing(journal), [])
})

test('niveaux, statuts, retours et sommaire : textes traduits', () => {
  const texts = [
    ...Object.values(LEVEL_TEXT), ...Object.values(JOURNAL_STATUS).map(s => s.text),
    ...[0, 1, 2].map(n => revokedText(n)[0]),
    ...(['paused', 'ready'] as const).flatMap(v => [0, 1, 2].map(n => settingsSummary(v, n)?.[0] ?? '')),
    durationText(10, 'fr-FR')[0], durationText(2000, 'fr-FR')[0],
  ]
  assert.deepEqual(missing(texts), [])
})

test('détails du journal : textes traduits', () => {
  const asked: string[] = []
  const tr = (text: string) => { asked.push(text); return text }
  journalDetails({ client: null, object: null, items: 1, duration_ms: 5 }, tr, 'fr-FR')
  journalDetails({ client: null, object: null, items: 2, duration_ms: 5000 }, tr, 'fr-FR')
  assert.equal(asked.length, 4)
  assert.deepEqual(missing(asked), [])
})
