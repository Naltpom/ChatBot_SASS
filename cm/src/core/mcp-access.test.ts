// FICHIER COPIÉ depuis shared/cm-core/mcp-access.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ADMIN_MCP_PATH, MCP_ACCESS_TEXTS, adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, aiConnectionPath,
  aiConnectionsPath, aiConnectionsView, aiJournalPath, claudeCodeCommand, connectionApps, journalErrorText, mcpChoiceOf,
  mcpConnectorUrl, mcpDefaultChoice, mcpDefaultValue, mcpLocked, mcpSourceText, type AiConnection, type McpFeatureState,
} from './mcp-access.ts'

const state = (s: Partial<McpFeatureState>): McpFeatureState =>
  ({ on: true, source: 'app', override: null, note: null, default: null, ...s })
const conn = (apps: AiConnection['apps']): AiConnection =>
  ({ id: 1, client_name: 'Claude', redirect_host: 'claude.ai', apps, created_at: null, last_used_at: null, expires_at: null })

test('verrou : seulement quand l’app ferme la fonctionnalité', () => {
  assert.equal(mcpLocked(state({ on: false, source: 'app' })), true)
  assert.equal(mcpLocked(state({ on: false, source: 'app', override: true })), true)
  assert.equal(mcpLocked(state({ on: true, source: 'app' })), false)
  assert.equal(mcpLocked(state({ on: false, source: 'user', override: false })), false)
  assert.equal(mcpLocked(state({ on: false, source: 'default', default: false })), false)
})

test('choix mcp de la personne : Par défaut / Activée / Désactivée', () => {
  assert.equal(mcpChoiceOf(state({})), 'default')
  assert.equal(mcpChoiceOf(state({ source: 'user', override: true })), 'on')
  assert.equal(mcpChoiceOf(state({ on: false, source: 'user', override: false })), 'off')
  assert.equal(mcpChoiceOf(state({ on: false, source: 'app', override: true })), 'on')
})

test('source : exception de la personne', () => {
  assert.deepEqual(mcpSourceText(state({ source: 'user', override: true })), ['Exception MCP : activée pour cette personne', {}])
  assert.deepEqual(mcpSourceText(state({ on: false, source: 'user', override: false })), ['Exception MCP : désactivée pour cette personne', {}])
})

test('source : réglage global mcp', () => {
  assert.deepEqual(mcpSourceText(state({ source: 'default', default: true })), ['Réglage MCP global : activée pour tous', {}])
  assert.deepEqual(mcpSourceText(state({ on: false, source: 'default', default: false })), ['Réglage MCP global : désactivée pour tous', {}])
})

test('source : app ouverte, app fermée, exception gardée', () => {
  assert.deepEqual(mcpSourceText(state({})), ['Comme dans l’app : activée', {}])
  assert.deepEqual(mcpSourceText(state({ on: false })), ['Fermée dans l’app : fermée aussi pour le MCP', {}])
  assert.deepEqual(mcpSourceText(state({ on: false, override: true, note: 'essai' })),
    ['Fermée dans l’app : fermée aussi pour le MCP (exception MCP gardée : activée)', {}])
  assert.deepEqual(mcpSourceText(state({ on: false, override: false })),
    ['Fermée dans l’app : fermée aussi pour le MCP (exception MCP gardée : désactivée)', {}])
})

test('MCP par défaut : suit l’app, ouvert ou fermé pour tous, aller-retour', () => {
  assert.equal(mcpDefaultChoice(null), 'app')
  assert.equal(mcpDefaultChoice(undefined), 'app')
  assert.equal(mcpDefaultChoice(true), 'on')
  assert.equal(mcpDefaultChoice(false), 'off')
  for (const v of [null, true, false]) assert.equal(mcpDefaultValue(mcpDefaultChoice(v)), v)
})

