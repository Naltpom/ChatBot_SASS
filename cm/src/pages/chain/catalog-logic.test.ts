import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Brick, Catalog, Definition, Template } from '../../core/apps/chain/rules/chain.ts'
import { CATALOG_TEXTS, JOBS, templateView, templatesByJob } from './catalog-logic.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs.
const dictDir = new URL('../../lib/i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}
const pageSource = readFileSync(new URL('./TemplatesCatalogPage.tsx', import.meta.url), 'utf8')

const brick = (key: string, label: string): Brick =>
  ({ key, kind: 'action', version: 1, provider: key.split('.')[0], label, summary: label, params: { type: 'object' }, outputs: {} })

const DEF: Definition = {
  trigger: { key: 'content.video.age', version: 1, params: { hours: 48 } },
  conditions: [{ key: 'content.video.metric', version: 1, params: { min: 100 } }],
  steps: [
    { key: 'chain.flow.if', version: 1, params: {}, then: [{ key: 'content.post.add_platforms', version: 1, params: {} }] },
    { key: 'content.video.metric', version: 1, params: { min: 200 } },
  ],
}

const template = (key: string, jobs: string[], missing: Template['missing'] = []): Template =>
  ({ key, provider: 'content', jobs, title: key, description: '', gain: '', definition: DEF, missing })

const catalog = (templates: Template[], bricks: Brick[] = []): Catalog => ({ bricks, templates, choices: {} })
const same = (k: string, p?: Record<string, string | number>) =>
  Object.entries(p ?? {}).reduce((s, [n, v]) => s.replace(`{${n}}`, String(v)), k)

test('les sept métiers, toujours dans le même ordre, même sans modèle', () => {
  const sections = templatesByJob(catalog([template('a', ['agency', 'video_creator'])]))
  const order = ['video_creator', 'streamer', 'podcaster', 'community_manager', 'social_media_manager', 'clipper', 'agency']
  assert.deepEqual(sections.map(s => s.key), order)
  assert.deepEqual(JOBS.map(j => j.key), order)
  assert.deepEqual((sections.find(s => s.key === 'streamer') ?? assert.fail('streamer')).templates, [])
})

test('un modèle à deux métiers est rangé sous les deux', () => {
  const sections = templatesByJob(catalog([template('a', ['video_creator', 'clipper']), template('b', ['clipper'])]))
  const keysOf = (job: string) => (sections.find(s => s.key === job) ?? assert.fail(job)).templates.map(x => x.key)
  assert.deepEqual(keysOf('video_creator'), ['a'])
  assert.deepEqual(keysOf('clipper'), ['a', 'b'])
})

test('modèle disponible : état « Disponible » et lien de pré-remplissage', () => {
  const v = templateView(template('content.catch_up', ['video_creator']), catalog([]), same)
  assert.equal(v.available, true)
  assert.deepEqual(v.states, ['Disponible'])
  assert.equal(v.href, '/chain/new?modele=content.catch_up')
})

test('modèle à brique manquante : une ligne par brique avec sa raison, sans lien', () => {
  const tpl = template('x', ['streamer'], [
    { key: 'a.cut', reason: 'cut' }, { key: 'b.announced', reason: 'announced' }, { key: 'c.absent', reason: 'absent' },
  ])
  const v = templateView(tpl, catalog([]), same)
  assert.equal(v.available, false)
  assert.equal(v.href, null)
  assert.deepEqual(v.states, [
    'Brique manquante : a.cut (coupée pour vous)',
    'Brique manquante : b.announced (prévue)',
    'Brique manquante : c.absent (indisponible)',
  ])
})

test('briques utilisées : libellé si ouverte, clé sinon, une fois chacune, sous-étapes comprises', () => {
  const open = [brick('content.video.age', 'Âge d’une vidéo'), brick('content.video.metric', 'Chiffre d’une vidéo')]
  const v = templateView(template('x', ['video_creator']), catalog([], open), same)
  assert.deepEqual(v.bricks, ['Âge d’une vidéo', 'Chiffre d’une vidéo', 'chain.flow.if', 'content.post.add_platforms'])
})

test('textes du catalogue et de la page : tous traduits en anglais', () => {
  const page = [...pageSource.matchAll(/\bt\('((?:\\.|[^'])*)'/g)].map(m => m[1])
  assert.ok(page.length > 0)
  assert.deepEqual([...CATALOG_TEXTS, ...page].filter(k => !keys.has(k)), [])
})
