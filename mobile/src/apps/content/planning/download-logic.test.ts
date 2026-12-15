// Fiche d'une publication : cadre de l'aperçu et file du bouton Télécharger (essais, reprise, rangement, bandeau).
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { downloadPlan, type PreviewPost } from '../../../core/socle/post-preview.ts'
import {
  afterFailure, bannerOf, fileStep, frameLayout, frameSize, isRunning, leftovers, linkRequest, MAX_ATTEMPTS, mimeOf, needsClamp,
  needsGallery, newJob, nextPending, retryDelay, retryMissing, saveTarget, savedName, withFile,
} from './download-logic.ts'

const post = (extra: Partial<PreviewPost> = {}): PreviewPost =>
  ({ id: 7, status: 'READY', has_media: true, targets: [{ status: 'SCHEDULED' }], ...extra })

test('cadre : pleine largeur au ratio, plafonné à 60 % de la hauteur de l’écran', () => {
  assert.deepEqual(frameSize(1, 360, 800), { width: 360, height: 360 })
  assert.deepEqual(frameSize(9 / 16, 360, 800), { width: 360, height: 480 })
  assert.deepEqual(frameSize(1.91, 360, 800), { width: 360, height: 188 })
})

test('cadre d’une nature inconnue : celui de son fichier, carrousel s’il a des éléments', () => {
  assert.equal(frameLayout('generic', 'video/mp4', 0), 'video')
  assert.equal(frameLayout('generic', 'image/png', 0), 'image')
  assert.equal(frameLayout('generic', 'audio/mpeg', 0), 'audio')
  assert.equal(frameLayout('generic', 'application/pdf', 0), 'generic')
  assert.equal(frameLayout('generic', null, 3), 'carousel')
  assert.equal(frameLayout('image', 'video/mp4', 0), 'image')
})

test('texte replié au-delà de 12 lignes ou d’un long paragraphe', () => {
  assert.equal(needsClamp('court'), false)
  assert.equal(needsClamp(Array.from({ length: 13 }, (_, i) => `l${i}`).join('\n')), true)
  assert.equal(needsClamp('x'.repeat(481)), true)
})

test('vidéo : la vidéo puis sa miniature, liens signés vidéo et miniature, nom du serveur pour la miniature', () => {
  const job = newJob({ id: 7, title: 'T' }, downloadPlan(post({ has_cover: true })))
  assert.deepEqual(job.files.map(f => [f.what, f.state, f.attempts]), [['media', 'pending', 0], ['thumbnail', 'pending', 0]])
  assert.deepEqual(linkRequest(job.files[0]), { kind: 'video' })
  assert.deepEqual(linkRequest(job.files[1]), { kind: 'thumbnail' })
  assert.equal(savedName(job.files[0]), 'cm-7.mp4')
  assert.equal(savedName(job.files[1]), null)
})

test('miniature en base : lue avec la session (pas de lien signé), nom en .webp', () => {
  const plan = downloadPlan(post({ preview: { url: '/api/cm/posts/7/preview?v=1', width: 9, height: 16 } }), { thumbnail: false })
  const job = newJob({ id: 7, preview: { url: '/api/cm/posts/7/preview?v=1' } }, plan)
  assert.equal(job.previewUrl, '/api/cm/posts/7/preview?v=1')
  assert.equal(linkRequest(job.files[1]), null)
  assert.equal(savedName(job.files[1]), 'cm-7-miniature.webp')
})

test('carrousel : une diapo par lien signé, index dans la demande', () => {
  const plan = downloadPlan(post({ kind: 'carousel', items: [
    { index: 0, mime: 'image/jpeg', duration_sec: null, available: true },
    { index: 1, mime: 'video/mp4', duration_sec: 4, available: true },
  ] }))
  const job = newJob({ id: 7 }, plan)
  assert.deepEqual(job.files.map(linkRequest), [{ kind: 'item', index: 0 }, { kind: 'item', index: 1 }])
  assert.deepEqual(job.files.map(savedName), ['cm-7-01.jpg', 'cm-7-02.mp4'])
})

test('échec au premier plan : essais bornés, puis « non enregistré »', () => {
  let f = { attempts: 0 }
  const states: string[] = []
  for (let i = 0; i < MAX_ATTEMPTS; i++) { const r = afterFailure(f, true); states.push(r.state); f = r }
  assert.deepEqual(states, ['pending', 'pending', 'failed'])
  assert.equal(retryDelay(1), 2000)
  assert.equal(retryDelay(2), 5000)
  assert.equal(retryDelay(9), 5000)
})

