// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-twitch.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CLIP_TWITCH_ERROR_LABEL, TWITCH_CLIPS_MAX, TWITCH_FETCH_ADMIN_ONLY, accountCopiesLine, canCheckClip, checkPassage, clipTwitchErrorLabel, copyView, daysLeft,
  defaultPassage, expiryLine, fetchSwitch, fmtClock, launchTitle, parseClock, pickTwitchAccount, refusedLine, storageLine, toggleClip, twitchClipJobsPath,
  twitchClipsPath, twitchStoragePath, twitchVideoJobsPath, twitchVideosPath, videoExpiry, videoUsable, type TwitchClip, type TwitchCopy,
  type TwitchVideo,
} from './clip-twitch.ts'
import { TWITCH_ERROR_LABEL } from '../../../socle/twitch.ts'

const NOW = Date.parse('2026-12-06T12:00:00Z')
const copy = (p: Partial<TwitchCopy>): TwitchCopy => ({ state: 'none', bytes: 0, keep_until: null, progress: null, note: null, ...p })
const apiError = (code: string) => Object.assign(new Error('message du serveur'), { status: 400, data: { code, message: 'x' } })

test('adresses : chaîne, période et curseur en paramètres, id de vidéo encodé', () => {
  assert.equal(twitchClipsPath({ account_id: 3, period: '7d' }), '/api/cm/admin/proto-cut/twitch/clips?account_id=3&period=7d')
  assert.equal(twitchClipsPath({ account_id: 3, period: 'all', after: 'a b=' }), '/api/cm/admin/proto-cut/twitch/clips?account_id=3&period=all&after=a%20b%3D')
  assert.equal(twitchVideosPath({ account_id: 3, after: null }), '/api/cm/admin/proto-cut/twitch/videos?account_id=3')
  assert.equal(twitchClipJobsPath(), '/api/cm/admin/proto-cut/twitch/clips/jobs')
  assert.equal(twitchVideoJobsPath('12/3'), '/api/cm/admin/proto-cut/twitch/videos/12%2F3/jobs')
  assert.equal(twitchStoragePath(), '/api/cm/admin/proto-cut/twitch/storage')
  assert.equal(twitchStoragePath(4), '/api/cm/admin/proto-cut/twitch/storage/4')
})

test('chaîne affichée : la choisie si elle existe encore, sinon la première en état, sinon la première', () => {
  const accounts = [{ id: 1, status: 'reconnect' as const }, { id: 2, status: 'ok' as const }]
  assert.equal(pickTwitchAccount(accounts, 1), 1)
  assert.equal(pickTwitchAccount(accounts, 9), 2)
  assert.equal(pickTwitchAccount(accounts, null), 2)
  assert.equal(pickTwitchAccount([{ id: 5, status: 'reconnect' }], null), 5)
  assert.equal(pickTwitchAccount([], 1), null)
})

test('sélection : 10 clips au plus, le 11ᵉ ne se coche pas, un clip coché se décoche', () => {
  let sel: string[] = []
  for (let i = 1; i <= TWITCH_CLIPS_MAX; i++) sel = toggleClip(sel, `c${i}`)
  assert.equal(sel.length, 10)
  assert.equal(canCheckClip(sel, 'c11'), false)
  assert.deepEqual(toggleClip(sel, 'c11'), sel)
  assert.equal(canCheckClip(sel, 'c3'), true)
  sel = toggleClip(sel, 'c3')
  assert.equal(sel.length, 9)
  assert.equal(sel.includes('c3'), false)
  assert.deepEqual(toggleClip(sel, 'c11').at(-1), 'c11')
})

test('clips non lancés : rien sans refus, phrase au singulier ou au pluriel avec le message de l’API', () => {
  assert.equal(refusedLine(null), null)
  const r = { code: 'clip_quota' as const, message: 'Limite du jour atteinte.', limit: 'projects_day' as const }
  assert.deepEqual(refusedLine({ ...r, count: 1 }), { text: '1 clip non lancé : {message}', vars: { message: 'Limite du jour atteinte.' } })
  assert.deepEqual(refusedLine({ ...r, count: 3 }), { text: '{n} clips non lancés : {message}', vars: { n: 3, message: 'Limite du jour atteinte.' } })
})

