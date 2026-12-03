import { test } from 'node:test'
import assert from 'node:assert/strict'
// États, pastilles, filtres, regroupement, titre court, groupe et résumés de période : testés dans le module commun
// (shared/cm-core/planning-calendar.test.ts) ; ici, ce qui reste propre à l'app (semaine, ouverture, textes d'une ligne).
import { dayKey, groupItems, openTarget, postIdOf, rowNote, rowSide, shiftKey, startOfWeek, weekKeys, weekRange } from './calendar.ts'
import { diffsOf, editableText, initialOpen, postItems, postWindow, splitCommon, tiktokLinkOk, linkOk, manualTexts, postReferences } from './sheet.ts'
// Nouvelle publication (problèmes, corps envoyé, créneaux, récapitulatif, publications proches) : règles communes avec
// le site, testées dans shared/cm-core/compose-*.test.ts et composer.test.ts ; ici, le nom des vidéos du téléphone.
import { fileNameOf } from './compose.ts'

const target = (o: Record<string, any> = {}): any => ({
  kind: 'target', id: 1, post_id: 10, platform: 'tiktok', account_id: 1, account_name: 'a', scheduled_at: '2026-11-24T18:00:00Z',
  at: '2026-11-24T18:00:00Z', options: {}, status: 'SCHEDULED', external_id: null, url: null, fail_reason: null, error_message: null,
  notice: null, published_at: null, can_edit: true, can_retry: false, title: 'Titre', group: 'p10', ...o,
})
const video = (o: Record<string, any> = {}): any => ({
  kind: 'video', id: 5, platform: 'youtube', account_id: 2, account_name: 'b', external_id: 'x', title: 'Vidéo', url: null,
  thumbnail_url: null, published_at: '2026-11-20T10:00:00Z', at: '2026-11-20T10:00:00Z', duration_sec: 30, views: 1200,
  likes: 3, comments: 1, shares: null, saves: null, via_chapote: false, group: 'tvidéo|2026-11-20', ...o,
})

test('semaine, jours et clés', () => {
  assert.equal(dayKey(startOfWeek(new Date(2026, 10, 26))), '2026-11-23')         // jeudi → lundi
  assert.deepEqual(weekKeys('2026-11-29'), ['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-28', '2026-11-29'])
  assert.equal(shiftKey('2026-11-30', 1), '2026-12-01')
  assert.equal(shiftKey('2026-03-01', -1), '2026-02-28')
  const [s, e] = weekRange('2026-11-25')
  assert.equal(dayKey(s), '2026-11-23'); assert.equal(dayKey(e), '2026-11-30')
})

test('ouverture d’une ligne', () => {
  const [g] = groupItems([target()])
  assert.equal(postIdOf(g), 10)
  assert.deepEqual(openTarget(g), { pathname: '/post/[id]', id: '10' })
  const [v] = groupItems([video()])
  assert.equal(postIdOf(v), null)
  assert.deepEqual(openTarget(v), { pathname: '/video/[id]', id: '5' })
  const [pv] = groupItems([video({ group: 'p42' })])
  assert.deepEqual(openTarget(pv), { pathname: '/post/[id]', id: '42' })
})

test('résumé et note d’une ligne', () => {
  const label = (p: string) => p.toUpperCase()
  const [failed] = groupItems([target({ status: 'FAILED', error_message: 'Jeton expiré' })])
  assert.deepEqual(rowSide(failed), { text: '1 échec', err: true })
  assert.deepEqual(rowNote(failed, label as any), { text: 'TIKTOK : Jeton expiré', tone: 'danger' })
  const [draft] = groupItems([target({ status: 'INBOX' })])
  assert.equal(rowNote(draft, label as any)?.tone, 'warn')
  assert.equal(rowSide(draft).text, 'à publier')
  const [v] = groupItems([video()])
  assert.deepEqual(rowSide(v, n => `${n}`), { text: '', err: false, views: '1200' })
})

test('fiche : légende commune et différences', () => {
  assert.deepEqual(splitCommon('Bonjour #a #b #a'), { body: 'Bonjour', tags: ['#a', '#b'] })
  const yt = target({ platform: 'youtube', options: { title: 'T', tags: ['x', 'y'], privacy_status: 'unlisted', made_for_kids: true, description: 'commun' } })
  assert.deepEqual(diffsOf(yt, 'commun'), [['Titre YouTube', 'T'], ['Mots-clés', 'x, y'], ['Visibilité', 'Non répertoriée · pour enfants']])
  assert.deepEqual(diffsOf(target({ options: { title: 'autre', mode: 'draft' } }), 'commun'), [['Légende', 'autre'], ['Envoi', 'Brouillon dans l’app TikTok']])
  assert.deepEqual(diffsOf(target({ status: 'INBOX', options: { title: 'autre', mode: 'draft' } }), 'commun'), [])
  assert.deepEqual(diffsOf(video(), 'x'), [])
  assert.equal(editableText({ platform: 'tiktok', options: { mode: 'draft' } }), null)
  assert.equal(editableText({ platform: 'youtube', options: {} })?.key, 'title')
  assert.equal(editableText({ platform: 'instagram', options: {} })?.key, 'caption')
  assert.equal(tiktokLinkOk(''), true)
  assert.equal(tiktokLinkOk('https://vm.tiktok.com/abc'), true)
  assert.equal(tiktokLinkOk('https://example.com'), false)
})

