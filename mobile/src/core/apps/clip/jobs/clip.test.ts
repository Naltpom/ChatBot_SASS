// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CLIP_BASE, IMPORT_MAX_FAILS, LAUNCH_LAYOUTS, LAYOUT_LABEL, THEMES, ago, clipFilePath, importRetryDelay, proxyPath, thumbPath, captionAt, captionHits, cropFrac, snapTime, costUsd, fmtUsd, modelOption, themeQuery, autoClips, durationIndex, fmtCount, fmtTime, heatmapPath, isFreeLicense, licenseLabel, looksLikeUrl, originLabel, postText, scoreTone } from './clip.ts'

test('fmtTime', () => {
  assert.equal(fmtTime(75), '1:15')
  assert.equal(fmtTime(3725), '1:02:05')
  assert.equal(fmtTime(12.34, true), '0:12.3')
  assert.equal(fmtTime(null), '–')
})

test('fmtCount', () => {
  assert.equal(fmtCount(1234567), '1,2 M')
  assert.equal(fmtCount(2000000), '2 M')
  assert.equal(fmtCount(15300), '15 k')
  assert.equal(fmtCount(1500), '1,5 k')
  assert.equal(fmtCount(999), '999')
})

test('licence', () => {
  assert.equal(licenseLabel('http://creativecommons.org/licenses/by-nc-nd/3.0/'), 'Creative Commons BY-NC-ND')
  assert.equal(licenseLabel('Creative Commons Attribution license (reuse allowed)'), 'Creative Commons')
  assert.ok(isFreeLicense('Creative Commons'))
  assert.ok(!isFreeLicense('Fichier importé'))
})

test('heatmapPath : aire fermée dans la boîte', () => {
  const d = heatmapPath([[0, 10, 0.5], [10, 20, 1]], 20, 100, 40)
  assert.ok(d.startsWith('M0,40 L0,21'))
  assert.ok(d.includes('L75,2'))
  assert.ok(d.endsWith('L100,40 Z'))
  assert.equal(heatmapPath([], 10, 100, 40), '')
})

test('divers', () => {
  assert.equal(scoreTone(80), 'ok')
  assert.equal(scoreTone(55), 'warn')
  assert.equal(scoreTone(null), 'muted')
  assert.equal(durationIndex(20, 60), 1)
  assert.equal(durationIndex(20, 61), -1)
  assert.ok(looksLikeUrl('https://www.youtube.com/watch?v=abc'))
  assert.ok(!looksLikeUrl('podcast entrepreneur'))
  assert.equal(postText(' Une légende ', ['#a', '#b']), 'Une légende\n\n#a #b')
})

test('autoClips suit la durée', () => {
  assert.deepEqual([120, 600, 1800, 9000].map(d => autoClips(d, 20)), [3, 6, 11, 15])
  assert.equal(autoClips(40, 20), 1)
})

test('thèmes et ancienneté', () => {
  assert.equal(THEMES[0].id, 'trend')
  assert.equal(new Set(THEMES.map(t => t.id)).size, THEMES.length)
  assert.ok(THEMES.slice(1).every(t => t.fr && t.world))
  assert.equal(themeQuery('humour', 'world'), 'stand up comedy')
  assert.equal(themeQuery('trend', 'fr'), null)
  const now = Date.parse('2026-12-02T12:00:00Z')
  assert.equal(ago('2026-12-02T09:00:00Z', now), 'il y a 3 h')
  assert.equal(ago('2026-11-28T12:00:00Z', now), 'il y a 4 j')
  assert.equal(ago(null, now), '')
})

test('costUsd : montant d’un coût, absent pour un invité', () => {
  assert.equal(costUsd({ id: 'c1', usd: 0.24, model: 'claude-haiku-5-5' }), 0.24)
  assert.equal(costUsd({ id: 'c1', usd: 0, model: 'claude-haiku-5-5' }), 0)
  assert.equal(costUsd({ id: 'c1' } as { usd?: number }), null)
  assert.equal(costUsd(null), null)
})

test('fmtUsd et modèles', () => {
  assert.equal(fmtUsd(0.24), '0,24 $')
  assert.equal(fmtUsd(1.5), '1,5 $')
  assert.equal(fmtUsd(0.0035), '0,0035 $')
  assert.equal(fmtUsd(0.0004), '< 0,001 $')
  assert.equal(fmtUsd(0), '0 $')
  assert.equal(modelOption('claude-haiku-5-5'), 'Haiku 5.5 · 0.1 $ / 0.5 $ par M de jetons')
})