test('expiration d’une archive : celle de l’API, sinon +7 j (+60 j partenaire), rien pour un temps fort', () => {
  const created_at = '2026-12-01T20:00:00Z'
  assert.equal(videoExpiry({ type: 'archive', created_at }, ''), '2026-12-08T20:00:00.000Z')
  assert.equal(videoExpiry({ type: 'archive', created_at }, 'affiliate'), '2026-12-08T20:00:00.000Z')
  assert.equal(videoExpiry({ type: 'archive', created_at }, 'partner'), '2027-01-30T20:00:00.000Z')
  assert.equal(videoExpiry({ type: 'highlight', created_at }, 'partner'), null)
  assert.equal(videoExpiry({ type: 'upload', created_at }, ''), null)
  assert.equal(videoExpiry({ type: 'archive', created_at, expires_at: '2026-12-09T00:00:00Z' }, ''), '2026-12-09T00:00:00Z')
  assert.equal(videoExpiry({ type: 'archive', created_at: null }, ''), null)
})

test('échéance : jours restants, orange à 2 jours ou moins, délai passé', () => {
  assert.equal(daysLeft('2026-12-09T13:00:00Z', NOW), 3)
  assert.equal(daysLeft('2026-12-06T11:00:00Z', NOW), null)
  assert.equal(daysLeft('pas une date', NOW), null)
  assert.equal(expiryLine(null, NOW), null)
  assert.deepEqual(expiryLine('2026-12-10T13:00:00Z', NOW), { text: 'Effacé par Twitch dans {n} jours', vars: { n: 4 }, tone: 'muted' })
  assert.deepEqual(expiryLine('2026-12-08T13:00:00Z', NOW), { text: 'Effacé par Twitch dans {n} jours', vars: { n: 2 }, tone: 'warn' })
  assert.deepEqual(expiryLine('2026-12-07T13:00:00Z', NOW), { text: 'Effacé par Twitch dans 1 jour', vars: { n: 1 }, tone: 'warn' })
  assert.equal(expiryLine('2026-12-06T18:00:00Z', NOW)?.text, 'Effacé par Twitch dans moins d’un jour')
  assert.equal(expiryLine('2026-12-01T00:00:00Z', NOW)?.text, 'Délai de Twitch dépassé')
})

test('copie : un libellé par état, états internes error et removed compris, état inconnu = pas de copie', () => {
  assert.deepEqual(copyView(copy({ state: 'none' }), NOW), { text: 'Pas de copie sur le serveur', vars: {}, tone: 'muted', note: null })
  assert.equal(copyView(null, NOW).text, 'Pas de copie sur le serveur')
  assert.equal(copyView(copy({ state: 'queued' }), NOW).text, 'Copie prévue sur le serveur')
  assert.deepEqual(copyView(copy({ state: 'downloading', progress: 0.426 }), NOW), { text: 'Copie en cours ({pct} %)', vars: { pct: 43 }, tone: 'info', note: null })
  assert.equal(copyView(copy({ state: 'downloading' }), NOW).text, 'Copie en cours')
  assert.deepEqual(copyView(copy({ state: 'ready', bytes: 3.2e9, keep_until: '2026-12-16T13:00:00Z' }), NOW),
    { text: 'Copie prête ({size}), gardée encore {n} j', vars: { size: '3,2 Go', n: 10 }, tone: 'ok', note: null })
  assert.deepEqual(copyView(copy({ state: 'ready', bytes: 5e8 }), NOW), { text: 'Copie prête ({size})', vars: { size: '500 Mo' }, tone: 'ok', note: null })
  assert.equal(copyView(copy({ state: 'expired' }), NOW).tone, 'danger')
  assert.equal(copyView(copy({ state: 'skipped_disk' }), NOW).text, 'Pas copié : place insuffisante sur le serveur')
  assert.deepEqual(copyView(copy({ state: 'error', note: 'yt-dlp a échoué' }), NOW),
    { text: 'Pas de copie sur le serveur', vars: {}, tone: 'muted', note: 'yt-dlp a échoué' })
  assert.deepEqual(copyView(copy({ state: 'removed', note: 'Plafond atteint' }), NOW),
    { text: 'Copie effacée du serveur', vars: {}, tone: 'muted', note: 'Plafond atteint' })
  assert.equal(copyView(copy({ state: 'bizarre' as 'none' }), NOW).text, 'Pas de copie sur le serveur')
})

