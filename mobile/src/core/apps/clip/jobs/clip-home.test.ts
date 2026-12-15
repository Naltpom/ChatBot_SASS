// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-home.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  advancedSummary, agoUnit, autoScheduleSummary, clipSettingsSummary, filterJobs, jobActions, jobDetail, jobFilterCounts, jobFilterOf, jobMatches,
  jobOrigin, jobShowsProgress, modelShort, newSourceView, newSources, parseJobFilter,
} from './clip-home.ts'
import type { JobStatus, JobSummary } from './clip.ts'

const job = (p: Partial<JobSummary> = {}): JobSummary => ({
  id: 'j', created_at: 0, status: 'done', step: 'render', message: null, title: 'Titre', channel: null, duration: 60, thumbnail: null,
  has_thumb: false, clips: 0, done: 0, progress: 1, ...p,
})

test('tuiles de source : YouTube avec la recherche, Twitch configuré, le fichier toujours', () => {
  assert.deepEqual(newSources({ search: true, twitch: true }), ['youtube', 'twitch', 'file'])
  assert.deepEqual(newSources({ search: false, twitch: true }), ['twitch', 'file'])
  assert.deepEqual(newSources({ search: false, twitch: false }), ['file'])
})

test('vue gardée : la tuile mémorisée si elle est encore permise, jamais le fichier', () => {
  const all = newSources({ search: true, twitch: true })
  assert.equal(newSourceView('twitch', all), 'twitch')
  assert.equal(newSourceView(null, all), 'youtube')
  assert.equal(newSourceView('file', all), 'youtube', 'le fichier ouvre le sélecteur sans devenir la vue')
  assert.equal(newSourceView('youtube', newSources({ search: false, twitch: true })), 'twitch', 'recherche retirée : Twitch')
  assert.equal(newSourceView('youtube', ['file']), null)
})

test('origine d’un projet : YouTube, Twitch, fichier, autre lien', () => {
  assert.equal(jobOrigin({ url: 'https://www.youtube.com/watch?v=abc' }), 'youtube')
  assert.equal(jobOrigin({ url: 'https://youtu.be/abc' }), 'youtube')
  assert.equal(jobOrigin({ url: 'https://clips.twitch.tv/Abc' }), 'twitch')
  assert.equal(jobOrigin({ url: 'https://www.twitch.tv/videos/12' }), 'twitch')
  assert.equal(jobOrigin({ url: null }), 'file')
  assert.equal(jobOrigin({}), 'file')
  assert.equal(jobOrigin({ url: 'https://vimeo.com/1' }), 'link')
  assert.equal(jobOrigin({ url: 'https://notyoutube.com.evil/watch' }), 'link')
})

test('filtres de statut : en file et repris comptent en cours', () => {
  const map: [JobStatus, string][] = [['queued', 'running'], ['running', 'running'], ['interrupted', 'running'], ['review', 'review'], ['done', 'done'], ['error', 'error']]
  for (const [s, f] of map) assert.equal(jobFilterOf(s), f)
  assert.equal(parseJobFilter('error'), 'error')
  assert.equal(parseJobFilter('inconnu'), 'all')
  assert.equal(parseJobFilter(null), 'all')
})

test('recherche : titre, chaîne ou lien, sans accents ni majuscules', () => {
  const j = job({ title: 'Débat : l’IA', channel: 'Le Média', url: 'https://youtu.be/xyz' })
  assert.ok(jobMatches(j, 'debat'))
  assert.ok(jobMatches(j, 'MEDIA'))
  assert.ok(jobMatches(j, 'xyz'))
  assert.ok(jobMatches(j, '  '))
  assert.ok(!jobMatches(j, 'cuisine'))
})

test('liste filtrée et compteurs suivent la recherche', () => {
  const jobs = [
    job({ id: 'a', status: 'running', title: 'Podcast business' }), job({ id: 'b', status: 'queued', title: 'Podcast cuisine' }),
    job({ id: 'c', status: 'error', title: 'Débat' }), job({ id: 'd', status: 'done', title: 'Podcast final' }),
  ]
  assert.deepEqual(filterJobs(jobs, 'running', '').map(j => j.id), ['a', 'b'])
  assert.deepEqual(filterJobs(jobs, 'all', 'podcast').map(j => j.id), ['a', 'b', 'd'])
  assert.deepEqual(jobFilterCounts(jobs, ''), { all: 4, running: 2, review: 0, done: 1, error: 1 })
  assert.deepEqual(jobFilterCounts(jobs, 'podcast'), { all: 3, running: 2, review: 0, done: 1, error: 0 })
})

test('gestes directs selon l’état', () => {
  assert.deepEqual(jobActions({ status: 'error' }), ['retry', 'delete'])
  assert.deepEqual(jobActions({ status: 'interrupted' }), ['retry'])
  assert.deepEqual(jobActions({ status: 'review' }), ['review'])
  for (const status of ['queued', 'running', 'done'] as const) assert.deepEqual(jobActions({ status }), [])
  assert.ok(jobShowsProgress({ status: 'running' }))
  assert.ok(!jobShowsProgress({ status: 'queued' }), 'un projet en attente n’affiche pas de barre vide')
})