test('éditeur : calage, sous-titres, zones, cadre', () => {
  const w: [string, number, number][] = [['Salut', 1, 1.4], ['à', 1.5, 1.6], ['tous', 1.7, 2.1], ['ça', 3, 3.3]]
  assert.equal(snapTime(1.54, w, 'start'), 1.5)
  assert.equal(snapTime(2.3, w, 'end'), 2.1)
  assert.equal(snapTime(10, w, 'start'), 10)
  assert.deepEqual(captionAt(w, 1.55), { text: ['Salut', 'à', 'tous'], active: 1 })
  assert.deepEqual(captionAt(w, 3.1), { text: ['ça'], active: 0 })
  assert.equal(captionAt(w, 2.6), null)
  assert.equal(captionHits(0.71, 0.14, 'tiktok'), false)
  assert.equal(captionHits(0.95, 0.14, 'tiktok'), true)
  assert.equal(captionHits(0.71, 0.065, 'tiktok'), true)
  assert.equal(Math.round(cropFrac(16 / 9) * 1000), 316)
})

test('programmation : créneaux, à la suite, compléter, couverture', async () => {
  const { daySlots, planSeries, coverage, dayKey } = await import('./clip.ts')
  // 5 par jour entre 7 h et 21 h : répartis, jamais à l'heure pile.
  const s = daySlots(420, 1260, 5)
  assert.equal(s.length, 5)
  assert.ok(s.every((m, i) => m >= 420 && m <= 1260 && m % 60 !== 0 && (i === 0 || m > s[i - 1])))
  const d = (day: number, h: number, m = 0) => new Date(2026, 11, day, h, m)
  // 7 clips, 5 par jour, à partir du 10 : 5 le 10, 2 le 11.
  const p = planSeries(7, { start: d(10, 0), from: 420, to: 1260, perDay: 5, mode: 'after', existing: [[]] })
  assert.deepEqual(p.map(dayKey), ['2026-12-10', '2026-12-10', '2026-12-10', '2026-12-10', '2026-12-10', '2026-12-11', '2026-12-11'])
  // À la suite : un compte a déjà des vidéos jusqu'au 12 → la série commence le 13.
  const existing = [[d(10, 9), d(11, 9), d(12, 18)]]
  assert.equal(dayKey(planSeries(1, { start: d(10, 0), from: 420, to: 1260, perDay: 5, mode: 'after', existing })[0]), '2026-12-13')
  // Compléter : 2 déjà prévues le 10 → 3 de plus ce jour-là, pas trop près de celles qui y sont.
  const ex2 = [[d(10, 8, 20), d(10, 14, 0)]]
  const f = planSeries(4, { start: d(10, 0), from: 420, to: 1260, perDay: 5, mode: 'fill', existing: ex2 })
  assert.equal(f.filter(x => dayKey(x) === '2026-12-10').length, 3)
  assert.ok(f.every(x => ex2[0].every(e => Math.abs(e.getTime() - x.getTime()) >= 30 * 60000)))
  // Pas dans le passé.
  const nb = planSeries(2, { start: d(10, 0), from: 420, to: 1260, perDay: 5, mode: 'after', existing: [[]], notBefore: d(10, 15) })
  assert.ok(nb.every(x => x >= d(10, 15)))
  // Couverture : au moins 2 par jour jusqu'au 11, dernière le 12.
  const cov = coverage([[d(10, 9), d(10, 12), d(11, 9), d(11, 12), d(12, 9)]], 2, d(10, 0))
  assert.ok(cov.fullUntil)
  assert.ok(cov.last)
  assert.equal(dayKey(cov.fullUntil), '2026-12-11')
  assert.equal(dayKey(cov.last), '2026-12-12')
  assert.equal(cov.total, 5)
})

test('originLabel', () => {
  assert.equal(originLabel('https://www.youtube.com/watch?v=abc123'), 'Voir sur YouTube')
  assert.equal(originLabel('https://youtu.be/abc123'), 'Voir sur YouTube')
  assert.equal(originLabel('https://m.youtube.com/shorts/abc123'), 'Voir sur YouTube')
  assert.equal(originLabel('https://vimeo.com/123'), "Voir l'originale")
  assert.equal(originLabel(null), "Voir l'originale")
})

