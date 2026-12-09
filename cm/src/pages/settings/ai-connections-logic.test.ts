import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { journalErrorText, type AiConnections, type AiJournalEntry } from '../../core/mcp-access.ts'
import {
  AI_CONNECTIONS_TEXTS, appendJournal, appLines, connectionName, connectorTexts, durationLabel, hostLabel, inSummary,
  journalError, journalStatus, MCP_STATUS_FAILED, mcpStatusOf, sectionGate, summaryLine, withoutConnection,
} from './ai-connections-logic.ts'

const conn = (id: number, apps: AiConnections['connections'][number]['apps'] = { content: 'read' }) =>
  ({ id, client_name: 'Claude', redirect_host: 'claude.ai', apps, created_at: null, last_used_at: null, expires_at: null })
const entry = (id: number): AiJournalEntry =>
  ({ id, at: null, client: null, tool: 'list_posts', status: 'ok', error_code: null, duration_ms: 12, items: 1, object: null })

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

test('nom et hôte d’une connexion', () => {
  assert.deepEqual(connectionName({ client_name: ' Claude ' }), ['Claude', {}])
  assert.deepEqual(connectionName({ client_name: null }), ['Assistant sans nom', {}])
  assert.deepEqual(connectionName({ client_name: '  ' }), ['Assistant sans nom', {}])
  assert.equal(hostLabel(null), null)
  assert.deepEqual(hostLabel('claude.ai'), ['claude.ai', {}])
  for (const host of ['localhost:33418', '127.0.0.1:8080', '[::1]:9000', 'LOCALHOST'])
    assert.deepEqual(hostLabel(host), ['Une application de cet ordinateur ({host})', { host }], host)
  assert.deepEqual(hostLabel('localhost.example.com'), ['localhost.example.com', {}])
})

test('apps confiées : Content puis Community, niveau lisible, app inconnue gardée', () => {
  assert.deepEqual(appLines({ apps: { community: 'write', autre: 'read', content: 'read' } }), [
    { app: 'content', name: 'Content Manager', level: 'Lecture seule' },
    { app: 'community', name: 'Community Manager', level: 'Lecture et actions' },
    { app: 'autre', name: 'autre', level: 'Lecture seule' },
  ])
})

test('journal : statut, texte d’erreur, durée', () => {
  assert.deepEqual(journalStatus('ok'), { label: 'Réussi', tone: 'ok' })
  assert.deepEqual(journalStatus('error'), { label: 'Erreur', tone: 'danger' })
  assert.deepEqual(journalStatus('denied'), { label: 'Refusé', tone: 'warn' })
  assert.deepEqual(journalStatus('bizarre'), { label: 'bizarre', tone: 'muted' })
  assert.equal(journalError({ error_code: null }), null)
  assert.equal(journalError({ error_code: 'scope' }), 'Action non accordée à cette connexion')
  assert.equal(journalError({ error_code: 'inconnu' }), 'inconnu')
  assert.equal(durationLabel(null), null)
  assert.deepEqual(durationLabel(12.4), ['{n} ms', { n: 12 }])
  assert.deepEqual(durationLabel(1530), ['{n} s', { n: '1.5' }])
})

test('pages du journal sans doublon, révocation d’une ou de toutes', () => {
  assert.deepEqual(appendJournal([entry(3), entry(2)], [entry(2), entry(1)]).map(e => e.id), [3, 2, 1])
  const r: AiConnections = { mcp_enabled: true, mcp_global_enabled: true, connections: [conn(1), conn(2)] }
  assert.deepEqual(withoutConnection(r, 1).connections.map(c => c.id), [2])
  assert.deepEqual(withoutConnection(r).connections, [])
  assert.equal(withoutConnection(r).mcp_enabled, true)
})

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../i18n/en/', import.meta.url).pathname
const keyRe = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(keyRe)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const JOURNAL_CODES = ['mcp_off', 'mcp_global_off', 'waitlist', 'scope', 'app_off', 'feature_off']

test('chaque texte d’erreur du journal a sa traduction anglaise', () => {
  for (const code of JOURNAL_CODES) {
    const text = journalErrorText(code)
    assert.notEqual(text, code, `code ${code} connu de core/mcp-access.ts`)
    assert.ok(keys.has(text), `traduction de « ${text} »`)
  }
})

test('textes rendus par la logique et nom de la rubrique traduits', () => {
  assert.deepEqual([...AI_CONNECTIONS_TEXTS, 'Connexions IA'].filter(s => !keys.has(s)), [])
})