test('détail : raison de l’erreur reçue, étape, moments à valider, clips', () => {
  assert.deepEqual(jobDetail(job({ status: 'error', message: 'YouTube refuse le serveur.' })), { text: 'YouTube refuse le serveur.', vars: {}, tone: 'danger' })
  assert.equal(jobDetail(job({ status: 'error', message: null }))?.text, 'Arrêté sur une erreur.')
  assert.deepEqual(jobDetail(job({ status: 'running', step: 'transcribe' })),
    { text: 'Étape {n} sur {total} · {step}', vars: { n: 3, total: 5, step: 'Transcription' }, tone: 'muted' })
  assert.equal(jobDetail(job({ status: 'queued' }))?.text, 'En file d’attente')
  assert.deepEqual(jobDetail(job({ status: 'review', clips: 3 }))?.vars, { n: 3 })
  assert.equal(jobDetail(job({ status: 'review', clips: 1 }))?.text, '1 moment proposé')
  assert.equal(jobDetail(job({ status: 'done', clips: 6, done: 4 }))?.text, '{done}/{n} clips')
  assert.equal(jobDetail(job({ status: 'done', clips: 0 })), null)
})

test('date relative : minutes, heures, jours, semaines, mois, années', () => {
  const now = Date.parse('2026-12-07T12:00:00Z')
  const ago = (ms: number) => agoUnit(now - ms, now)
  assert.deepEqual(ago(30e3), { value: 0, unit: 'minute' })
  assert.deepEqual(ago(4 * 60e3), { value: 4, unit: 'minute' })
  assert.deepEqual(ago(2 * 3600e3), { value: 2, unit: 'hour' })
  assert.deepEqual(ago(3 * 864e5), { value: 3, unit: 'day' })
  assert.deepEqual(ago(15 * 864e5), { value: 2, unit: 'week' })
  assert.deepEqual(ago(90 * 864e5), { value: 3, unit: 'month' })
  assert.deepEqual(ago(800 * 864e5), { value: 2, unit: 'year' })
  assert.deepEqual(agoUnit(now + 60e3, now), { value: 0, unit: 'minute' }, 'horloge en avance : jamais négatif')
})

test('résumé des réglages des clips : choix de l’IA ou réglages choisis', () => {
  const o = { clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke' as const, layout: 'auto' as const, derush: 'normal' as const }
  assert.deepEqual(clipSettingsSummary(o, true).map(x => x.text), ['Choisis par l’IA', 'Dérush normal'])
  assert.deepEqual(clipSettingsSummary(o, false).map(x => x.text), ['Nombre auto', '20–60 s', 'Karaoké', 'Suit le visage', 'Dérush normal'])
  const odd = clipSettingsSummary({ ...o, clips: 5, min_sec: 10, max_sec: 25, derush: undefined }, false)
  assert.deepEqual(odd.map(x => [x.text, x.vars]), [['{n} clips', { n: 5 }], ['{min}–{max} s', { min: 10, max: 25 }], ['Karaoké', {}], ['Suit le visage', {}], ['Sans dérush', {}]])
})

test('résumé de la programmation automatique', () => {
  const base = { hasKey: true, on: true, accounts: 2, perDay: 3, from: '09:00', to: '21:00' }
  assert.deepEqual(autoScheduleSummary(base).map(x => x.text), ['{n} comptes', '{n} clips par jour, {from} – {to}'])
  assert.deepEqual(autoScheduleSummary({ ...base, accounts: 1, perDay: 1 }).map(x => x.text), ['1 compte', '1 clip par jour, {from} – {to}'])
  assert.equal(autoScheduleSummary({ ...base, accounts: 0 })[0].text, 'Aucun compte choisi')
  assert.deepEqual(autoScheduleSummary({ ...base, on: false }).map(x => x.text), ['Désactivé : clips à programmer à la main'])
  assert.deepEqual(autoScheduleSummary({ ...base, hasKey: false }).map(x => x.text), ['Clé Anthropic nécessaire'])
})

test('résumé d’« Avancé » : modèle et fichier de la vidéo', () => {
  assert.deepEqual(advancedSummary({ model: 'claude-sonnet-5-5', canFile: true }), [
    { text: 'Modèle {model}', vars: { model: 'Sonnet 5.5' } }, { text: 'Téléchargée par le serveur', vars: {} }])
  assert.deepEqual(advancedSummary({ model: null, file: 'a.mp4', canFile: true }), [{ text: 'Fichier : {name}', vars: { name: 'a.mp4' } }])
  assert.deepEqual(advancedSummary({ canFile: false }), [])
})

test('modèle court : libellé et prix sans la fin qui serait coupée', () => {
  assert.equal(modelShort('claude-opus-5-5'), 'Opus 5.5 · 4 $ / 20 $')
  assert.equal(modelShort('autre'), 'autre')
})
