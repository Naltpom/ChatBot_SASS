import { test } from 'node:test'
import assert from 'node:assert/strict'

const store = new Map<string, string>()
;(globalThis as { sessionStorage?: unknown }).sessionStorage = {
  getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v) }, removeItem: (k: string) => { store.delete(k) },
}
const { clearLocal, isPast, loadLocal, mergeAnswers, nextStep, notifPrefs, parseTags, saveLocal, STEP_ORDER, withTags } = await import('./parcours-discussion.ts')

const none = { uploaded: false, accounts: 0, scheduled: false, status: null }
const base = { who: 'own', count: '1', platforms: ['tiktok'], per_time: 10 } as const

test('les questions dans l’ordre, puis la vidéo, la légende, le compte et la programmation', () => {
  assert.equal(nextStep({}, none), 'who')
  assert.equal(nextStep({ who: 'own' }, none), 'count')
  assert.equal(nextStep({ who: 'own', count: '1', platforms: [] }, none), 'platforms')
  // Aucune question sur Google Drive : après les plateformes, le nombre de vidéos à la fois.
  assert.equal(nextStep({ who: 'own', count: '1', platforms: ['tiktok'] }, none), 'per_time')
  assert.equal(nextStep({ ...base }, none), 'video')
  assert.equal(nextStep({ ...base }, { ...none, uploaded: true }), 'typical')
  assert.equal(nextStep({ ...base, typical: 'yes' }, { ...none, uploaded: true }), 'caption')
  assert.equal(nextStep({ ...base, typical: 'yes', caption: 'help' }, { ...none, uploaded: true }), 'caption_edit')
  const written = { ...base, typical: 'yes', caption: 'own', caption_done: true } as const
  assert.equal(nextStep(written, { ...none, uploaded: true }), 'connect')
  // Retour de la connexion chez la plateforme : le compte est là, on programme.
  assert.equal(nextStep(written, { ...none, uploaded: true, accounts: 1 }), 'schedule')
})

test('pendant l’attente, les petites questions ; après la mise en ligne, le commentaire puis la finalisation', () => {
  const a = { ...base, typical: 'yes', caption: 'own', caption_done: true } as const
  const waiting = { uploaded: true, accounts: 1, scheduled: true, status: 'SCHEDULED' }
  assert.equal(nextStep(a, waiting), 'palette')
  assert.equal(nextStep({ ...a, palette: 'warm' }, waiting), 'theme')
  assert.equal(nextStep({ ...a, palette: 'warm', theme: 'system' }, waiting), 'notif')
  assert.equal(nextStep({ ...a, palette: 'warm', theme: 'system', notif: 'important' }, waiting), 'tour')
  assert.equal(nextStep({ ...a, palette: 'warm', theme: 'system', notif: 'important', tour_done: true }, waiting), 'waiting')
  assert.equal(nextStep({ ...a, palette: 'warm' }, { ...waiting, status: 'PUBLISHING' }), 'theme')
  // En ligne : les questions restantes sont laissées de côté.
  assert.equal(nextStep(a, { ...waiting, status: 'PUBLISHED' }), 'comment')
  assert.equal(nextStep({ ...a, comment: 'seen' }, { ...waiting, status: 'PUBLISHED' }), 'finalise')
  assert.equal(nextStep(a, { ...waiting, status: 'FAILED' }), 'finalise')
  assert.equal(nextStep(a, { ...waiting, status: 'INBOX' }), 'finalise')
  // Vidéo déjà programmée (rechargement après l'envoi) : jamais « choisissez une vidéo ».
  assert.equal(nextStep(a, { ...waiting, uploaded: false, status: 'PUBLISHED' }), 'comment')
  assert.ok(isPast('who', 'count') && !isPast('finalise', 'comment'))
})

test('aucune étape Google Drive dans la conversation, même si les réponses enregistrées en contiennent une', () => {
  assert.ok(!(STEP_ORDER as string[]).includes('drive'))
  const saved = { who: 'own', count: '1', platforms: ['tiktok'], drive: '0' } as Parameters<typeof nextStep>[0]
  assert.equal(nextStep(saved, none), 'per_time')
})

test('notifications : « Tout », « Seulement l’important », « Le strict minimum », sans toucher aux canaux verrouillés', () => {
  const ch = (on = true, locked = false) => ({ on, locked })
  const types = [
    { key: 'reconnect', level: 'critique' as const, channels: { phone: ch(true, true), web: ch(true, true), email: ch(true, true) } },
    { key: 'failed', level: 'important' as const, channels: { phone: ch(), web: ch(), email: ch() } },
    { key: 'published', level: 'info' as const, channels: { phone: ch(), web: ch() } },
  ]
  assert.deepEqual(notifPrefs(types, 'all'), {})
  assert.deepEqual(notifPrefs(types, 'important'), { published: { phone: false, web: false } })
  assert.deepEqual(notifPrefs(types, 'minimum'), { failed: { phone: false, web: false }, published: { phone: false, web: false } })
  const off = [{ key: 'published', level: 'info' as const, channels: { phone: ch(false), web: ch(false) } }]
  assert.deepEqual(notifPrefs(off, 'all'), { published: { phone: true, web: true } })
})

test('mémoire de l’onglet et réponses du serveur', () => {
  clearLocal()
  assert.deepEqual(loadLocal(), {})
  saveLocal({ who: 'own', count: '1' })
  assert.deepEqual(loadLocal(), { who: 'own', count: '1' })
  assert.deepEqual(mergeAnswers({ count: '2-5' }, loadLocal()), { who: 'own', count: '2-5' })
  assert.deepEqual(mergeAnswers(null, loadLocal()), { who: 'own', count: '1' })
  store.set('cm.parcours.discussion', '{pas du json')
  assert.deepEqual(loadLocal(), {})
})

test('hashtags tapés librement, puis ajoutés à la légende', () => {
  assert.deepEqual(parseTags('coiffure, #tuto  #Tuto ##chignon!'), ['#coiffure', '#tuto', '#chignon'])
  assert.equal(withTags('Trois gestes #tuto', ['#tuto', '#coiffure']), 'Trois gestes #tuto\n\n#coiffure')
  assert.equal(withTags('', ['#a']), '#a')
  assert.equal(withTags('Texte', []), 'Texte')
})
