// FICHIER COPIÉ depuis shared/cm-core/socle/post-preview.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  MEDIA_REMOVED_TEXTS, POST_PREVIEW_TEXTS, downloadLabel, downloadPlan, downloadStatus, isDraftPost, isMediaRemoved, isReuploadable, mediaAvailable, mediaBlocked,
  mediaRemovedBlocked, mediaRemovedState, previewLayout, previewRatio, previewTexts,
  type PostMediaItem, type PreviewPost,
} from './post-preview.ts'

const post = (extra: Partial<PreviewPost> = {}): PreviewPost =>
  ({ id: 42, kind: 'video', status: 'READY', caption: null, has_media: true, targets: [], ...extra })
const item = (index: number, available = true, mime = 'image/jpeg'): PostMediaItem => ({ index, mime, duration_sec: null, available })
const names = (p: PreviewPost, x?: { thumbnail?: boolean }) => downloadPlan(p, x).files.map(f => f.name)

test('mise en page : une nature par cas', () => {
  const file = { hasMedia: true }
  assert.equal(previewLayout('video', file), 'video')
  assert.equal(previewLayout(null, file), 'video')
  assert.equal(previewLayout('image', file), 'image')
  assert.equal(previewLayout('carousel', { hasMedia: false, itemCount: 3 }), 'carousel')
  assert.equal(previewLayout('story', { hasMedia: true, mime: 'image/png' }), 'image')
  assert.equal(previewLayout('story', { hasMedia: true, mime: 'video/mp4' }), 'video')
  assert.equal(previewLayout('audio', file), 'audio')
  assert.equal(previewLayout('text', { hasMedia: false }), 'text')
  assert.equal(previewLayout('poll', { hasMedia: false }), 'poll')
  assert.equal(previewLayout('long_text', { hasMedia: false }), 'long_text')
  assert.equal(previewLayout('thread', { hasMedia: false }), 'thread')
  // Fichier principal absent : la mise en page reste celle de la nature (miniature en base et mention).
  assert.equal(previewLayout('image', { hasMedia: false }), 'image')
})

test('nature inconnue : générique avec fichier, texte sans', () => {
  assert.equal(previewLayout('quiz', { hasMedia: true, mime: 'image/png' }), 'generic')
  assert.equal(previewLayout('quiz', { hasMedia: false, itemCount: 2 }), 'generic')
  assert.equal(previewLayout('quiz', { hasMedia: false }), 'text')
  const withFile = downloadPlan(post({ kind: 'quiz', mime_type: 'image/png' }))
  assert.deepEqual(withFile.files, [{ what: 'media', name: 'cm-42.png', mime: 'image/png' }])
  assert.deepEqual(downloadPlan(post({ kind: 'quiz', has_media: false })), { files: [], reason: null, notice: null })
})

test('ratio : borné, miniature en base d\'abord, mesure ensuite, défaut de la nature', () => {
  assert.equal(previewRatio('image', { measured: { width: 1080, height: 1350 } }), 0.8)
  assert.equal(previewRatio('image', { measured: { width: 3000, height: 1000 } }), 1.91)
  assert.equal(previewRatio('video', { measured: { width: 1080, height: 1920 } }), 9 / 16)
  assert.equal(previewRatio('image', { measured: { width: 100, height: 400 } }), 9 / 16)
  assert.equal(previewRatio('image', { preview: { width: 480, height: 480 }, measured: { width: 1080, height: 1350 } }), 1)
  assert.equal(previewRatio('image', { preview: { width: 0, height: 0 }, measured: { width: 1080, height: 1350 } }), 0.8)
  assert.equal(previewRatio('video'), 9 / 16)
  assert.equal(previewRatio('carousel'), 1)
  assert.equal(previewRatio('poll'), null)
  assert.equal(previewRatio('text', { measured: { width: 1, height: 1 } }), null)
})

