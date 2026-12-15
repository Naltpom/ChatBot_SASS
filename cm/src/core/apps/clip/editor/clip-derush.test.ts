// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-derush.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { derushPath, type Clip, type Cut, type Settings } from '../jobs/clip.ts'
import { payload } from './clip-editor.ts'
import { costRows, optionsOf } from '../jobs/clip-jobs.ts'
import {
  AI_NOTE, BREATH_RANGE, CUT_KINDS, CUT_KIND_LABEL, DERUSH_CHOICES, DERUSH_HINT, MIN_FINAL, RHYTHMS, RHYTHM_LABEL, RHYTHM_NAMES,
  SETTING_KEYS, SETTING_LABEL, SILENCE_RANGE, activeSpans, changeSetting, cleanCuts, cutGroups, derushBody, derushPreset, derushValues,
  dropCut, finalDuration, fmtSec, normalizeDerush, offTopicProposals, rhythmOf, setCutActive, skipTarget, tooShortAfterCuts,
} from './clip-derush.ts'

// Le fichier est recopié dans cm/src/core et mobile/src/core : cuts.py se cherche en remontant depuis l'emplacement du test.
function readApi(rel: string): string {
  let dir = new URL('./', import.meta.url)
  for (let i = 0; i < 10; i++) {
    const file = new URL(rel, dir)
    if (existsSync(file)) return readFileSync(file, 'utf8')
    dir = new URL('../', dir)
  }
  throw new Error(`${rel} introuvable`)
}

const pyValue = (v: string): number | boolean => v === 'True' ? true : v === 'False' ? false : Number(v)
const pyTuple = (src: string, name: string): string[] => {
  const m = src.match(new RegExp(`^${name}\\s*=\\s*\\(([^)]*)\\)`, 'm'))
  assert.ok(m, name)
  return m[1].split(',').map(x => x.trim().replaceAll('"', '')).filter(Boolean)
}

test('table des rythmes identique à celle de api/src/cm/apps/clip/cuts.py', () => {
  const src = readApi('api/src/cm/apps/clip/cuts.py')
  const block = src.match(/^RHYTHMS:[^=]*=\s*\{([\s\S]*?)^\}/m)
  assert.ok(block, 'RHYTHMS introuvable dans cuts.py')
  const py: Record<string, Record<string, number | boolean>> = {}
  for (const [, name, body] of block[1].matchAll(/"(\w+)":\s*\{([^}]*)\}/g)) {
    py[name] = Object.fromEntries([...body.matchAll(/"(\w+)":\s*(True|False|[\d.]+)/g)].map(([, k, v]) => [k, pyValue(v)]))
  }
  assert.deepEqual(py, RHYTHMS)
  assert.deepEqual(pyTuple(src, 'RHYTHM_NAMES'), RHYTHM_NAMES)
  assert.deepEqual(pyTuple(src, 'SETTING_KEYS'), SETTING_KEYS)
  assert.deepEqual(pyTuple(src, 'KINDS'), CUT_KINDS)
  assert.deepEqual(pyTuple(src, 'SILENCE_RANGE').map(Number), SILENCE_RANGE)
  assert.deepEqual(pyTuple(src, 'BREATH_RANGE').map(Number), BREATH_RANGE)
  assert.equal(Number(src.match(/^MIN_FINAL\s*=\s*([\d.]+)/m)?.[1]), MIN_FINAL)
})

test('choisir Nerveux donne les six réglages de la table ; changer le seuil donne « Personnalisé »', () => {
  const nervous = derushPreset('nervous')
  assert.deepEqual(nervous, { rhythm: 'nervous', ...RHYTHMS.nervous })
  assert.deepEqual(derushValues(nervous), RHYTHMS.nervous)
  const custom = changeSetting(nervous, { silence_min: 0.5 })
  assert.equal(custom.rhythm, 'custom')
  assert.equal(custom.silence_min, 0.5)
  assert.equal(custom.breath, RHYTHMS.nervous.breath)
  assert.equal(RHYTHM_LABEL[custom.rhythm], 'Personnalisé')
  assert.equal(changeSetting(custom, { silence_min: 0.35 }).rhythm, 'nervous')
  assert.equal(changeSetting(derushPreset('light'), { false_starts: true, silence_min: 0.6, breath: 0.2 }).rhythm, 'normal')
})

test('réglages bornés et recalculés comme au serveur', () => {
  assert.deepEqual(normalizeDerush(null), { rhythm: 'none' })
  assert.deepEqual(normalizeDerush({ rhythm: 'none', silence_min: 1 }), { rhythm: 'none' })
  assert.deepEqual(normalizeDerush({ rhythm: 'bidon' as never }), { rhythm: 'none' })
  assert.deepEqual(normalizeDerush({ rhythm: 'custom' }), { rhythm: 'normal', ...RHYTHMS.normal })
  const d = normalizeDerush({ rhythm: 'light', silence_min: 9, breath: -1 })
  assert.equal(d.silence_min, SILENCE_RANGE[1]); assert.equal(d.breath, BREATH_RANGE[0]); assert.equal(d.rhythm, 'custom')
  assert.equal(normalizeDerush({ rhythm: 'normal', silence_min: 0.1 }).silence_min, SILENCE_RANGE[0])
  assert.equal(rhythmOf({ ...RHYTHMS.light }), 'light')
  assert.equal(rhythmOf({ ...RHYTHMS.light, fillers: false }), 'custom')
  assert.deepEqual(derushValues({ rhythm: 'none' }), RHYTHMS.normal)
})

