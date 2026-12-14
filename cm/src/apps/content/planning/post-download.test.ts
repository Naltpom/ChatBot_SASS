import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { DownloadFile } from '../../../core/socle/post-preview.ts'
import { dispositionName, downloadMethod, fallbackFile, runDownloads, savedName, signedLinkOf } from './post-download.ts'

const video: DownloadFile = { what: 'media', name: 'cm-7.mp4', mime: 'video/mp4' }
const thumb: DownloadFile = { what: 'thumbnail', name: 'cm-7-miniature.jpg', mime: null }
const slide = (index: number): DownloadFile => ({ what: 'item', index, name: `cm-7-0${index + 1}.jpg`, mime: 'image/jpeg' })
const preview = { url: '/api/cm/posts/7/preview?v=1', width: 480, height: 854 }
const notFound = Object.assign(new Error('404'), { status: 404 })

test('dispositionName : filename* en UTF-8 d’abord, puis filename entre guillemets ou nu', () => {
  assert.equal(dispositionName('attachment; filename="cm-7.mp4"'), 'cm-7.mp4')
  assert.equal(dispositionName('attachment; filename=cm-7.png'), 'cm-7.png')
  assert.equal(dispositionName('attachment; filename="x.jpg"; filename*=UTF-8\'\'cm-7-%C3%A9.jpg'), 'cm-7-é.jpg')
  assert.equal(dispositionName(null), null)
  assert.equal(dispositionName('inline'), null)
})

test('savedName : la miniature prend l’extension du serveur, les autres fichiers gardent le nom du plan', () => {
  assert.equal(savedName(thumb, 'cm-7-miniature.png'), 'cm-7-miniature.png')
  assert.equal(savedName(thumb, 'cm-7-miniature.jpg'), 'cm-7-miniature.jpg')
  assert.equal(savedName(thumb, null), 'cm-7-miniature.jpg')
  assert.equal(savedName(video, 'cm-7.bin'), 'cm-7.mp4')
})

test('fallbackFile : miniature introuvable → miniature en base (.webp) ; jamais pour la vidéo, une diapo ou une autre erreur', () => {
  assert.deepEqual(fallbackFile(thumb, notFound, preview), { what: 'thumbnail', name: 'cm-7-miniature.webp', mime: 'image/webp', source: 'preview' })
  assert.equal(fallbackFile(thumb, notFound, null), null)
  assert.equal(fallbackFile(thumb, Object.assign(new Error('500'), { status: 500 }), preview), null)
  assert.equal(fallbackFile(video, notFound, preview), null)
  assert.equal(fallbackFile(slide(0), notFound, preview), null)
  assert.equal(fallbackFile({ ...thumb, source: 'preview' }, notFound, preview), null)
})

test('runDownloads : un fichier après l’autre dans l’ordre, retour après chacun, ratés rendus pour « Réessayer »', async () => {
  const files = [slide(0), slide(1), slide(2)]
  const saved: string[] = []
  const progress: [number, number][] = []
  const run = await runDownloads(files, {
    fetch: async f => { if (f.index === 1) throw new Error('réseau'); return f.name },
    save: (_f, data) => { saved.push(data) },
    onProgress: (d, f) => progress.push([d, f]),
  })
  assert.deepEqual(saved, ['cm-7-01.jpg', 'cm-7-03.jpg'])
  assert.deepEqual(progress, [[1, 0], [1, 1], [2, 1]])
  assert.deepEqual(run, { done: 2, failed: [slide(1)] })
  const again = await runDownloads(run.failed, { fetch: async f => f.name, save: (_f, data) => { saved.push(data) }, onProgress: () => {} })
  assert.deepEqual(again, { done: 1, failed: [] })
  assert.deepEqual(saved.at(-1), 'cm-7-02.jpg')
})

test('runDownloads : la miniature introuvable est remplacée par son repli ; repli raté → la miniature reste à relancer', async () => {
  const saved: string[] = []
  const deps = (previewOk: boolean) => ({
    fetch: async (f: DownloadFile) => {
      if (f.what === 'thumbnail' && f.source !== 'preview') throw notFound
      if (f.source === 'preview' && !previewOk) throw new Error('réseau')
      return f.name
    },
    save: (_f: DownloadFile, data: string) => { saved.push(data) },
    onProgress: () => {},
    fallback: (f: DownloadFile, e: unknown) => fallbackFile(f, e, preview),
  })
  assert.deepEqual(await runDownloads([video, thumb], deps(true)), { done: 2, failed: [] })
  assert.deepEqual(saved, ['cm-7.mp4', 'cm-7-miniature.webp'])
  assert.deepEqual(await runDownloads([video, thumb], deps(false)), { done: 1, failed: [thumb] })
})

test('downloadMethod : vidéo et son par lien signé (fichier principal ou diapo), images et miniature par blob', () => {
  assert.equal(downloadMethod(video), 'link')
  assert.equal(downloadMethod({ what: 'media', name: 'cm-7.mp3', mime: 'audio/mpeg' }), 'link')
  assert.equal(downloadMethod({ what: 'media', name: 'cm-7.bin', mime: null }), 'link')
  assert.equal(downloadMethod({ what: 'media', name: 'cm-7.jpg', mime: 'image/jpeg' }), 'blob')
  assert.equal(downloadMethod({ what: 'item', index: 2, name: 'cm-7-03.mp4', mime: 'video/mp4' }), 'link')
  assert.equal(downloadMethod(slide(0)), 'blob')
  assert.equal(downloadMethod({ what: 'item', index: 0, name: 'cm-7-01.jpg', mime: null }), 'blob')
  assert.equal(downloadMethod(thumb), 'blob')
  assert.equal(downloadMethod({ ...thumb, source: 'preview', mime: 'image/webp' }), 'blob')
})

test('signedLinkOf : kind=video pour le fichier principal, kind=item avec son index pour une diapo', () => {
  assert.deepEqual(signedLinkOf(video), { kind: 'video' })
  assert.deepEqual(signedLinkOf({ what: 'item', index: 3, name: 'cm-7-04.mp4', mime: 'video/mp4' }), { kind: 'item', index: 3 })
})

test('runDownloads : vidéo par lien (comptée au lancement) puis miniature par blob ; « Réessayer » ne relance que la ratée', async () => {
  const launched: string[] = []
  const deps = (thumbOk: boolean) => ({
    fetch: async (f: DownloadFile) => {
      if (downloadMethod(f) === 'link') return `lien:${f.name}`
      if (!thumbOk) throw new Error('réseau')
      return `blob:${f.name}`
    },
    save: (_f: DownloadFile, data: string) => { launched.push(data) },
    onProgress: () => {},
  })
  const first = await runDownloads([video, thumb], deps(false))
  assert.deepEqual(first, { done: 1, failed: [thumb] })
  assert.deepEqual(await runDownloads(first.failed, deps(true)), { done: 1, failed: [] })
  assert.deepEqual(launched, ['lien:cm-7.mp4', 'blob:cm-7-miniature.jpg'])
})