test('vidéo : le fichier et sa miniature', () => {
  assert.deepEqual(downloadPlan(post({ mime_type: 'video/quicktime' })).files, [
    { what: 'media', name: 'cm-42.mov', mime: 'video/quicktime' }, { what: 'thumbnail', name: 'cm-42-miniature.jpg', mime: null }])
  assert.deepEqual(names(post()), ['cm-42.mp4', 'cm-42-miniature.jpg'])
  // La couverture envoyée suffit, même si le chargement de la miniature a échoué.
  assert.deepEqual(names(post({ has_cover: true }), { thumbnail: false }), ['cm-42.mp4', 'cm-42-miniature.jpg'])
  assert.equal(downloadLabel(downloadPlan(post())).key, 'Télécharger la vidéo et sa miniature')
})

test('vidéo sans miniature : celle en base la remplace, sinon vidéo seule et dit', () => {
  const preview = { url: '/api/cm/posts/42/preview', width: 270, height: 480 }
  const plan = downloadPlan(post({ preview }), { thumbnail: false })
  assert.deepEqual(plan.files.at(-1), { what: 'thumbnail', name: 'cm-42-miniature.webp', mime: 'image/webp', source: 'preview' })
  const alone = downloadPlan(post(), { thumbnail: false })
  assert.deepEqual(alone.files.map(f => f.what), ['media'])
  assert.equal(alone.notice, 'Vidéo seule : pas de miniature')
  assert.equal(downloadLabel(alone).key, 'Télécharger la vidéo')
})

test('fichier principal absent : plan vide avec sa raison, jamais remplacé par la miniature en base', () => {
  const preview = { url: '/p', width: 270, height: 480 }
  const gone = downloadPlan(post({ has_media: false, preview }))
  assert.deepEqual(gone, { files: [], reason: 'Fichier original indisponible', notice: null })
  assert.equal(downloadLabel(gone).key, 'Télécharger')
  assert.equal(downloadPlan(post({ kind: 'image', media_available: false, has_media: true })).reason, 'Fichier original indisponible')
  assert.equal(downloadPlan(post({ status: 'RECEIVING' })).reason, 'Fichier en cours d’envoi')
})

test('fichier principal lisible : serveur, bibliothèque, archive, ou annoncé par l\'API', () => {
  assert.equal(mediaAvailable({ has_media: false, asset_id: 3 }), true)
  assert.equal(mediaAvailable({ has_media: false, archive: { video_id: 'x' } }), true)
  assert.equal(mediaAvailable({ has_media: false, archive: { video_id: null } }), false)
  assert.equal(mediaAvailable({ has_media: false, media_available: true }), true)
  assert.equal(mediaAvailable({ status: 'CANCELLED', has_media: true }), false)
})

test('image, story, son : le fichier seul, avec sa vraie extension', () => {
  assert.deepEqual(names(post({ kind: 'image', mime_type: 'image/png' })), ['cm-42.png'])
  assert.deepEqual(names(post({ kind: 'image' })), ['cm-42.jpg'])
  assert.deepEqual(names(post({ kind: 'story', mime_type: 'video/mp4' })), ['cm-42.mp4'])
  assert.deepEqual(names(post({ kind: 'story', mime_type: 'image/webp' })), ['cm-42.webp'])
  assert.deepEqual(names(post({ kind: 'audio', mime_type: 'audio/x-m4a' })), ['cm-42.m4a'])
  assert.deepEqual(names(post({ kind: 'audio' })), ['cm-42.mp3'])
  assert.equal(downloadLabel(downloadPlan(post({ kind: 'image' }))).key, 'Télécharger l’image')
  assert.equal(downloadLabel(downloadPlan(post({ kind: 'audio' }))).key, 'Télécharger le son')
  assert.equal(downloadLabel(downloadPlan(post({ kind: 'quiz', mime_type: 'application/pdf' }))).key, 'Télécharger le fichier')
})

test('carrousel : diapos disponibles dans l\'ordre, numérotées à leur place', () => {
  const items = [item(3, true, 'video/mp4'), item(0), item(1, false), item(2, false)]
  const plan = downloadPlan(post({ kind: 'carousel', has_media: false, items, item_count: 4 }))
  assert.deepEqual(plan.files, [
    { what: 'item', index: 0, name: 'cm-42-01.jpg', mime: 'image/jpeg' },
    { what: 'item', index: 3, name: 'cm-42-04.mp4', mime: 'video/mp4' }])
  assert.deepEqual(downloadLabel(plan), { key: 'Télécharger les {n} éléments du carrousel', params: { n: 2 } })
  assert.equal(downloadPlan(post({ kind: 'carousel', items: [item(0, false)] })).reason, 'Fichier original indisponible')
  assert.equal(downloadPlan(post({ kind: 'carousel', item_count: 3 })).reason, 'Fichier original indisponible')
})

