import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { AiJournalEntry } from '../../core/mcp-access.ts'
import { appendJournal, appName, canRevokeAll, connectionAppsText, durationText, journalDetails, revokedText, settingsSummary } from './logic.ts'

const tr = (text: string, values?: Record<string, string | number>) =>
  text.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(values?.[k] ?? `{${k}}`))
const entry = (id: number): AiJournalEntry => ({ id, at: null, client: null, tool: 'list_posts', status: 'ok', error_code: null, duration_ms: null, items: null, object: null })

test('apps d’une connexion : Content puis Community avec leur niveau, app inconnue par son identifiant', () => {
  assert.deepEqual(connectionAppsText({ apps: { future: 'read', community: 'write', content: 'read' } }), [
    { app: 'Content Manager', level: 'Lecture' },
    { app: 'Community Manager', level: 'Lecture et écriture' },
    { app: 'future', level: 'Lecture' },
  ])
  assert.equal(appName('content'), 'Content Manager')
  assert.equal(appName('autre'), 'autre')
})

test('durée : millisecondes sous la seconde, secondes à une décimale dans la langue', () => {
  assert.deepEqual(durationText(240.4, 'fr-FR'), ['{n} ms', { n: 240 }])
  assert.deepEqual(durationText(1540, 'fr-FR'), ['{n} s', { n: '1,5' }])
  assert.deepEqual(durationText(1540, 'en-US'), ['{n} s', { n: '1.5' }])
})

test('détails du journal : valeurs connues seulement, client et objet tels quels', () => {
  assert.equal(journalDetails({ client: 'Claude', object: 'post 12', items: 3, duration_ms: 80 }, tr, 'fr-FR'), 'Claude · post 12 · 3 éléments · 80 ms')
  assert.equal(journalDetails({ client: null, object: null, items: 1, duration_ms: null }, tr, 'fr-FR'), '1 élément')
  assert.equal(journalDetails({ client: null, object: null, items: null, duration_ms: null }, tr, 'fr-FR'), '')
})

test('pages du journal : à la suite, sans doublon', () => {
  assert.deepEqual(appendJournal([entry(3), entry(2)], [entry(2), entry(1)]).map(e => e.id), [3, 2, 1])
})

test('tout révoquer : retour selon le nombre, proposé à partir de deux connexions', () => {
  assert.deepEqual(revokedText(0), ['Aucune connexion à révoquer.'])
  assert.deepEqual(revokedText(1), ['Connexion révoquée.'])
  assert.deepEqual(revokedText(4), ['{n} connexions révoquées.', { n: 4 }])
  assert.equal(canRevokeAll(1), false)
  assert.equal(canRevokeAll(2), true)
})

test('sommaire des Réglages : absent si la rubrique l’est, coupure globale, nombre de connexions', () => {
  assert.equal(settingsSummary('hidden', 3), null)
  assert.deepEqual(settingsSummary('paused', 2), ['MCP temporairement coupé pour tous'])
  assert.deepEqual(settingsSummary('ready', 0), ['Aucune connexion'])
  assert.deepEqual(settingsSummary('user_off', 1), ['1 connexion'])
  assert.deepEqual(settingsSummary('ready', 5), ['{n} connexions', { n: 5 }])
})