test('chemins des fichiers : version du rendu et téléchargement', () => {
  const id = '20261204-141530-a1b2c3'
  assert.equal(CLIP_BASE, '/api/cm/admin/proto-cut')
  assert.equal(proxyPath(id), `${CLIP_BASE}/jobs/${id}/proxy.mp4`)
  assert.equal(thumbPath(id), `${CLIP_BASE}/jobs/${id}/thumb.jpg`)
  assert.equal(clipFilePath(id, 'c1', 'clip.mp4'), `${CLIP_BASE}/jobs/${id}/clips/c1/clip.mp4`)
  assert.equal(clipFilePath(id, 'c1', 'poster.jpg', 1733312345.6), `${CLIP_BASE}/jobs/${id}/clips/c1/poster.jpg?v=1733312346`)
  assert.equal(clipFilePath(id, 'c1', 'clip.mp4', 1733312345, true), `${CLIP_BASE}/jobs/${id}/clips/c1/clip.mp4?v=1733312345&dl=1`)
  assert.equal(clipFilePath(id, 'c1', 'clip.mp4', null, true), `${CLIP_BASE}/jobs/${id}/clips/c1/clip.mp4?dl=1`)
  assert.equal(clipFilePath(id, 'c1', 'hyperframes.zip', 0), `${CLIP_BASE}/jobs/${id}/clips/c1/hyperframes.zip`)
  assert.equal(clipFilePath(id, 'c1', 'clip.mp4', 'abc'), `${CLIP_BASE}/jobs/${id}/clips/c1/clip.mp4?v=abc`)
  assert.equal(clipFilePath(id, 'c1', 'cover.jpg', 1733312345), `${CLIP_BASE}/jobs/${id}/clips/c1/cover.jpg?v=1733312345`)
})

test('programmation automatique : compléter chaque jour avec les seuls clips déjà prévus', async () => {
  const { daySlots, planSeries, dayKey } = await import('./clip.ts')
  const d = (day: number, h: number, m = 0) => new Date(2026, 11, day, h, m)
  const hm = (x: Date) => `${dayKey(x)} ${String(x.getHours()).padStart(2, '0')}:${String(x.getMinutes()).padStart(2, '0')}`
  // 3 par jour de 9 h à 21 h : 11 h 07, 15 h 07, 19 h 07.
  assert.deepEqual(daySlots(540, 1260, 3), [667, 907, 1147])
  // Compte A : un clip demain à 11 h 07 et une vidéo qui n'est pas un clip à 15 h 07 ; compte B : rien.
  const planned = [
    { account: 'A', ref: 'proto-cut/20261210-090000-a1b2c3/c2', at: d(11, 11, 7) },
    { account: 'A', ref: null, at: d(11, 15, 7) },
  ]
  const clipsOf = (acc: string) => planned.filter(p => p.account === acc && p.ref?.startsWith('proto-cut/')).map(p => p.at)
  const now = d(10, 22)
  const base = { start: now, from: 540, to: 1260, perDay: 3, mode: 'fill' as const, notBefore: new Date(now.getTime() + 20 * 60000) }
  const five = planSeries(5, { ...base, existing: [clipsOf('A'), clipsOf('B')] })
  assert.deepEqual(five.map(hm), ['2026-12-11 15:07', '2026-12-11 19:07', '2026-12-12 11:07', '2026-12-12 15:07', '2026-12-12 19:07'])
  // La vidéo de 15 h 07 comptée par erreur aurait pris son créneau.
  const wrong = planSeries(5, { ...base, existing: [planned.map(p => p.at), []] })
  assert.notDeepEqual(wrong.map(hm), five.map(hm))
  // Clips prêts à 14 h 55 : 15 h 07 est à moins de 20 min, premier clip à 19 h 07 le jour même.
  const at1455 = d(11, 14, 55)
  const late = planSeries(1, { ...base, start: at1455, notBefore: new Date(at1455.getTime() + 20 * 60000), existing: [[], []] })
  assert.deepEqual(late.map(hm), ['2026-12-11 19:07'])
})

test('import par morceaux : attente qui grandit jusqu’à 15 s', () => {
  assert.equal(IMPORT_MAX_FAILS, 40)
  assert.equal(importRetryDelay(1), 1000)
  assert.equal(importRetryDelay(15), 15000)
  assert.equal(importRetryDelay(40), 15000)
})

test('cadrages du lancement : Qui parle proposé, chacun avec son libellé', () => {
  assert.deepEqual(LAUNCH_LAYOUTS, ['auto', 'speaker', 'center', 'blur'])
  assert.equal(LAYOUT_LABEL.speaker, 'Qui parle')
  assert.ok(LAUNCH_LAYOUTS.every(l => LAYOUT_LABEL[l]))
})