test('stream utilisable : pas en direct, et effacé par Twitch seulement avec une copie prête', () => {
  assert.deepEqual(videoUsable({ live: false, gone: false, copy: copy({}) }), { ok: true })
  assert.equal(videoUsable({ live: true, gone: false, copy: copy({}) }).ok, false)
  assert.equal(videoUsable({ live: false, gone: true, copy: copy({ state: 'expired' }) }).ok, false)
  assert.equal(videoUsable({ live: false, gone: true, copy: copy({ state: 'none' }) }).ok, false)
  assert.deepEqual(videoUsable({ live: false, gone: true, copy: copy({ state: 'ready', bytes: 1 }) }), { ok: true })
})

test('temps : m:ss et h:mm:ss lus, le reste refusé, format aller-retour', () => {
  assert.equal(parseClock('1:15'), 75)
  assert.equal(parseClock(' 90:00 '), 5400)
  assert.equal(parseClock('1:02:05'), 3725)
  assert.equal(parseClock('0:00'), 0)
  for (const bad of ['', '75', '1:5', '1:60', '1:02:60', 'a:bc', '-1:00', '1:00:00:00']) assert.equal(parseClock(bad), null, bad)
  assert.equal(fmtClock(75), '1:15')
  assert.equal(fmtClock(3725.8), '1:02:05')
  assert.equal(fmtClock(-3), '0:00')
  for (const s of [0, 59, 61, 3599, 3600, 4000]) assert.equal(parseClock(fmtClock(s)), s)
})

test('passage proposé : du début, sur la limite ou tout le stream s’il est plus court', () => {
  assert.deepEqual(defaultPassage(3 * 3600, 90), { start: '0:00', end: '1:30:00' })
  assert.deepEqual(defaultPassage(600, 90), { start: '0:00', end: '10:00' })
  assert.deepEqual(defaultPassage(0, 90), { start: '0:00', end: '1:30:00' })
})

test('validation d’un passage : début < fin, durée ≤ limite, fin dans le stream, champs lisibles', () => {
  const ctx = { maxMin: 90, duration: 3 * 3600 }
  assert.deepEqual(checkPassage({ start: '10:00', end: '1:00:00' }, ctx), { ok: true, start: 600, end: 3600 })
  assert.deepEqual(checkPassage({ start: '0:00', end: '1:30:00' }, ctx), { ok: true, start: 0, end: 5400 })
  assert.equal((checkPassage({ start: 'x', end: '1:00' }, ctx) as { text: string }).text, 'Début illisible : écrivez m:ss ou h:mm:ss.')
  assert.equal((checkPassage({ start: '0:00', end: '' }, ctx) as { text: string }).text, 'Fin illisible : écrivez m:ss ou h:mm:ss.')
  assert.equal((checkPassage({ start: '5:00', end: '5:00' }, ctx) as { text: string }).text, 'La fin du passage doit venir après son début.')
  assert.deepEqual(checkPassage({ start: '0:00', end: '1:30:01' }, ctx),
    { ok: false, text: 'Passage trop long ({n} min) : {max} min au plus (limite de Clip Maker).', vars: { n: 90, max: 90 } })
  assert.deepEqual(checkPassage({ start: '2:30:00', end: '3:00:02' }, ctx), { ok: false, text: 'Le passage dépasse la fin du stream ({end}).', vars: { end: '3:00:00' } })
  assert.equal(checkPassage({ start: '2:30:00', end: '3:00:01' }, ctx).ok, true)
  assert.equal(checkPassage({ start: '0:00', end: '5:00:00' }, { maxMin: 400 }).ok, true)
})

