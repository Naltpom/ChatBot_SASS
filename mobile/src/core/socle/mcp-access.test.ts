// FICHIER COPIÉ depuis shared/cm-core/socle/mcp-access.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ADMIN_MCP_PATH, AGENT_PUBLISH, AGENT_PUBLISH_STEPS, JOURNAL_STATUS, LEVEL_TEXT, MCP_ACCESS_TEXTS, MCP_DEFAULT_LABEL, MCP_NOTE_MAX, OTHER_ASSISTANTS,
  adminFeaturePath, adminUserFeaturePath, adminUserMcpPath, aiConnectionPath, aiConnectionsPath, aiConnectionsSummary,
  agentPublishScript, aiConnectionsView, aiJournalPath, appendJournal, base64Text, claudeCodeCommand, claudeConnectorLink, connectionAppLines,
  connectionApps, connectionName, cursorInstallLink, durationText, hostLabel, journalErrorText, journalStatus, mcpChoiceOf,
  mcpConnectorUrl, mcpDefaultChoice, mcpDefaultConfirm, mcpDefaultValue, mcpGlobalNote, mcpLocked, mcpSourceText,
  vscodeInstallLink, type AiConnection, type AiConnectionsView, type AiJournalEntry, type McpFeatureState,
} from './mcp-access.ts'

const state = (s: Partial<McpFeatureState>): McpFeatureState =>
  ({ on: true, source: 'app', override: null, note: null, default: null, ...s })
const conn = (apps: AiConnection['apps']): AiConnection =>
  ({ id: 1, client_name: 'Claude', redirect_host: 'claude.ai', apps, created_at: null, last_used_at: null, expires_at: null })
const entry = (id: number): AiJournalEntry =>
  ({ id, at: null, client: null, tool: 'list_posts', status: 'ok', error_code: null, duration_ms: null, items: null, object: null })
const CONNECTOR = 'https://cm.chapote.fr/mcp'
const tr = (text: string, values?: Record<string, string | number>) =>
  `[${text.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(values?.[k] ?? `{${k}}`))}]`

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

test('lien « Ajouter à Claude » : connecteur personnalisé prérempli sur claude.ai', () => {
  assert.equal(claudeConnectorLink('https://cm.chapote.fr/mcp'),
    'https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Chapote%20CM&connectorUrl=https%3A%2F%2Fcm.chapote.fr%2Fmcp')
  assert.equal(claudeConnectorLink('https://x.test/mcp?a=1&b=2', 'A & B'),
    'https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=A%20%26%20B&connectorUrl=https%3A%2F%2Fx.test%2Fmcp%3Fa%3D1%26b%3D2')
})

test('base64 du texte en UTF-8, comme Buffer, pour chaque longueur de reste', () => {
  for (const text of ['', 'a', 'ab', 'abc', 'abcd', '{"url":"https://cm.chapote.fr/mcp"}', 'éà€😀'])
    assert.equal(base64Text(text), Buffer.from(text, 'utf8').toString('base64'))
})

test('lien d’installation VS Code : configuration http encodée', () => {
  assert.equal(vscodeInstallLink('https://cm.chapote.fr/mcp'),
    'vscode:mcp/install?%7B%22name%22%3A%22chapote-cm%22%2C%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fcm.chapote.fr%2Fmcp%22%7D')
  assert.equal(vscodeInstallLink('https://x.test/mcp?a=1&b=2', 'A & B'),
    `vscode:mcp/install?${encodeURIComponent('{"name":"A & B","type":"http","url":"https://x.test/mcp?a=1&b=2"}')}`)
})

test('lien d’installation Cursor : nom encodé, configuration en base64 encodée', () => {
  assert.equal(cursorInstallLink('https://cm.chapote.fr/mcp'),
    'cursor://anysphere.cursor-deeplink/mcp/install?name=chapote-cm&config=eyJ1cmwiOiJodHRwczovL2NtLmNoYXBvdGUuZnIvbWNwIn0%3D')
  assert.equal(cursorInstallLink('https://x.test/mcp?a=1', 'A & B'),
    `cursor://anysphere.cursor-deeplink/mcp/install?name=A%20%26%20B&config=${encodeURIComponent(Buffer.from('{"url":"https://x.test/mcp?a=1"}').toString('base64'))}`)
})

