import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  autoAccountState, autoProblemsAt, clampPerDay, durationChoice, durationOf, heatBands, heatDuration, heatPeaks, kTokens, sliderFraction, sliderValue,
  snapValue, tiktokCreators,
} from './parts-logic.ts'
import type { Source } from '../../../../core/apps/clip/jobs/clip.ts'
import { AUTO_PROBLEM, SERIES_PROBLEM } from '../../../../core/apps/clip/jobs/clip-jobs.ts'

const src = (o: Partial<Source>): Source => ({ kind: 'url', ...o })

test('heatDuration : durée donnée, puis fiche, puis fin de la courbe', () => {
  assert.equal(heatDuration(src({ duration: 300 }), 120), 120)
  assert.equal(heatDuration(src({ duration: 300 }), 0), 300)
  assert.equal(heatDuration(src({ heatmap: [[0, 10, 0.2], [10, 20, 0.9]] }), null), 20)
  assert.equal(heatDuration(null, null), 0)
})

test('heatBands : position et largeur minimale', () => {
  const bands = heatBands([{ id: 'a', start: 30, end: 60 }, { id: 'b', start: 90, end: 90.1 }], 120, 240)
  assert.deepEqual(bands[0], { id: 'a', x: 60, w: 60 })
  assert.equal(bands[1].x, 180)
  assert.equal(bands[1].w, 2)
  assert.deepEqual(heatBands([{ id: 'a', start: 0, end: 1 }], 0, 240), [])
})

test('heatPeaks : 5 premiers pics, même hauteur que la courbe', () => {
  const peaks = Array.from({ length: 8 }, (_, i) => ({ t: i * 10, value: 1 }))
  const out = heatPeaks(peaks, 100, 200, 70)
  assert.equal(out.length, 5)
  assert.deepEqual(out[1], { t: 10, x: 20, y: 2 })
  assert.equal(heatPeaks([{ t: 50, value: 0 }], 100, 200, 70)[0].y, 70)
  assert.deepEqual(heatPeaks(undefined, 100, 200, 70), [])
})

test('snapValue : bornes et pas, sans erreur d’arrondi', () => {
  assert.equal(snapValue(0.713, 0.4, 0.95, 0.01), 0.71)
  assert.equal(snapValue(2, 0.4, 0.95, 0.01), 0.95)
  assert.equal(snapValue(-1, 0, 0.3, 0.01), 0)
  assert.equal(snapValue(0.1 + 0.2, 0, 1, 0.1), 0.3)
  assert.equal(snapValue(7, 1, 24, 1), 7)
  assert.equal(snapValue(2.26, 0.5, 4, 0.25), 2.25)
})

test('sliderValue et sliderFraction : position sur la piste', () => {
  assert.equal(sliderValue(0, 200, 0.4, 0.95, 0.01), 0.4)
  assert.equal(sliderValue(200, 200, 0.4, 0.95, 0.01), 0.95)
  assert.equal(sliderValue(500, 200, 0, 10, 1), 10)
  assert.equal(sliderValue(-20, 200, 0, 10, 1), 0)
  assert.equal(sliderValue(100, 200, 0, 10, 1), 5)
  assert.equal(sliderValue(50, 0, 3, 10, 1), 3)
  assert.equal(sliderFraction(5, 0, 10), 0.5)
  assert.equal(sliderFraction(20, 0, 10), 1)
  assert.equal(sliderFraction(5, 5, 5), 0)
})

test('durationChoice et durationOf : préréglage ou « autre »', () => {
  assert.equal(durationChoice(20, 60), '1')
  assert.equal(durationChoice(10, 45), 'autre')
  assert.deepEqual(durationOf('2'), { min_sec: 30, max_sec: 90 })
  assert.equal(durationOf('autre'), null)
  assert.equal(durationOf('9'), null)
})

test('kTokens : milliers arrondis', () => {
  assert.equal(kTokens(12600), 13)
  assert.equal(kTokens(null), 0)
})

test('clampPerDay : de 1 à 24 clips par jour, entier', () => {
  assert.equal(clampPerDay(3), 3)
  assert.equal(clampPerDay(0), 1)
  assert.equal(clampPerDay(30), 24)
  assert.equal(clampPerDay(2.6), 3)
  assert.equal(clampPerDay(Number.NaN), 1)
})

test('autoAccountState : coché, ou grisé dans un autre espace', () => {
  const perso = { platform: 'tiktok', id: 1, org_id: null }
  const equipe = { platform: 'youtube', id: 2, org_id: 7 }
  assert.deepEqual(autoAccountState(perso, [], []), { on: false, other: false })
  assert.deepEqual(autoAccountState(perso, ['tiktok:1'], [perso]), { on: true, other: false })
  assert.deepEqual(autoAccountState(equipe, ['tiktok:1'], [perso]), { on: false, other: true })
  assert.deepEqual(autoAccountState({ platform: 'instagram', id: 3 }, ['tiktok:1'], [perso]), { on: false, other: false })
})

test('tiktokCreators : prêts, refus, erreurs de lecture et lecture en cours', () => {
  const creator = {
    nickname: 'a', username: 'a', avatar_url: null, privacy_level_options: ['SELF_ONLY'], comment_disabled: false, duet_disabled: false,
    stitch_disabled: false, max_video_post_duration_sec: 600,
  }
  const accs = [
    { platform: 'tiktok', id: 1 }, { platform: 'tiktok', id: 2 }, { platform: 'tiktok', id: 3 }, { platform: 'tiktok', id: 4 },
    { platform: 'tiktok', id: 5 }, { platform: 'youtube', id: 6 },
  ]
  const r = tiktokCreators(accs, {
    1: { can_post: true, creator }, 2: { can_post: false, message: 'Trop de publications', creator: null },
    3: { error: 'Réseau injoignable' }, 4: { can_post: true, creator: null },
  })
  assert.equal(r.accounts.length, 5)
  assert.deepEqual(r.ready, [creator])
  assert.deepEqual(r.issues.map(i => [i.account.id, i.message]), [[2, 'Trop de publications'], [3, 'Réseau injoignable'], [4, null]])
  assert.equal(r.loading, true)
  assert.equal(tiktokCreators(accs.slice(0, 1), { 1: { can_post: true, creator } }).loading, false)
  assert.deepEqual(tiktokCreators([{ platform: 'youtube', id: 6 }], {}), { accounts: [], ready: [], issues: [], loading: false })
})

test('autoProblemsAt : chaque problème sous son contrôle, le reste en bas', () => {
  const r = autoProblemsAt([SERIES_PROBLEM.noAccount, SERIES_PROBLEM.range, SERIES_PROBLEM.spaces, AUTO_PROBLEM.privacy, 'autre'])
  assert.deepEqual(r, {
    accounts: [SERIES_PROBLEM.noAccount, SERIES_PROBLEM.spaces], range: [SERIES_PROBLEM.range], tiktok: [AUTO_PROBLEM.privacy], other: ['autre'],
  })
  assert.deepEqual(autoProblemsAt([]), { accounts: [], range: [], tiktok: [], other: [] })
})