test('adresses d’administration : canal mcp en suffixe, clé encodée', () => {
  assert.equal(ADMIN_MCP_PATH, '/api/cm/admin/mcp')
  assert.equal(adminUserMcpPath(7), '/api/cm/admin/users/7/mcp')
  assert.equal(adminFeaturePath('flags'), '/api/cm/admin/features/flags')
  assert.equal(adminFeaturePath('flags', 'app'), '/api/cm/admin/features/flags')
  assert.equal(adminFeaturePath('brick.x', 'mcp'), '/api/cm/admin/features/brick.x?channel=mcp')
  assert.equal(adminFeaturePath('a/b c', 'mcp'), '/api/cm/admin/features/a%2Fb%20c?channel=mcp')
  assert.equal(adminUserFeaturePath(7, 'kind_story'), '/api/cm/admin/users/7/features/kind_story')
  assert.equal(adminUserFeaturePath(7, 'brick.x', 'mcp'), '/api/cm/admin/users/7/features/brick.x?channel=mcp')
  assert.equal(adminUserFeaturePath(7, 'a/b', 'app'), '/api/cm/admin/users/7/features/a%2Fb')
})

test('adresses des Connexions IA et du journal', () => {
  assert.equal(aiConnectionsPath(), '/api/cm/ai-connections')
  assert.equal(aiConnectionPath(42), '/api/cm/ai-connections/42')
  assert.equal(aiJournalPath(), '/api/cm/ai-connections/journal')
  assert.equal(aiJournalPath(null, 20), '/api/cm/ai-connections/journal?limit=20')
  assert.equal(aiJournalPath('120'), '/api/cm/ai-connections/journal?cursor=120')
  assert.equal(aiJournalPath(120, 50), '/api/cm/ai-connections/journal?cursor=120&limit=50')
})

test('vue des Connexions IA : cachée, éteinte, coupée, prête', () => {
  assert.equal(aiConnectionsView(null), 'hidden')
  assert.equal(aiConnectionsView({ mcp_enabled: false, mcp_global_enabled: true, connections: [] }), 'hidden')
  assert.equal(aiConnectionsView({ mcp_enabled: false, mcp_global_enabled: false, connections: [conn({})] }), 'user_off')
  assert.equal(aiConnectionsView({ mcp_enabled: true, mcp_global_enabled: false, connections: [] }), 'paused')
  assert.equal(aiConnectionsView({ mcp_enabled: true, mcp_global_enabled: true, connections: [] }), 'ready')
  assert.equal(aiConnectionsView({ mcp_enabled: true, connections: [] }), 'ready')
})

test('apps d’une connexion : Content puis Community, inconnue ensuite', () => {
  assert.deepEqual(connectionApps(conn({ community: 'read', zz: 'write', content: 'write' })),
    [{ app: 'content', level: 'write' }, { app: 'community', level: 'read' }, { app: 'zz', level: 'write' }])
  assert.deepEqual(connectionApps(conn({})), [])
})

test('adresse du connecteur et commande Claude Code', () => {
  assert.equal(mcpConnectorUrl('https://cm.chapote.fr'), 'https://cm.chapote.fr/mcp')
  assert.equal(mcpConnectorUrl('https://cm.chapote.fr/'), 'https://cm.chapote.fr/mcp')
  assert.equal(claudeCodeCommand('https://cm.chapote.fr/mcp'), 'claude mcp add --transport http cm https://cm.chapote.fr/mcp')
})

test('codes d’erreur du journal : textes connus, code inconnu tel quel', () => {
  for (const code of ['mcp_off', 'mcp_global_off', 'waitlist', 'scope', 'app_off', 'feature_off']) {
    assert.notEqual(journalErrorText(code), code)
    assert.ok(MCP_ACCESS_TEXTS.includes(journalErrorText(code)))
  }
  assert.equal(journalErrorText('http_500'), 'http_500')
  assert.equal(journalErrorText('constructor'), 'constructor')
})

test('chaque texte de source est dans la liste à traduire', () => {
  const states = [state({}), state({ on: false }), state({ on: false, override: true }), state({ on: false, override: false }),
    state({ source: 'user', override: true }), state({ on: false, source: 'user', override: false }),
    state({ source: 'default' }), state({ on: false, source: 'default' })]
  for (const s of states) assert.ok(MCP_ACCESS_TEXTS.includes(mcpSourceText(s)[0]))
})