test('texte, sondage, texte long, fil : rien à télécharger, pas de bouton', () => {
  for (const kind of ['text', 'poll', 'long_text', 'thread']) {
    assert.deepEqual(downloadPlan(post({ kind, has_media: false })), { files: [], reason: null, notice: null }, kind)
  }
})

test('textes : choix du sondage lus dans la cible Threads, question = son texte', () => {
  const targets = [
    { status: 'SCHEDULED', options: { text: 'Pour Facebook' } },
    { status: 'SCHEDULED', options: { text: 'Quel morceau demain ?', poll_choices: ['Chopin', 'Satie', ' '] } }]
  assert.deepEqual(previewTexts({ caption: 'Légende', targets }), { text: 'Quel morceau demain ?', choices: ['Chopin', 'Satie'], longText: null, thread: [] })
  const thread = previewTexts({ caption: 'Premier post', targets: [{ status: 'DRAFT', options: { thread: ['Suite 1', 'Suite 2'] } }] })
  assert.deepEqual(thread, { text: 'Premier post', choices: [], longText: null, thread: ['Suite 1', 'Suite 2'] })
  const long = previewTexts({ caption: null, targets: [{ status: 'SCHEDULED', options: { text: 'Au-dessus', long_text: 'Tout le texte' } }] })
  assert.equal(long.text, 'Au-dessus')
  assert.equal(long.longText, 'Tout le texte')
  // Texte sans légende commune : celui de la première cible vivante.
  assert.equal(previewTexts({ caption: '', targets: [{ status: 'CANCELLED', options: { text: 'Annulé' } }, { status: 'SCHEDULED', options: { description: 'Facebook' } }] }).text, 'Facebook')
  assert.equal(previewTexts({ caption: null, targets: [] }).text, null)
})

test('brouillon : mis de côté et fichier reçu, comme le serveur', () => {
  assert.equal(isDraftPost({ draft_at: '2026-12-01T10:00:00Z', status: 'READY' }), true)
  assert.equal(isDraftPost({ draft_at: null, status: 'READY' }), false)
  assert.equal(isDraftPost({ status: 'READY' }), false)
  assert.equal(isDraftPost({ draft_at: '2026-12-01T10:00:00Z', status: 'RECEIVING' }), false)
})

test('brouillon : publication en réception aux cibles DRAFT, pas de Programmer', () => {
  const receiving = { draft_at: null, status: 'RECEIVING', targets: [{ status: 'DRAFT' }, { status: 'DRAFT' }] }
  assert.equal(isDraftPost(receiving), false)
})

test('brouillon partiel : mis de côté avec une cible déjà publiée', () => {
  const partial = { draft_at: '2026-12-01T10:00:00Z', status: 'READY', targets: [{ status: 'DRAFT' }, { status: 'PUBLISHED' }] }
  assert.equal(isDraftPost(partial), true)
})

test('retour du téléchargement', () => {
  assert.deepEqual(downloadStatus(1, 8, 0), { state: 'progress', key: 'Téléchargement {current}/{total}', params: { current: 2, total: 8 } })
  assert.deepEqual(downloadStatus(8, 8, 0), { state: 'done', key: '{n} fichiers enregistrés', params: { n: 8 } })
  assert.deepEqual(downloadStatus(1, 1, 0), { state: 'done', key: '1 fichier enregistré' })
  assert.deepEqual(downloadStatus(6, 8, 2), { state: 'failed', key: '{n} fichiers non enregistrés', params: { n: 2 } })
  assert.deepEqual(downloadStatus(1, 2, 1), { state: 'failed', key: '1 fichier non enregistré' })
})

