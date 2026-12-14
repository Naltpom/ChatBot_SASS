import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { MCP_ACCESS_TEXTS, type AiConnections } from '../../core/socle/mcp-access.ts'
import { AI_SETTINGS_TAB_LABEL } from '../../core/apps/espace/settings/ai-settings.ts'
import {
  connectorTexts, inSummary, journalError, MCP_STATUS_FAILED, mcpStatusOf, sectionGate, summaryLine, withoutConnection,
} from './ai-connections-logic.ts'

const conn = (id: number, apps: AiConnections['connections'][number]['apps'] = { content: 'read' }) =>
  ({ id, client_name: 'Claude', redirect_host: 'claude.ai', apps, created_at: null, last_used_at: null, expires_at: null })

test('rubrique absente : 404, ni « MCP disponible » ni connexion', () => {
  assert.equal(inSummary(mcpStatusOf(null)), false)
  assert.equal(sectionGate(mcpStatusOf(null)), 'away')
  const off = mcpStatusOf({ mcp_enabled: false, mcp_global_enabled: true, connections: [] })
  assert.equal(off.view, 'hidden')
  assert.equal(sectionGate(off), 'away')
  assert.equal(summaryLine(off), null)
})

test('rubrique : attente, lecture en échec gardée ouverte sans ligne du sommaire', () => {
  assert.equal(sectionGate(null), 'wait')
  assert.equal(sectionGate(MCP_STATUS_FAILED), 'show')
  assert.equal(inSummary(MCP_STATUS_FAILED), false)
  assert.equal(summaryLine(MCP_STATUS_FAILED), null)
  assert.equal(summaryLine(null), null)
})

test('ligne d’état du sommaire selon la vue et le nombre de connexions', () => {
  const s = (r: AiConnections) => summaryLine(mcpStatusOf(r))
  assert.deepEqual(s({ mcp_enabled: false, connections: [conn(1)] }), ['MCP non disponible pour ce compte', {}])
  assert.deepEqual(s({ mcp_enabled: true, mcp_global_enabled: false, connections: [] }), ['MCP temporairement coupé pour tous', {}])
  assert.deepEqual(s({ mcp_enabled: true, connections: [] }), ['Aucune connexion', {}])
  assert.deepEqual(s({ mcp_enabled: true, connections: [conn(1)] }), ['1 connexion', {}])
  assert.deepEqual(s({ mcp_enabled: true, mcp_global_enabled: true, connections: [conn(1), conn(2)] }), ['{n} connexions', { n: 2 }])
})

test('adresse du connecteur et commande Claude Code copiées à l’identique', () => {
  assert.deepEqual(connectorTexts('https://cm.chapote.fr'),
    { url: 'https://cm.chapote.fr/mcp', command: 'claude mcp add --transport http cm https://cm.chapote.fr/mcp' })
  assert.equal(connectorTexts('https://cm.chapote.fr/').url, 'https://cm.chapote.fr/mcp')
})

test('texte d’erreur du journal', () => {
  assert.equal(journalError({ error_code: null }), null)
  assert.equal(journalError({ error_code: 'scope' }), 'Action non accordée à cette connexion')
  assert.equal(journalError({ error_code: 'inconnu' }), 'inconnu')
})

test('révocation d’une ou de toutes les connexions', () => {
  const r: AiConnections = { mcp_enabled: true, mcp_global_enabled: true, connections: [conn(1), conn(2)] }
  assert.deepEqual(withoutConnection(r, 1).connections.map(c => c.id), [2])
  assert.deepEqual(withoutConnection(r).connections, [])
  assert.equal(withoutConnection(r).mcp_enabled, true)
})

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../lib/i18n/en/', import.meta.url).pathname
const keyRe = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(keyRe)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('textes communs du MCP, nom de la rubrique et de ses onglets traduits', () => {
  assert.deepEqual([...MCP_ACCESS_TEXTS, 'IA & MCP', ...Object.values(AI_SETTINGS_TAB_LABEL)].filter(s => !keys.has(s)), [])
})
