// Traductions de Réglages → IA & MCP passées à t() par variable (`npm run i18n:check` ne les voit pas) : textes
// de features/ai-connections/logic.ts et onglets de core/apps/espace/settings/ai-settings.ts ; les textes communs de core/socle/mcp-access.ts sont
// vérifiés par mcp-access-i18n.test.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { journalDetails, revokedText } from '../features/ai-connections/logic.ts'
import { AI_SETTINGS_TAB_LABEL } from '../core/apps/espace/settings/ai-settings.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
const missing = (texts: string[]) => texts.filter(s => !keys.has(s))

test('retours de révocation : textes traduits', () => {
  assert.deepEqual(missing([0, 1, 2].map(n => revokedText(n)[0])), [])
})

test('détails du journal : textes traduits', () => {
  const asked: string[] = []
  const tr = (text: string) => { asked.push(text); return text }
  journalDetails({ client: null, object: null, items: 1, duration_ms: 5 }, tr, 'fr-FR')
  journalDetails({ client: null, object: null, items: 2, duration_ms: 5000 }, tr, 'fr-FR')
  assert.equal(asked.length, 4)
  assert.deepEqual(missing(asked), [])
})

test('onglets de la rubrique IA & MCP : textes traduits', () => {
  assert.deepEqual(missing(Object.values(AI_SETTINGS_TAB_LABEL)), [])
})