const cut = (start: number, end: number, kind: Cut['kind'] = 'silence', active = true): Cut => ({ start, end, kind, reason: '', active })
const clip = (p: Partial<Clip> = {}): Clip => ({
  id: 'c1', start: 10, end: 40, title: 'Titre', hook: 'Accroche', reason: '', score: null, caption: '', hashtags: [], status: 'draft', ...p,
})

test('durée finale : bornes moins la réunion des coupes actives, rien sans dérush', () => {
  const cuts = [cut(12, 14), cut(13, 15, 'filler'), cut(20, 21, 'off_topic', false), cut(5, 11), cut(39.5, 50), cut(30, 30.01)]
  const c = clip({ derush: derushPreset('normal'), cuts })
  assert.deepEqual(activeSpans(c), [[10, 11], [12, 15], [39.5, 40]])
  assert.equal(Math.round(finalDuration(c) * 1000) / 1000, 25.5)
  assert.equal(finalDuration({ ...c, derush: { rhythm: 'none' } }), 30)
  assert.equal(finalDuration({ ...c, derush: undefined }), 30)
  assert.equal(finalDuration(clip({ start: 5, end: 5 })), 0)
  assert.deepEqual(cleanCuts(cuts, 10, 40).map(x => [x.start, x.end]), [[10, 11], [12, 14], [13, 15], [20, 21], [39.5, 40]])
  assert.equal(tooShortAfterCuts(clip({ derush: derushPreset('normal'), cuts: [cut(10, 38)] })), true)
  assert.equal(tooShortAfterCuts(clip({ derush: { rhythm: 'none' }, cuts: [cut(10, 38)] })), false)
})

test('lecture : une coupe active est sautée jusqu’à sa fin', () => {
  const spans: [number, number][] = [[12, 15], [20, 21]]
  assert.equal(skipTarget(12, spans), 15)
  assert.equal(skipTarget(14.9, spans), 15)
  assert.equal(skipTarget(14.995, spans), null)
  assert.equal(skipTarget(15, spans), null)
  assert.equal(skipTarget(11.99, spans), null)
  assert.equal(skipTarget(20.5, spans), 21)
})

test('liste des coupes : par sorte, propositions hors sujet à part, activer, refuser', () => {
  const cuts = [cut(11, 12), cut(13, 13.5, 'filler'), cut(14, 15, 'silence', false), cut(20, 25, 'off_topic', false), cut(30, 32, 'off_topic')]
  const groups = cutGroups(cuts)
  assert.deepEqual(groups.map(g => [g.kind, g.rows.map(r => r.index), g.seconds]), [['silence', [0, 2], 1], ['filler', [1], 0.5], ['off_topic', [4], 2]])
  assert.equal(groups[0].label, CUT_KIND_LABEL.silence)
  assert.deepEqual(offTopicProposals(cuts).map(r => r.index), [3])
  const accepted = setCutActive(cuts, 3, true)
  assert.equal(accepted[3].active, true); assert.equal(cuts[3].active, false)
  assert.deepEqual(offTopicProposals(accepted), [])
  assert.deepEqual(dropCut(cuts, 3).map(c => c.start), [11, 13, 14, 30])
})

test('route du calcul : chemin et corps', () => {
  assert.equal(derushPath('20261204-1'), '/api/cm/admin/proto-cut/jobs/20261204-1/derush')
  const d = derushPreset('light')
  assert.deepEqual(derushBody(clip({ cuts: [cut(11, 12)] }), d), { start: 10, end: 40, derush: d, cuts: [cut(11, 12)], title: 'Titre', hook: 'Accroche' })
  assert.deepEqual(derushBody(clip({ title: '', hook: '' }), d), { start: 10, end: 40, derush: d, cuts: [], title: undefined, hook: undefined })
})

test('brouillon : derush et cuts envoyés s’ils existent, sinon absents (le serveur garde les siens)', () => {
  assert.equal('derush' in payload(clip()), false)
  assert.equal('cuts' in payload(clip()), false)
  const p = payload(clip({ derush: derushPreset('normal'), cuts: [] }))
  assert.deepEqual(p.derush, derushPreset('normal'))
  assert.deepEqual(p.cuts, [])
})

test('lancement et réglages : défaut des réglages, outil de coût « Dérush »', () => {
  const s = { montage_auto: false, review: true, clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', model: 'm' } as Settings
  assert.equal('derush' in optionsOf(s), false)
  assert.equal(optionsOf({ ...s, derush: 'normal' }).derush, 'normal')
  assert.deepEqual(costRows({ usd: 0.01, calls: 1, by_model: {}, by_tool: { derush: { usd: 0.01, calls: 1 } } }).map(r => r.label), ['Dérush'])
  assert.deepEqual(DERUSH_CHOICES.map(c => c[0]), ['none', 'light', 'normal', 'nervous'])
})

test('libellés : chaque réglage, sorte, rythme et choix a le sien ; les seuils annoncés sont ceux de la table', () => {
  assert.deepEqual(Object.keys(SETTING_LABEL), [...SETTING_KEYS])
  assert.deepEqual(Object.keys(CUT_KIND_LABEL), [...CUT_KINDS])
  assert.deepEqual(Object.keys(RHYTHM_LABEL), [...RHYTHM_NAMES])
  for (const k of ['light', 'normal', 'nervous'] as const) assert.ok(DERUSH_HINT[k].includes(`${String(RHYTHMS[k].silence_min).replace('.', ',')} s`), k)
  assert.equal(fmtSec(45), '45,0 s'); assert.equal(fmtSec(38.24), '38,2 s')
  assert.equal(AI_NOTE.local, null); assert.ok(AI_NOTE.claude)
})
