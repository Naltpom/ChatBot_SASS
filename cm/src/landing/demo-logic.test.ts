import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { PLATFORM_IDS } from '../core/socle/platforms.ts'
import { kindLabel } from '../core/apps/content/composer/post-kinds.ts'
import {
  DEMO_KIND, DEMO_KINDS, DEMO_TITLE, WHEN, choiceNames, choosable, demoNets, doneText, finalStatuses, hintText,
  parseDemoChoice, programText, statusText, type Status,
} from './demo-logic.ts'
import { networkStates } from './platforms-logic.ts'

const today = demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' }))
const open = demoNets(networkStates({ meta: 'avance', tiktok: 'accepte' }))

test('les 7 réseaux du registre, Meta grisés « Bientôt » tant que l’accès Meta est standard', () => {
  assert.deepEqual(today.map(n => n.platform), [...PLATFORM_IDS])
  const off = today.filter(n => n.off)
  assert.deepEqual(off.map(n => n.platform), ['instagram', 'threads', 'facebook'])
  for (const n of off) assert.equal(n.badge, 'Bientôt')
  for (const n of today.filter(x => !x.off)) assert.equal(n.badge, null)
  assert.deepEqual(choosable(today), ['tiktok', 'youtube', 'podcast', 'linkedin'])
})

test('statut final : TikTok à terminer dans TikTok pendant l’audit, les autres publiées', () => {
  const final = finalStatuses(choosable(today), today)
  assert.deepEqual(final, { tiktok: 'inbox', youtube: 'ok', podcast: 'ok', linkedin: 'ok' })
  assert.deepEqual(finalStatuses(choosable(open), open), Object.fromEntries(PLATFORM_IDS.map(p => [p, 'ok'])))
})

test('accès Meta avancé et audit accepté : tout est choisissable', () => {
  assert.deepEqual(choosable(open), [...PLATFORM_IDS])
})

test('choix gardé : relu, remis dans l’ordre, réseaux fermés retirés', () => {
  assert.deepEqual(parseDemoChoice(JSON.stringify({ nets: ['linkedin', 'tiktok'], when: 'demain' }), today),
    { nets: ['tiktok', 'linkedin'], when: 'demain' })
  // Un réseau fermé aux clients dans le choix gardé.
  assert.deepEqual(parseDemoChoice(JSON.stringify({ nets: ['tiktok', 'youtube', 'instagram'], when: 'soir' }), today),
    { nets: ['tiktok', 'youtube'], when: 'soir' })
  assert.equal(parseDemoChoice(JSON.stringify({ nets: ['instagram'], when: 'soir' }), today), null)
  assert.deepEqual(parseDemoChoice(JSON.stringify({ nets: ['instagram'], when: 'soir' }), open), { nets: ['instagram'], when: 'soir' })
})

test('choix gardé illisible : null', () => {
  for (const raw of [null, '', 'pas du json', 'null', '42', '[]', '{"nets":[],"when":"soir"}', '{"nets":["tiktok"],"when":"midi"}', '{"nets":"tiktok","when":"soir"}']) {
    assert.equal(parseDemoChoice(raw, today), null, String(raw))
  }
})

test('noms du choix, dans l’ordre du registre', () => {
  assert.deepEqual(choiceNames({ nets: ['linkedin', 'youtube'], when: 'soir' }, today), ['YouTube', 'LinkedIn'])
})

test('textes du statut, du bouton, de l’aide et de la fin', () => {
  assert.deepEqual(statusText('inbox', 'TikTok'), { text: 'À terminer dans {app}', vars: { app: 'TikTok' } })
  assert.deepEqual(statusText('ok', 'YouTube'), { text: 'Publiée' })
  assert.deepEqual(statusText('prog', 'YouTube'), { text: 'Programmée' })
  assert.deepEqual(doneText(['ok', 'ok']), { text: 'Publié sur {n} comptes, à l’heure.', vars: { n: 2 } })
  assert.deepEqual(doneText(['inbox', 'ok']), { text: 'Envoyé à l’heure sur {n} comptes.', vars: { n: 2 } })
  assert.deepEqual(doneText(['inbox']), { text: 'Envoyé à l’heure sur {n} compte.', vars: { n: 1 } })
  assert.deepEqual(programText(0, false), { text: 'Planifier' })
  assert.deepEqual(programText(1, true), { text: 'Planifier sur {n} compte', vars: { n: 1 } })
  assert.equal(hintText(0, null), 'Choisis au moins un compte.')
  assert.equal(hintText(2, null), 'Choisis l’heure.')
  assert.equal(hintText(2, 'soir'), '')
})

test('grille des types : « Vidéo » choisie', () => {
  assert.equal(DEMO_KINDS[0], DEMO_KIND)
  assert.equal(kindLabel(DEMO_KIND), 'Vidéo')
})

// Textes passés à t() par variable : `npm run i18n:check` ne les voit pas. Même lecture des clés que lui.
test('chaque texte de la démo a sa traduction anglaise', () => {
  const dir = new URL('../lib/i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  const statuses: Status[] = ['prog', 'run', 'ok', 'inbox']
  const texts = [
    DEMO_TITLE, ...Object.values(WHEN).map(w => w.label), ...DEMO_KINDS.map(kindLabel),
    ...statuses.map(s => statusText(s, 'TikTok').text), ...[['ok'], ['ok', 'ok'], ['inbox'], ['inbox', 'ok']].map(s => doneText(s as Status[]).text),
    ...[0, 1, 2].map(n => programText(n, n > 0).text), hintText(0, null), hintText(1, null),
    ...today.flatMap(n => (n.badge ? [n.badge] : [])),
  ]
  assert.deepEqual([...new Set(texts)].filter(s => !keys.has(s)), [])
})