test('erreurs : codes des listes et lancements, puis ceux de la connexion, sinon null', () => {
  for (const [code, label] of Object.entries(CLIP_TWITCH_ERROR_LABEL)) assert.equal(clipTwitchErrorLabel(apiError(code)), label)
  assert.equal(clipTwitchErrorLabel(apiError('twitch_reconnect')), TWITCH_ERROR_LABEL.twitch_reconnect)
  assert.equal(clipTwitchErrorLabel(apiError('twitch_disabled')), TWITCH_ERROR_LABEL.twitch_disabled)
  assert.equal(clipTwitchErrorLabel(apiError('twitch_bad_passage')), null)
  assert.equal(clipTwitchErrorLabel(apiError('clip_quota')), null)
  assert.equal(clipTwitchErrorLabel(new Error('réseau')), null)
  assert.equal(clipTwitchErrorLabel(null), null)
})

test('réglages : place prise sur le plafond, conservation, copies par chaîne', () => {
  assert.deepEqual(storageLine({ used_bytes: 15e9, max_bytes: 60e9, keep_days: 14 }),
    { text: 'Copies des streams : {used} sur {max}, gardées {days} jours.', vars: { used: '15,0 Go', max: '60,0 Go', days: 14 }, ratio: 0.25 })
  assert.equal(storageLine({ used_bytes: 0, max_bytes: 60e9, keep_days: 14 }).vars.used, '0 Mo')
  assert.equal(storageLine({ used_bytes: 70e9, max_bytes: 60e9, keep_days: 14 }).ratio, 1)
  assert.equal(storageLine({ used_bytes: 1, max_bytes: 0, keep_days: 14 }).ratio, 0)
  assert.deepEqual(accountCopiesLine({ copies: 0, used_bytes: 0 }), { text: 'Aucune copie de stream', vars: {} })
  assert.deepEqual(accountCopiesLine({ copies: 1, used_bytes: 2e9 }), { text: '1 copie de stream ({size})', vars: { size: '2,0 Go' } })
  assert.deepEqual(accountCopiesLine({ copies: 3, used_bytes: 9e9 }), { text: '{n} copies de streams ({size})', vars: { n: 3, size: '9,0 Go' } })
})

test('titre du lancement : nombre de clips, ou passage du stream avec son titre s’il en a un', () => {
  const clip = { id: 'a' } as TwitchClip
  assert.deepEqual(launchTitle({ kind: 'clips', account_id: 1, clips: [clip] }), { text: '1 clip Twitch : un projet', vars: {} })
  assert.deepEqual(launchTitle({ kind: 'clips', account_id: 1, clips: [clip, { ...clip, id: 'b' }] }), { text: '{n} clips Twitch : un projet par clip', vars: { n: 2 } })
  const video = { id: '1', title: 'Soirée' } as TwitchVideo
  assert.deepEqual(launchTitle({ kind: 'vod', account_id: 1, video, start: 60, end: 3725 }),
    { text: 'Passage {start}–{end} de « {title} »', vars: { start: '1:00', end: '1:02:05', title: 'Soirée' } })
  assert.deepEqual(launchTitle({ kind: 'vod', account_id: 1, video: { ...video, title: '' }, start: 0, end: 90 }),
    { text: 'Passage {start}–{end} du stream', vars: { start: '0:00', end: '1:30' } })
})

test('interrupteur de récupération : actif avec fetch_auto, sinon éteint, désactivé et expliqué', () => {
  assert.deepEqual(fetchSwitch({ fetch: true, fetch_auto: true }), { on: true, disabled: false, note: null })
  assert.deepEqual(fetchSwitch({ fetch: false, fetch_auto: true }), { on: false, disabled: false, note: null })
  assert.deepEqual(fetchSwitch({ fetch: true, fetch_auto: false }), { on: false, disabled: true, note: TWITCH_FETCH_ADMIN_ONLY })
})