test('échec pendant que l’app est quittée : l’essai ne compte pas, le fichier reprend au retour', () => {
  assert.deepEqual(afterFailure({ attempts: 1 }, false), { state: 'pending', attempts: 1 })
})

test('Réessayer : seulement les fichiers non enregistrés, essais remis à zéro', () => {
  let job = newJob({ id: 7 }, downloadPlan(post({ has_cover: true })))
  job = withFile(withFile(job, 0, { state: 'done' }), 1, { state: 'failed', attempts: MAX_ATTEMPTS })
  assert.equal(isRunning(job), false)
  const again = retryMissing(job)
  assert.deepEqual(again.files.map(f => [f.state, f.attempts]), [['done', 0], ['pending', 0]])
  assert.equal(nextPending(again), 1)
  assert.equal(isRunning(again), true)
})

test('rangement raté : la copie du cache sert au nouvel essai, sans nouveau téléchargement', () => {
  const uri = 'file:///cache/telechargements/cm-7.mp4'
  const there = (u: string) => u === uri
  let job = newJob({ id: 7 }, downloadPlan(post({ has_cover: true })))
  assert.equal(job.files[0].local, null)
  assert.equal(fileStep(job.files[0], there), 'fetch')
  job = withFile(job, 0, { local: uri })
  job = withFile(job, 0, afterFailure(job.files[0], true))
  assert.equal(job.files[0].local, uri)
  assert.equal(fileStep(job.files[0], there), 'store')
  job = withFile(job, 0, { state: 'failed', attempts: MAX_ATTEMPTS })
  const again = retryMissing(job)
  assert.equal(fileStep(again.files[0], there), 'store')
  assert.deepEqual(leftovers(again), [uri])
})

test('copie du cache effacée par le système : le fichier est retéléchargé', () => {
  const job = withFile(newJob({ id: 7 }, downloadPlan(post())), 0, { local: 'file:///cache/telechargements/cm-7.mp4' })
  assert.equal(fileStep(job.files[0], () => false), 'fetch')
})

test('fichier rangé : plus de copie à effacer', () => {
  let job = newJob({ id: 7 }, downloadPlan(post({ has_cover: true })))
  job = withFile(job, 0, { state: 'done', local: null })
  job = withFile(job, 1, { local: 'file:///cache/telechargements/miniature.jpg' })
  assert.deepEqual(leftovers(job), ['file:///cache/telechargements/miniature.jpg'])
  assert.deepEqual(leftovers(null), [])
})

test('rangement : son sur iPhone par la feuille de partage, le reste dans la Galerie', () => {
  assert.equal(saveTarget('audio/mpeg', 'ios'), 'share')
  assert.equal(saveTarget('audio/mpeg', 'android'), 'gallery')
  assert.equal(saveTarget('video/mp4', 'ios'), 'gallery')
  assert.equal(mimeOf({ mime: null, name: 'cm-7-miniature.jpg' }), 'image/jpeg')
  assert.equal(mimeOf({ mime: null, name: 'fichier' }), null)
  assert.equal(needsGallery([{ mime: 'audio/mpeg', name: 'cm-7.mp3' }], 'ios'), false)
  assert.equal(needsGallery([{ mime: 'audio/mpeg', name: 'cm-7.mp3' }], 'android'), true)
})

test('bandeau : avancement, enregistré, échec avec Réessayer, accès refusé avec les réglages, mention sans miniature', () => {
  let job = newJob({ id: 7 }, downloadPlan(post({ has_cover: true })))
  assert.deepEqual(bannerOf(job).text, { key: 'Téléchargement {current}/{total}', params: { current: 1, total: 2 } })
  job = withFile(job, 0, { state: 'done' })
  assert.deepEqual(bannerOf(job).text, { key: 'Téléchargement {current}/{total}', params: { current: 2, total: 2 } })
  const done = bannerOf(withFile(job, 1, { state: 'done' }))
  assert.equal(done.state, 'done')
  assert.deepEqual(done.text, { key: '{n} fichiers enregistrés', params: { n: 2 } })
  const failed = bannerOf(withFile(job, 1, { state: 'failed' }))
  assert.equal(failed.state, 'failed')
  assert.equal(failed.retry, true)
  const denied = bannerOf({ ...job, denied: true })
  assert.equal(denied.state, 'denied')
  assert.equal(denied.settings, true)
  assert.equal(isRunning({ ...job, denied: true }), false)
  const alone = newJob({ id: 7 }, downloadPlan(post(), { thumbnail: false }))
  assert.deepEqual(bannerOf(alone).notice, { key: 'Vidéo seule : pas de miniature' })
})
