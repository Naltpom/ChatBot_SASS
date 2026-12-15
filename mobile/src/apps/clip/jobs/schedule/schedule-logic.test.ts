import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DEFAULT_SERIES_PREFS, notBefore, type SeriesPrefs } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import type { Opts } from '../../../../lib/platforms'
import {
  accountName, accountsLabel, networkProblems, plannedBy, sendOrCancel, seriesRows, targetsFor, videoAccounts, type SeriesPlan,
} from './schedule-logic.ts'

const LABEL = { tiktok: 'TikTok', youtube: 'YouTube', instagram: 'Instagram', facebook: 'Facebook', threads: 'Threads' }
const acc = (platform: string, id: number, o: Record<string, unknown> = {}) =>
  ({ platform, id, name: null, handle: null, username: undefined, org_id: null, can_publish: true, needs_reconnect: false, ...o }) as never
const clip = (id: string, start: number, score: number | null, status = 'done') => ({ id, start, score, status }) as never as
  { id: string; start: number; score: number | null; status: 'done' }
const prefs = (p: Partial<SeriesPrefs> = {}): SeriesPrefs => ({ ...DEFAULT_SERIES_PREFS, picked: [], ...p })
const plan = (p: Partial<SeriesPlan> = {}): SeriesPlan => ({ start: new Date(2026, 0, 10), existing: [], moved: {}, skipped: new Set(), ...p })
const NOW = new Date(2026, 0, 10, 6, 0)

test('cibles : une par compte, heure ISO, options rendues par toApi sans texte, miniature ni version propres à un clip', () => {
  const tk = acc('tiktok', 1), yt = acc('youtube', 2), ig = acc('instagram', 3), fb = acc('facebook', 4)
  const version = { video: null, cover: null, text: 'essai' }
  const opts: Record<string, Opts> = {
    'tiktok:1': { mode: 'direct', privacy: 'PUBLIC_TO_EVERYONE', text: 'autre', coverMs: 1200 } as unknown as Opts,
    'youtube:2': { title: 'T', description: 'D', privacy: 'public' } as unknown as Opts,
    'instagram:3': { text: 'légende', feed: true, coverMs: 300, trial: 'auto', versions: [version] } as unknown as Opts,
    'facebook:4': { title: 'F', description: 'FD', format: 'auto' } as unknown as Opts,
  }
  const seen: [string, Record<string, unknown>][] = []
  const at = new Date(Date.UTC(2026, 0, 12, 9, 37))
  const out = targetsFor([tk, yt, ig, fb], opts, at, (p, o) => { seen.push([p, o as unknown as Record<string, unknown>]); return { from: p } })
  assert.deepEqual(out.slice(0, 2), [
    { platform: 'tiktok', account_id: 1, scheduled_at: '2026-01-12T09:37:00.000Z', options: { from: 'tiktok' } },
    { platform: 'youtube', account_id: 2, scheduled_at: '2026-01-12T09:37:00.000Z', options: { from: 'youtube' } },
  ])
  assert.deepEqual(seen.map(s => s[0]), ['tiktok', 'youtube', 'instagram', 'facebook'])
  assert.equal(seen[0][1].privacy, 'PUBLIC_TO_EVERYONE')
  assert.equal(seen[1][1].privacy, 'public')
  assert.equal(seen[2][1].trial, 'auto')
  assert.equal(seen[3][1].format, 'auto')
  for (const [, o] of seen) {
    assert.equal(o.text, '')
    assert.equal(o.title, '')
    assert.equal(o.description, '')
    assert.equal(o.coverMs, null)
    assert.deepEqual(o.versions, [])
  }
  assert.equal((opts['tiktok:1'] as unknown as { text: string }).text, 'autre')
  assert.equal((opts['youtube:2'] as unknown as { title: string }).title, 'T')
  assert.deepEqual((opts['instagram:3'] as unknown as { versions: unknown[] }).versions, [version])
})

test('envoi échoué : publication annulée, la référence libérée permet une relance', async () => {
  const active = new Map<string, number>()
  let next = 1, failUpload = true
  const cancelled: number[] = []
  const program = async (ref: string) => {
    if (active.has(ref)) return 'duplicate'
    const id = next++
    active.set(ref, id)
    await sendOrCancel(async () => { if (failUpload) throw new Error('réseau coupé') },
      async () => { cancelled.push(id); active.delete(ref) })
    return 'ok'
  }
  await assert.rejects(program('proto-cut/j/c1'), /réseau coupé/)
  assert.deepEqual(cancelled, [1])
  failUpload = false
  assert.equal(await program('proto-cut/j/c1'), 'ok')
  assert.equal(await program('proto-cut/j/c1'), 'duplicate')
  assert.deepEqual(cancelled, [1])
})

test('envoi échoué, annulation impossible : l’erreur de l’envoi remonte', async () => {
  await assert.rejects(sendOrCancel(async () => { throw new Error('envoi') }, () => { throw new Error('annulation') }), /envoi/)
  await assert.rejects(sendOrCancel(async () => { throw new Error('envoi') }, async () => { throw new Error('annulation') }), /envoi/)
  let cancels = 0
  await sendOrCancel(async () => {}, async () => { cancels++ })
  assert.equal(cancels, 0)
})

test('comptes vidéo : réseaux de vidéo courte, publiables, sans reconnexion', () => {
  const list = [acc('tiktok', 1), acc('threads', 2), acc('youtube', 3, { can_publish: false }), acc('instagram', 4, { needs_reconnect: true }),
    acc('facebook', 5)] as { platform: string; id: number }[]
  assert.deepEqual(videoAccounts(list as never[]).map((a: { id: number }) => a.id), [1, 5])
})