test('textes du module : uniques, sans gabarit JavaScript, tous rendus', () => {
  assert.equal(new Set(POST_PREVIEW_TEXTS).size, POST_PREVIEW_TEXTS.length)
  for (const k of POST_PREVIEW_TEXTS) assert.ok(!k.includes('${'), k)
  for (const k of ['Fichier original indisponible', 'Vidéo seule : pas de miniature', 'Réessayer', 'Télécharger la vidéo et sa miniature']) {
    assert.ok(POST_PREVIEW_TEXTS.includes(k), k)
  }
})

test('média supprimé : mention, couverture et légende gardées, actions qui relisent le média grisées', () => {
  const removed = post({ caption: 'Récap', has_cover: true, media_available: false, media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } })
  const st = mediaRemovedState(removed)
  assert.ok(st)
  assert.equal(st.label, 'Média supprimé')
  assert.equal(st.at, '2026-11-30T10:00:00Z')
  assert.match(st.detail, /pour faire de la place/)
  assert.equal(st.reupload, 'Redéposer le fichier')
  for (const a of ['retry', 'addTargets', 'download', 'publishNow'] as const) assert.equal(mediaBlocked(removed, a), 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  assert.equal(previewTexts(removed).text, 'Récap')
  assert.equal(mediaAvailable(removed), false)
  // Télécharger grisé avec la raison, même si le serveur dit encore le fichier lisible.
  assert.deepEqual(downloadPlan(post({ media_available: true, media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } })),
    { files: [], reason: 'Média supprimé : redéposez la vidéo pour la réutiliser.', notice: null })
  assert.deepEqual(downloadPlan(post({ kind: 'carousel', items: [item(0)], blocked_reason: 'media_removed' })).files, [])
  // Autre motif du serveur : mention générique ; refus sans date : date inconnue.
  assert.match(mediaRemovedState(post({ media_removed: { at: '2026-11-30T10:00:00Z', reason: 'admin' } }))?.detail ?? '', /plus disponible/)
  // Durée de conservation choisie par la personne : mention propre.
  assert.match(mediaRemovedState(post({ media_removed: { at: '2026-11-30T10:00:00Z', reason: 'retention' } }))?.detail ?? '', /durée de conservation/)
  assert.equal(mediaRemovedState(post({ blocked_reason: 'media_removed' }))?.at, null)
  // Fichier présent : rien de grisé par le média.
  assert.equal(isMediaRemoved(post()), false)
  assert.equal(mediaRemovedState(post()), null)
  assert.equal(mediaBlocked(post({ blocked_reason: 'other' }), 'retry'), null)
  assert.deepEqual(names(post()), ['cm-42.mp4', 'cm-42-miniature.jpg'])
  // Une publication texte n'a pas de fichier : pas de bouton, même tournée.
  assert.deepEqual(downloadPlan(post({ kind: 'text', media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } })), { files: [], reason: null, notice: null })
  assert.equal(new Set(MEDIA_REMOVED_TEXTS).size, MEDIA_REMOVED_TEXTS.length)
})

test('média supprimé : redépôt pour une vidéo, nouvelle publication pour les autres natures', () => {
  const at = { at: '2026-11-30T10:00:00Z', reason: 'rotation' }
  assert.equal(mediaRemovedState(post({ kind: 'video', media_removed: at }))?.blocked.retry, 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  assert.equal(mediaBlocked(post({ kind: null, media_removed: at }), 'publishNow'), 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  for (const kind of ['image', 'story', 'carousel', 'audio']) {
    assert.equal(mediaBlocked(post({ kind, media_removed: at }), 'retry'), 'Média supprimé : recréez la publication pour la réutiliser.', kind)
    assert.equal(isReuploadable(kind), false, kind)
  }
  assert.equal(downloadPlan(post({ kind: 'image', media_removed: at })).reason, 'Média supprimé : recréez la publication pour la réutiliser.')
  assert.equal(mediaRemovedBlocked(undefined), 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  assert.equal(isReuploadable('video'), true)
  assert.ok(MEDIA_REMOVED_TEXTS.includes('Média supprimé : redéposez la vidéo pour la réutiliser.') && MEDIA_REMOVED_TEXTS.includes('Média supprimé : recréez la publication pour la réutiliser.'))
  assert.deepEqual(MEDIA_REMOVED_TEXTS.filter(k => POST_PREVIEW_TEXTS.includes(k)), [])
})