test('autres assistants : ChatGPT, Perplexity, Mistral, pages https, étapes à traduire', () => {
  assert.deepEqual(OTHER_ASSISTANTS.map(a => [a.id, a.name, a.url]), [
    ['chatgpt', 'ChatGPT', 'https://chatgpt.com'],
    ['perplexity', 'Perplexity', 'https://www.perplexity.ai'],
    ['mistral', 'Mistral (Le Chat)', 'https://chat.mistral.ai'],
  ])
  for (const a of OTHER_ASSISTANTS) assert.ok(MCP_ACCESS_TEXTS.includes(a.steps))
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

test('MCP par défaut : libellés courts communs, confirmation pour tous seulement', () => {
  assert.deepEqual(MCP_DEFAULT_LABEL, { app: 'Suit l’app', on: 'Ouvert', off: 'Fermé' })
  assert.equal(mcpDefaultConfirm('app'), null)
  const message = '« {name} » : ce réglage MCP vaut pour toutes les personnes sans exception MCP ; il n’ouvre jamais ce que l’app ferme.'
  assert.deepEqual(mcpDefaultConfirm('on'), { title: 'Ouvrir le MCP pour tout le monde ?', message, label: 'Ouvrir pour tous', danger: false })
  assert.deepEqual(mcpDefaultConfirm('off'), { title: 'Fermer le MCP pour tout le monde ?', message, label: 'Fermer pour tous', danger: true })
})

test('note de l’interrupteur global : vide effacée, espaces retirés, 300 caractères au plus', () => {
  assert.equal(MCP_NOTE_MAX, 300)
  assert.equal(mcpGlobalNote('   '), null)
  assert.equal(mcpGlobalNote(' incident '), 'incident')
  assert.equal(mcpGlobalNote('x'.repeat(400))?.length, 300)
})

test('sommaire des Réglages : absent, coupé pour la personne ou pour tous, nombre de connexions', () => {
  assert.equal(aiConnectionsSummary('hidden', 3), null)
  assert.deepEqual(aiConnectionsSummary('user_off', 1), ['MCP non disponible pour ce compte', {}])
  assert.deepEqual(aiConnectionsSummary('paused', 2), ['MCP temporairement coupé pour tous', {}])
  assert.deepEqual(aiConnectionsSummary('ready', 0), ['Aucune connexion', {}])
  assert.deepEqual(aiConnectionsSummary('ready', 1), ['1 connexion', {}])
  assert.deepEqual(aiConnectionsSummary('ready', 5), ['{n} connexions', { n: 5 }])
})

test('nom et hôte d’une connexion : valeurs de l’API telles quelles, repli et boucle locale traduits', () => {
  assert.equal(connectionName({ client_name: ' Claude ' }, tr), 'Claude')
  assert.equal(connectionName({ client_name: null }, tr), '[Assistant sans nom]')
  assert.equal(connectionName({ client_name: '  ' }, tr), '[Assistant sans nom]')
  assert.equal(hostLabel('claude.ai', tr), 'claude.ai')
  for (const host of ['localhost', 'localhost:33418', '127.0.0.1:8080', '[::1]:9000', 'LOCALHOST'])
    assert.equal(hostLabel(host, tr), `[Une application de cet ordinateur (${host})]`, host)
  assert.equal(hostLabel('localhost.example.com', tr), 'localhost.example.com')
})

test('apps confiées : nom de l’app et niveau, app inconnue par son identifiant', () => {
  assert.deepEqual(connectionAppLines(conn({ community: 'write', autre: 'read', content: 'read' })), [
    { app: 'content', name: 'Content Manager', level: 'Lecture seule' },
    { app: 'community', name: 'Community Manager', level: 'Lecture et actions' },
    { app: 'autre', name: 'autre', level: 'Lecture seule' },
  ])
})

test('statut d’un appel du journal ; valeur inconnue en gris', () => {
  assert.deepEqual(journalStatus('ok'), { text: 'Réussi', tone: 'ok' })
  assert.deepEqual(journalStatus('error'), { text: 'Erreur', tone: 'danger' })
  assert.deepEqual(journalStatus('denied'), { text: 'Refusé', tone: 'warn' })
  assert.deepEqual(journalStatus('bizarre'), { text: 'bizarre', tone: 'muted' })
  assert.deepEqual(journalStatus('constructor'), { text: 'constructor', tone: 'muted' })
})

test('durée : millisecondes sous la seconde, secondes à une décimale dans la langue', () => {
  assert.deepEqual(durationText(12.4, 'fr-FR'), ['{n} ms', { n: 12 }])
  assert.deepEqual(durationText(1540, 'fr-FR'), ['{n} s', { n: '1,5' }])
  assert.deepEqual(durationText(1540, 'en-US'), ['{n} s', { n: '1.5' }])
  assert.deepEqual(durationText(2000, 'fr-FR'), ['{n} s', { n: '2,0' }])
  assert.deepEqual(durationText(999.7, 'fr-FR'), ['{n} s', { n: '1,0' }])
})

test('pages du journal à la suite, sans doublon', () => {
  assert.deepEqual(appendJournal([entry(3), entry(2)], [entry(2), entry(1)]).map(e => e.id), [3, 2, 1])
  assert.deepEqual(appendJournal([], [entry(1)]).map(e => e.id), [1])
})

test('libellés communs au site et à l’app figés', () => {
  assert.deepEqual(LEVEL_TEXT, { read: 'Lecture seule', write: 'Lecture et actions' })
  assert.deepEqual(Object.fromEntries(Object.entries(JOURNAL_STATUS).map(([k, v]) => [k, v.text])),
    { ok: 'Réussi', error: 'Erreur', denied: 'Refusé' })
})

test('chaque texte rendu par les Connexions IA et le MCP par défaut est dans la liste à traduire', () => {
  const views: AiConnectionsView[] = ['user_off', 'paused', 'ready']
  const texts = [
    ...views.flatMap(v => [0, 1, 2].map(n => aiConnectionsSummary(v, n)?.[0] ?? '')),
    ...Object.values(LEVEL_TEXT), ...['ok', 'error', 'denied'].map(s => journalStatus(s).text),
    durationText(10, 'fr-FR')[0], durationText(2000, 'fr-FR')[0], ...Object.values(MCP_DEFAULT_LABEL),
    ...(['on', 'off'] as const).flatMap(c => { const a = mcpDefaultConfirm(c); return a ? [a.title, a.message, a.label] : [] }),
  ]
  const asked: string[] = []
  const spy = (text: string) => { asked.push(text); return text }
  connectionName({ client_name: null }, spy)
  hostLabel('localhost:1', spy)
  asked.push(...OTHER_ASSISTANTS.map(a => a.steps))
  assert.deepEqual([...texts, ...asked].filter(s => !MCP_ACCESS_TEXTS.includes(s)), [])
  assert.equal(new Set(MCP_ACCESS_TEXTS).size, MCP_ACCESS_TEXTS.length)
})

test('publier depuis un agent : étapes dans l’ordre des outils, textes à traduire', () => {
  assert.deepEqual(AGENT_PUBLISH_STEPS.map(s => s.tool),
    ['content_list_accounts', 'content_create_media_post', 'curl -X PUT', 'content_submit_post', 'content_get_post'])
  for (const text of [...Object.values(AGENT_PUBLISH), ...AGENT_PUBLISH_STEPS.map(s => s.text)]) assert.ok(MCP_ACCESS_TEXTS.includes(text), text)
  assert.match(AGENT_PUBLISH.prompt, /https:\/\/\S+\.mp4/)
})

test('exemple de l’agent : adresse du connecteur, outils dans l’ordre, envoi en morceaux de 8 Mio', () => {
  const url = mcpConnectorUrl('https://cm.chapote.fr/')
  const script = agentPublishScript(url, s => s)
  assert.equal(script.split('\n')[1], 'claude mcp add --transport http cm https://cm.chapote.fr/mcp')
  const at = (needle: string) => { const i = script.indexOf(needle); assert.ok(i >= 0, needle); return i }
  const order = ['content_list_accounts', 'content_create_media_post', 'split -b 8388608 -d -a 4 clip.mp4 part_',
    '"${PARTS_URL/\\{index\\}/$i}"', '"$COVER_URL"', 'content_submit_post', 'content_get_post'].map(at)
  assert.deepEqual(order, [...order].sort((a, b) => a - b))
  assert.match(script, /"file": \{"name": "clip\.mp4", "size": \d+\}/)
})

test('exemple de l’agent : chaque commentaire traduit, chaque commande telle quelle', () => {
  const fr = agentPublishScript(CONNECTOR, s => s).split('\n')
  const en = agentPublishScript(CONNECTOR, tr).split('\n')
  assert.equal(en.length, fr.length)
  fr.forEach((line, i) => {
    const said = /^# \S/.test(line)
    assert.equal(en[i], said ? `# [${line.slice(2)}]` : line)
    if (said) assert.ok(MCP_ACCESS_TEXTS.includes(line.slice(2)), line)
  })
  assert.equal(fr.filter(l => /^# \S/.test(l)).length, 8)
})