test('libellé des comptes : plateforme puis nom, sinon @pseudo, sinon plateforme et numéro', () => {
  const list = [acc('tiktok', 1, { name: 'Mon compte' }), acc('instagram', 2, { handle: 'clips' }), acc('youtube', 3, { username: 'chaine' }),
    acc('facebook', 4)]
  assert.deepEqual(accountsLabel(list, LABEL), ['TikTok Mon compte', 'Instagram @clips', 'YouTube @chaine', 'Facebook Facebook 4'])
  assert.equal(accountName(acc('tiktok', 9), LABEL), 'TikTok 9')
})

test('heures déjà prévues : rangées par compte choisi, autres comptes ignorés', () => {
  const posts = [
    { targets: [{ platform: 'tiktok', account_id: 1, scheduled_at: '2026-01-11T08:00:00Z' }, { platform: 'youtube', account_id: 9, scheduled_at: '2026-01-11T08:00:00Z' }] },
    { targets: [{ platform: 'tiktok', account_id: 1, scheduled_at: null }, { platform: 'instagram', account_id: 2, scheduled_at: '2026-01-12T10:00:00Z' }] },
  ]
  const by = plannedBy(posts, ['tiktok:1', 'instagram:2', 'facebook:3'])
  assert.deepEqual(Object.keys(by), ['tiktok:1', 'instagram:2', 'facebook:3'])
  assert.deepEqual(by['tiktok:1'].map(d => d.toISOString()), ['2026-01-11T08:00:00.000Z'])
  assert.equal(by['instagram:2'].length, 1)
  assert.equal(by['facebook:3'].length, 0)
})

const CLIPS = [clip('a', 5, 60), clip('b', 10, 90), clip('c', 50, null), clip('d', 0, 99, 'todo')]

test('lignes : meilleures notes d’abord, seulement les clips créés', () => {
  const rows = seriesRows(prefs({ order: 'score' }), CLIPS, plan(), NOW)
  assert.deepEqual(rows.map(r => r.clip.id), ['b', 'a', 'c'])
  assert.ok(rows.every(r => r.at instanceof Date))
  for (let i = 1; i < rows.length; i++) assert.ok(Number(rows[i].at) > Number(rows[i - 1].at))
})

test('lignes : ordre de la vidéo', () => {
  assert.deepEqual(seriesRows(prefs({ order: 'video' }), CLIPS, plan(), NOW).map(r => r.clip.id), ['a', 'b', 'c'])
})

test('lignes : heure choisie à la main gardée, les autres clips gardent leur créneau', () => {
  const base = seriesRows(prefs(), CLIPS, plan(), NOW)
  const moved = new Date(2026, 1, 3, 18, 45)
  const rows = seriesRows(prefs(), CLIPS, plan({ moved: { a: moved.getTime() } }), NOW)
  assert.equal(rows.find(r => r.clip.id === 'a')?.at?.getTime(), moved.getTime())
  const baseB = base.find(r => r.clip.id === 'b')?.at
  assert.ok(baseB)
  assert.equal(rows.find(r => r.clip.id === 'b')?.at?.getTime(), baseB.getTime())
})

test('lignes : clip retiré absent, remis quand il n’est plus retiré', () => {
  const rows = seriesRows(prefs(), CLIPS, plan({ skipped: new Set(['a']) }), NOW)
  assert.deepEqual(rows.map(r => r.clip.id), ['b', 'c'])
  assert.deepEqual(seriesRows(prefs(), CLIPS, plan({ skipped: new Set() }), NOW).map(r => r.clip.id), ['b', 'a', 'c'])
})

test('lignes : aucun créneau avant maintenant + 20 min', () => {
  const now = new Date(2026, 0, 10, 12, 0)
  const rows = seriesRows(prefs({ from: '07:00', to: '21:00', perDay: 5 }), CLIPS, plan({ start: new Date(2026, 0, 10) }), now)
  assert.equal(rows.length, 3)
  for (const r of rows) assert.ok(Number(r.at) >= Number(notBefore(now)), String(r.at))
})

test('lignes : plage horaire de moins de 30 min, aucun créneau', () => {
  const rows = seriesRows(prefs({ from: '10:00', to: '10:20' }), CLIPS, plan(), NOW)
  assert.equal(rows.length, 3)
  assert.ok(rows.every(r => r.at === null))
})

test('lignes : à la suite de ce qui est déjà prévu', () => {
  const existing = [[new Date(2026, 0, 14, 9, 0)]]
  const rows = seriesRows(prefs({ mode: 'after' }), CLIPS, plan({ existing }), NOW)
  assert.ok(rows.every(r => Number(r.at) >= Number(new Date(2026, 0, 15))))
})

test('problèmes des réseaux : un par compte et par problème, avec les clips concernés', () => {
  const tk = acc('tiktok', 1), yt = acc('youtube', 2)
  const clips = [{ id: 'a', d: 200 }, { id: 'b', d: 30 }, { id: 'c', d: 190 }]
  const out = networkProblems([tk, yt], clips, (a: { platform: string }, c) =>
    a.platform === 'youtube' && c.d > 180 ? ['vidéo trop longue pour un Short (3 min au plus).'] : a.platform === 'tiktok' ? ['choisissez qui peut voir la vidéo.'] : [])
  assert.equal(out.length, 2)
  assert.deepEqual(out[0].clips, ['a', 'b', 'c'])
  assert.equal(out[0].problem, 'choisissez qui peut voir la vidéo.')
  assert.deepEqual(out[1].clips, ['a', 'c'])
  assert.equal((out[1].account as { platform: string }).platform, 'youtube')
})