test('fiche : éléments du post', () => {
  const post: any = { id: 10, title: 'Titre', targets: [
    { ...target(), kind: undefined, at: undefined },
    { ...target({ id: 2, platform: 'youtube', account_id: 2, status: 'PUBLISHED', published_at: '2026-11-24T18:01:00Z' }) },
    { ...target({ id: 3, platform: 'instagram', account_id: 4, status: 'CANCELLED' }) },
  ] }
  const cal = [target(), video({ group: 'p10', account_id: 2, at: '2026-11-24T18:02:00Z' }), target({ id: 77, group: 'p11' })]
  const items = postItems(post, cal)
  assert.deepEqual(items.map(i => `${i.kind}-${i.id}`), ['target-1', 'video-5'])
  const w = postWindow(post)!
  assert.ok(w[0] < new Date('2026-11-24T18:00:00Z') && w[1] > new Date('2026-11-24T18:01:00Z'))
  assert.equal(initialOpen([target({ status: 'FAILED', id: 4 }), video()]), 'target-4')
  assert.equal(initialOpen([video()]), 'video-5')
  assert.equal(initialOpen([video(), target()]), null)
})

const acc = (o: Record<string, any>): any => ({ platform: 'tiktok', id: 1, name: 'tt', can_publish: true, needs_reconnect: false, mode: 'api', ...o })
const config: any = { max_upload_bytes: 1000, youtube_max_duration_sec: 180, instagram_max_duration_sec: 900 }
const state = (o: Partial<ComposeState> = {}): ComposeState => ({
  hasVideo: true, size: 100, duration: 30, title: 'T', chosen: [], opts: {}, creators: {}, when: 'at',
  at: new Date('2026-12-01T10:00:00Z'), sameTime: true, times: {}, ...o,
})
const now = new Date('2026-11-24T10:00:00Z').getTime()

test('nom d’une vidéo du téléphone', () => {
  assert.equal(fileNameOf('file:///x/IMG_1.MOV'), 'IMG_1.MOV')
  assert.equal(fileNameOf('file:///x/abc', null, 'video/quicktime'), 'abc.mov')
  assert.equal(fileNameOf('content://x/123', 'clip.mp4'), 'clip.mp4')
})

test('ligne simplement programmée : pas de texte « programmée » à droite', () => {
  const [g] = groupItems([target({ status: 'SCHEDULED' })])
  assert.equal(rowSide(g).text, '')
})

test('publier soi-même : lien par réseau et textes à copier', () => {
  assert.equal(linkOk('instagram', ''), true)
  assert.equal(linkOk('instagram', 'https://www.instagram.com/reel/DAbc12/'), true)
  assert.equal(linkOk('instagram', 'https://www.tiktok.com/@a/video/1'), false)
  assert.equal(linkOk('youtube', 'https://youtu.be/abcDEF12345'), true)
  assert.equal(linkOk('youtube', 'https://youtube.com/@chaine'), false)
  assert.equal(linkOk('tiktok', 'https://vm.tiktok.com/abc'), true)
  assert.deepEqual(manualTexts({ platform: 'youtube', options: { title: 'Nocturne', description: 'Au piano' } } as any, 'commun'),
    [['Titre YouTube', 'Nocturne'], ['Description', 'Au piano']])
  assert.deepEqual(manualTexts({ platform: 'instagram', options: { caption: 'Clair', hashtags: ['piano'] } } as any, ''), [['Légende', 'Clair\n\n#piano']])
  assert.deepEqual(manualTexts({ platform: 'tiktok', options: { title: 'Clair\n\n#piano', hashtags: ['piano'] } } as any, ''), [['Légende', 'Clair\n\n#piano']])
  assert.deepEqual(manualTexts({ platform: 'tiktok', options: {} } as any, 'Texte commun'), [['Légende', 'Texte commun']])
})

test('postReferences : valeurs non vides triées, rien sans références', () => {
  assert.deepEqual(postReferences({}), [])
  assert.deepEqual(postReferences({ references: { url_music: 'https://music.chapote.fr/s/a?c=1', vide: '  ', nul: null, a: 'x' } }),
    [['a', 'x'], ['url_music', 'https://music.chapote.fr/s/a?c=1']])
})
