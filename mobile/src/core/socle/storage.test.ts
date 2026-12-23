// FICHIER COPIÉ depuis shared/cm-core/socle/storage.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  GIB, STORAGE_TEXTS, confirmLoweredQuota, curvePoints, driveVisible, effectiveQuota, fmtBytes, gbInput, isUnlimited, lastTotal, parseGb,
  quotaImpactQuestion, quotaLowered, rotationList, rotationNotice, sizeText, storageGauge, storageState, storageTone, usedPercent,
  RETENTION_HELP, RETENTION_PURGE_BUTTON, RETENTION_PURGE_CONFIRM_OK, RETENTION_PURGE_CONFIRM_TITLE, isRotationCancelled, parseRetentionField, retentionAccess, retentionDueText, retentionField, retentionOptions, retentionPurgeConfirm, retentionPurgedText, retentionValue, rotationQuestion,
  rotationRequired, storageFullText, withRotationBody, withRotationConsent, type RotationConsent,
} from './storage.ts'
import type { StorageInfo } from './types.ts'

const GB = 1024 ** 3
const info = (extra: Partial<StorageInfo> = {}): StorageInfo =>
  ({ provider: 'chapote', state: 'ok', used_bytes: 0, quota_bytes: null, unlimited: true, drive_available: false, ...extra })

test('tailles lisibles en unités binaires, comme l\'API', () => {
  assert.equal(fmtBytes(9.5 * GB), '9,5 Go')
  assert.equal(fmtBytes(10 * GB), '10,0 Go')
  assert.equal(fmtBytes(80 * 1024 ** 2), '80 Mo')
  assert.equal(fmtBytes(300 * 1024 ** 2), '0,3 Go')
  assert.equal(fmtBytes(10), '1 Mo')
  assert.equal(fmtBytes(0), '0 Mo')
  assert.equal(fmtBytes(null), '0 Mo')
})

test('sans quota : place prise et phrase « sans limite » seulement si l\'API le dit', () => {
  const g = storageGauge(info({ used_bytes: 2 * GB }))
  assert.equal(g.state, 'ok')
  assert.equal(g.ratio, null)
  assert.deepEqual(g.usage, { key: '{used} utilisés', params: { used: '2,0 Go' } })
  assert.equal(g.badge, null)
  assert.equal(g.notice, 'Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.')
  assert.equal(storageGauge({ used_bytes: 0, quota_bytes: null }).notice, null)   // unlimited non annoncé
  assert.equal(isUnlimited({ used_bytes: 0, quota_bytes: null }), true)
  assert.equal(isUnlimited({ used_bytes: 0, quota_bytes: 10 * GB }), false)
})

test('quota 10 Go, 9,5 Go utilisés : presque plein, jauge et médias qui partiraient en premier', () => {
  const s = info({
    state: 'almost_full', used_bytes: 9.5 * GB, quota_bytes: 10 * GB, unlimited: false,
    rotation_next: [
      { post_id: 12, title: 'Récap de novembre', at: '2026-11-20T10:00:00Z', bytes: 400 * 1024 ** 2 },
      { post_id: 5, title: '  ', at: '2026-11-02T08:00:00Z', bytes: 1.2 * GB },
      { post_id: 9, title: 'Concert', at: '2026-11-10T19:00:00Z', bytes: 2 * GB },
    ],
  })
  const g = storageGauge(s)
  assert.equal(g.state, 'almost_full')
  assert.equal(g.badge, 'Presque plein')
  assert.equal(g.ratio, 0.95)
  assert.deepEqual(g.usage, { key: '{used} utilisés sur {quota}', params: { used: '9,5 Go', quota: '10,0 Go' } })
  assert.equal(g.notice, null)
  const list = rotationList(s)
  assert.ok(list)
  assert.equal(list.title, 'Si la place manque, ces médias partiront en premier')
  assert.deepEqual(list.rows.map(r => [r.postId, r.title, r.at]), [
    [5, 'Publication sans titre', '2026-11-02T08:00:00Z'], [9, 'Concert', '2026-11-10T19:00:00Z'], [12, 'Récap de novembre', '2026-11-20T10:00:00Z']])
  assert.equal(list.rows[0].untitled, true)
  assert.equal(list.rows[0].size, '1,2 Go')
  assert.equal(rotationList(s, 1)?.rows.length, 1)
})

test('état calculé quand l\'API ne le donne pas ; liste seulement si la place manque', () => {
  assert.equal(storageState({ used_bytes: 9.5 * GB, quota_bytes: 10 * GB, unlimited: false }), 'almost_full')
  assert.equal(storageState({ used_bytes: 10 * GB, quota_bytes: 10 * GB, unlimited: false }), 'full')
  assert.equal(storageState({ used_bytes: 5 * GB, quota_bytes: 10 * GB, unlimited: false }), 'ok')
  assert.equal(storageState({ used_bytes: 50 * GB, quota_bytes: null }), 'ok')
  assert.equal(storageGauge({ used_bytes: 12 * GB, quota_bytes: 10 * GB, unlimited: false }).ratio, 1)
  assert.equal(storageGauge({ used_bytes: 12 * GB, quota_bytes: 10 * GB, unlimited: false }).badge, 'Plein')
  const candidates = [{ post_id: 1, title: 'A', at: '2026-11-01T00:00:00Z', bytes: GB }]
  assert.equal(rotationList(info({ used_bytes: 5 * GB, quota_bytes: 10 * GB, unlimited: false, rotation_next: candidates })), null)
  assert.equal(rotationList(info({ state: 'full', used_bytes: 10 * GB, quota_bytes: 10 * GB, unlimited: false })), null)
  assert.equal(rotationList(info({ used_bytes: 50 * GB, rotation_next: candidates })), null)
})

test('options Google Drive : seulement pour un tiroir qui en a déjà relié un', () => {
  assert.equal(driveVisible(info()), false)
  assert.equal(driveVisible(info({ drive_available: true })), true)
  assert.equal(driveVisible({}), true)                       // serveur qui ne connaît que le Drive
  assert.equal(driveVisible(null), false)
})

test('administration : taille lisible en unités binaires', () => {
  assert.deepEqual(sizeText(0), { text: '{n} Mo', n: 0 })
  assert.deepEqual(sizeText(null), { text: '{n} Mo', n: 0 })
  assert.deepEqual(sizeText(300 * 1024 ** 2), { text: '{n} Go', n: 0.3 })
  assert.deepEqual(sizeText(50 * 1024 ** 2), { text: '{n} Mo', n: 50 })
  assert.deepEqual(sizeText(9.5 * GIB), { text: '{n} Go', n: 9.5 })
  assert.deepEqual(sizeText(1.5 * 1024 ** 4), { text: '{n} To', n: 1.5 })
})

test('administration : saisie en Go', () => {
  assert.equal(gbInput(null), '')
  assert.equal(gbInput(0), '')
  assert.equal(gbInput(10 * GIB), '10')
  assert.equal(gbInput(2.5 * GIB), '2.5')
  assert.equal(parseGb(''), 0)
  assert.equal(parseGb('  '), 0)
  assert.equal(parseGb('0'), 0)
  assert.equal(parseGb('10'), 10 * GIB)
  assert.equal(parseGb('2,5'), 2.5 * GIB)
  assert.equal(parseGb('2.5'), 2.5 * GIB)
  assert.equal(parseGb('-1'), undefined)
  assert.equal(parseGb('dix'), undefined)
  assert.equal(parseGb('1e3'), undefined)
  // 100 To au plus, comme l'API.
  assert.equal(parseGb('102400'), 102400 * GIB)
  assert.equal(parseGb('102401'), undefined)
})

test('administration : couleur, pourcentage et quota effectif', () => {
  assert.equal(storageTone(null), 'muted')
  assert.equal(storageTone(50), 'ok')
  assert.equal(storageTone(90), 'warn')
  assert.equal(storageTone(100), 'danger')
  assert.equal(usedPercent(5, 10), 50)
  assert.equal(usedPercent(5, null), null)
  assert.equal(usedPercent(5, 0), null)
  assert.deepEqual(effectiveQuota(null, 10 * GIB), { bytes: 10 * GIB, source: 'default' })
  assert.deepEqual(effectiveQuota(null, null), { bytes: null, source: 'default' })
  assert.deepEqual(effectiveQuota({ quota_bytes: 0 }, 10 * GIB), { bytes: null, source: 'exception' })
  assert.deepEqual(effectiveQuota({ quota_bytes: 2 * GIB }, null), { bytes: 2 * GIB, source: 'exception' })
})

test('administration : points de la courbe et dernier total', () => {
  const d = (total_bytes: number) => ({ total_bytes })
  assert.deepEqual(curvePoints([], 100, 50), { points: '', max: 0 })
  assert.deepEqual(curvePoints([d(4)], 100, 50), { points: '0,0 100,0', max: 4 })
  assert.deepEqual(curvePoints([d(0), d(0)], 100, 50), { points: '0,50 100,50', max: 0 })
  assert.deepEqual(curvePoints([d(0), d(5), d(10)], 100, 50), { points: '0,50 50,25 100,0', max: 10 })
  assert.equal(lastTotal({ start_total_bytes: 7, days: [] }), 7)
  assert.equal(lastTotal({ start_total_bytes: 7, days: [{ day: '2026-12-01', added_bytes: 3, removed_bytes: 0, net_bytes: 3, total_bytes: 10 }] }), 10)
})

test('espace plein au-delà du quota : date de début de la rotation', () => {
  const full = info({ state: 'full', used_bytes: 12 * GB, quota_bytes: 10 * GB, unlimited: false, rotation_after: '2027-01-08T09:00:00Z' })
  const before = new Date('2026-12-20T09:00:00Z')
  assert.deepEqual(rotationNotice(full, before), {
    key: 'Espace plein : les médias les plus anciens déjà publiés pourront être supprimés à partir du {date}.', at: '2027-01-08T09:00:00Z',
  })
  const due = rotationNotice(full, new Date('2027-01-08T09:00:00Z'))
  assert.equal(due?.key, 'Espace plein : les médias les plus anciens déjà publiés peuvent être supprimés dès maintenant.')
  assert.equal(rotationNotice(full, new Date('2027-02-01T00:00:00Z'))?.key, due?.key)
  for (const k of [rotationNotice(full, before)?.key, due?.key]) assert.ok(STORAGE_TEXTS.includes(k ?? ''), k)
  assert.equal(rotationNotice({ ...full, rotation_after: null }), null)
  assert.equal(rotationNotice({ ...full, rotation_after: undefined }), null)
  assert.equal(rotationNotice({ ...full, state: 'almost_full', used_bytes: 9.5 * GB }), null)
  assert.equal(rotationNotice({ ...full, quota_bytes: null, unlimited: true }), null)
})

test('quota abaissé : mesuré seulement s\'il passe sous celui qui s\'applique', () => {
  assert.equal(quotaLowered(10 * GB, 5 * GB), true)
  assert.equal(quotaLowered(null, 5 * GB), true)
  assert.equal(quotaLowered(0, 5 * GB), true)
  assert.equal(quotaLowered(5 * GB, 5 * GB), false)
  assert.equal(quotaLowered(5 * GB, 10 * GB), false)
  assert.equal(quotaLowered(5 * GB, 0), false)
  assert.equal(quotaLowered(5 * GB, null), false)
})

test('quota abaissé : question selon les tiroirs qui débordent', () => {
  assert.equal(quotaImpactQuestion({ drawers_over: 0, bytes_over: 0, notice_days: 30 }), null)
  const one = quotaImpactQuestion({ drawers_over: 1, bytes_over: 2 * GB, notice_days: 30 })
  assert.deepEqual(one, { key: '1 tiroir dépasse ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?', n: 1, bytesOver: 2 * GB, days: 30 })
  const many = quotaImpactQuestion({ drawers_over: 3, bytes_over: 7 * GB, notice_days: 30 })
  assert.equal(many?.key, '{n} tiroirs dépassent ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?')
  assert.equal(many?.n, 3)
  for (const k of [one?.key, many?.key]) assert.ok(STORAGE_TEXTS.includes(k ?? ''), k)
})

test('quota abaissé : mesure, question, puis accord', async () => {
  const calls: string[] = []
  const measure = (over: number) => async () => { calls.push('measure'); return { drawers_over: over, bytes_over: over * GB, notice_days: 30 } }
  const ask = (answer: boolean) => async () => { calls.push('ask'); return answer }
  assert.equal(await confirmLoweredQuota(5 * GB, 10 * GB, measure(2), ask(false)), true)
  assert.deepEqual(calls, [])
  assert.equal(await confirmLoweredQuota(10 * GB, 5 * GB, measure(0), ask(false)), true)
  assert.deepEqual(calls, ['measure'])
  calls.length = 0
  assert.equal(await confirmLoweredQuota(null, 5 * GB, measure(2), ask(false)), false)
  assert.deepEqual(calls, ['measure', 'ask'])
  assert.equal(await confirmLoweredQuota(null, 5 * GB, measure(2), ask(true)), true)
})

test('textes : clés françaises sans doublon', () => {
  assert.equal(new Set(STORAGE_TEXTS).size, STORAGE_TEXTS.length)
  assert.ok(STORAGE_TEXTS.includes('Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.'))
  for (const k of ['{n} To', '{n} Go', '{n} Mo']) assert.ok(STORAGE_TEXTS.includes(k), k)
})

const rotation409 = (candidates: { post_id: number }[], more: number[] = []) => Object.assign(new Error('Place insuffisante'), {
  status: 409, data: { code: 'rotation_required', needed_bytes: 3 * GB, free_bytes: GB, freed_bytes: 2 * GB, candidates,
    candidates_count: candidates.length + more.length, candidate_ids: [...candidates.map(c => c.post_id), ...more] },
})
const candidate = { post_id: 4, title: '  Récap  ', kind: 'video', size_bytes: GB, published_at: '2026-11-01T10:00:00Z' }

test('409 rotation_required : lu seulement avec son code et sa liste', () => {
  assert.deepEqual(rotationRequired(rotation409([candidate]))?.candidates, [candidate])
  const capped = rotationRequired(rotation409([candidate], [7, 8]))
  assert.deepEqual([capped?.candidates_count, capped?.candidate_ids], [3, [4, 7, 8]])
  const bare = rotationRequired(Object.assign(new Error(), { status: 409, data: { code: 'rotation_required', candidates: [candidate] } }))
  assert.deepEqual([bare?.candidates_count, bare?.candidate_ids], [1, [4]])
  assert.equal(rotationRequired(Object.assign(new Error(), { status: 409, data: { code: 'storage_full' } })), null)
  assert.equal(rotationRequired(Object.assign(new Error(), { status: 400, data: { code: 'rotation_required', candidates: [] } })), null)
  assert.equal(rotationRequired(Object.assign(new Error(), { status: 409, data: { code: 'rotation_required' } })), null)
  assert.equal(rotationRequired(null), null)
})

test('question avant de retirer des médias : titre ou « Sans titre », nature, taille, date', () => {
  const q = rotationQuestion({ candidates: [candidate, { post_id: 5, title: null, kind: 'mystery', size_bytes: -1, published_at: null }] })
  assert.match(q.message, /perdront leur média/)
  assert.equal(q.confirm, 'Supprimer et continuer')
  assert.deepEqual(q.rows[0], { postId: 4, title: 'Récap', untitled: false, kind: 'Vidéo', sizeBytes: GB, publishedAt: '2026-11-01T10:00:00Z', line: '{title} · {kind} · {size} · publiée le {date}' })
  assert.deepEqual(q.rows[1], { postId: 5, title: 'Sans titre', untitled: true, kind: 'Publication', sizeBytes: 0, publishedAt: null, line: '{title} · {kind} · {size}' })
  for (const k of [q.title, q.message, q.confirm, q.cancel, ...q.rows.flatMap(r => [r.kind, r.line]), q.rows[1].title]) assert.ok(STORAGE_TEXTS.includes(k), k)
  assert.equal(q.more, null)
})

test('question : liste limitée par l’API, « … et N autres » pour le reste du plan', () => {
  const q = rotationQuestion({ candidates: [candidate], candidates_count: 23 })
  assert.equal(q.rows.length, 1)
  assert.deepEqual(q.more, { key: '… et {n} autres', n: 22 })
  assert.ok(STORAGE_TEXTS.includes(q.more?.key ?? ''))
})

test('dépôt : question posée sur rotation_required, même requête renvoyée avec tous les identifiants du plan', async () => {
  const calls: RotationConsent[] = []
  const send = async (consent: RotationConsent) => { calls.push(consent); if (!consent) throw rotation409([candidate], [9]); return 'ok' }
  let asked = 0
  assert.equal(await withRotationConsent(send, async q => { asked += q.rows.length; return true }), 'ok')
  assert.deepEqual(calls, [false, [4, 9]])
  assert.equal(asked, 1)
})

test('dépôt : plan changé après l’accord, nouvelle question avec la nouvelle liste, puis abandon au-delà de la limite', async () => {
  const calls: RotationConsent[] = []
  const plans = [rotation409([candidate]), rotation409([candidate], [5])]
  const send = async (consent: RotationConsent) => { calls.push(consent); const p = plans.shift(); if (p) throw p; return 'ok' }
  let asked = 0
  assert.equal(await withRotationConsent(send, async () => { asked++; return true }), 'ok')
  assert.deepEqual(calls, [false, [4], [4, 5]])
  assert.equal(asked, 2)
  let tries = 0
  const always = async () => { tries++; throw rotation409([candidate]) }
  await assert.rejects(withRotationConsent(always, async () => true), e => !isRotationCancelled(e) && (e as { status?: number }).status === 409)
  assert.equal(tries, 4)
})

test('dépôt : refus = rien de renvoyé, erreur d’abandon ; autre erreur ou sans question : remontée telle quelle', async () => {
  const calls: RotationConsent[] = []
  const send = async (consent: RotationConsent) => { calls.push(consent); throw rotation409([candidate]) }
  await assert.rejects(withRotationConsent(send, async () => false), e => isRotationCancelled(e))
  assert.deepEqual(calls, [false])
  await assert.rejects(withRotationConsent(send), e => !isRotationCancelled(e) && (e as Error).message === 'Place insuffisante')
  const other = Object.assign(new Error('Erreur 500'), { status: 500 })
  let asked = false
  await assert.rejects(withRotationConsent(async () => { throw other }, async () => { asked = true; return true }), e => e === other)
  assert.equal(asked, false)
  assert.equal(isRotationCancelled(new Error('x')), false)
  assert.deepEqual(withRotationBody({ a: 1 }, [4, 9]), { a: 1, confirm_rotation: [4, 9] })
  assert.deepEqual(withRotationBody({ a: 1 }, false), { a: 1, confirm_rotation: false })
})

test('storage_full : phrase alignée sur le serveur, tailles à formater', () => {
  const r = storageFullText({ status: 409, data: { code: 'storage_full', needed_bytes: 5, free_bytes: 2 } })
  assert.equal(r?.neededBytes, 5); assert.equal(r?.freeBytes, 2)
  assert.match(r?.key ?? '', /^Quota de stockage atteint/)
  assert.ok(STORAGE_TEXTS.includes(r?.key ?? ''))
  assert.equal(storageFullText({ status: 409, data: { code: 'storage_full', reason: 'scheduled', needed_bytes: 5, free_bytes: 2 } })?.key, r?.key)
  assert.equal(storageFullText({ data: { code: 'storage_full' } }), null)
  assert.equal(storageFullText(new Error('x')), null)
})

test('storage_full file_too_large : fichier plus grand que tout le quota, message du serveur sans taille du quota', () => {
  const big = storageFullText({ status: 409, data: { code: 'storage_full', reason: 'file_too_large', needed_bytes: 30 * GB, free_bytes: GB, quota_bytes: 20 * GB } })
  assert.match(big?.key ?? '', /^Ce fichier fait \{needed\}, plus que tout votre espace de stockage \(\{quota\}\)/)
  assert.equal(big?.neededBytes, 30 * GB); assert.equal(big?.quotaBytes, 20 * GB)
  assert.ok(STORAGE_TEXTS.includes(big?.key ?? ''))
  assert.equal(storageFullText({ status: 409, data: { code: 'storage_full', reason: 'file_too_large', needed_bytes: 30 * GB, free_bytes: GB } }), null)
})

test('storage_full owner_only : tiroir d’une autre personne, seul son propriétaire fait de la place', () => {
  const r = storageFullText({ status: 409, data: { code: 'storage_full', reason: 'owner_only', needed_bytes: 5 } })
  assert.match(r?.key ?? '', /^Le stockage de ce tiroir est plein : seul son propriétaire/)
  assert.ok(STORAGE_TEXTS.includes(r?.key ?? ''))
})

test('conservation : Jamais / juste après / 1 / 7 / 30 / 90 jours, valeurs inconnues = Jamais, accès selon le tiroir', () => {
  assert.deepEqual(retentionOptions().map(o => o.value), [null, 0, 1, 7, 30, 90])
  assert.deepEqual(retentionOptions().map(o => o.n), [undefined, undefined, undefined, 7, 30, 90])
  assert.equal(retentionValue(0), 0); assert.equal(parseRetentionField('0'), 0); assert.equal(retentionField(0), '0')
  for (const o of retentionOptions()) assert.ok(STORAGE_TEXTS.includes(o.key), o.key)
  assert.ok(STORAGE_TEXTS.includes(RETENTION_HELP))
  assert.equal(retentionValue(30), 30)
  assert.equal(retentionValue(14), null)
  assert.equal(retentionValue(undefined), null)
  assert.equal(retentionField(null), 'never'); assert.equal(retentionField(90), '90')
  assert.equal(parseRetentionField('7'), 7); assert.equal(parseRetentionField('never'), null)
  assert.equal(retentionAccess(info({ retention_days: null })), 'edit')
  assert.equal(retentionAccess({ retention_days: 30, not_needed: true }), 'read')
  assert.equal(retentionAccess(info()), null)
  assert.equal(retentionAccess(null), null)
})

test('vider maintenant : phrase selon le nombre de fichiers, confirmation et bilan', () => {
  assert.equal(retentionDueText(null), null)
  assert.equal(retentionDueText(undefined), null)
  const none = retentionDueText({ posts: 0, files: 0, bytes: 0 })
  assert.equal(none?.purgeable, false); assert.match(none?.key ?? '', /^Rien à supprimer/)
  const one = retentionDueText({ posts: 1, files: 1, bytes: 10 })
  assert.equal(one?.purgeable, true); assert.match(one?.key ?? '', /^1 fichier \(\{size\}\) a dépassé/)
  const many = retentionDueText({ posts: 2, files: 5, bytes: 3 * 1024 ** 3 })
  assert.deepEqual([many?.n, many?.bytes, many?.purgeable], [5, 3 * 1024 ** 3, true])
  assert.match(many?.key ?? '', /^\{n\} fichiers/)
  assert.match(retentionPurgeConfirm({ posts: 1, files: 1, bytes: 1 }).key, /^1 fichier .* sera supprimé définitivement/)
  assert.match(retentionPurgeConfirm({ posts: 2, files: 4, bytes: 1 }).key, /^\{n\} fichiers .* seront supprimés définitivement/)
  const purged = (remaining: boolean) => ({ ...info(), freed: { posts: 2, bytes: 7, remaining } })
  assert.deepEqual(retentionPurgedText(purged(false)), { key: 'Médias supprimés : {size} libérés.', bytes: 7 })
  assert.match(retentionPurgedText(purged(true)).key, /Le reste part/)
  for (const k of [none, one, many].map(x => x?.key ?? ''))
    assert.ok(STORAGE_TEXTS.includes(k), k)
  for (const k of [RETENTION_PURGE_BUTTON, RETENTION_PURGE_CONFIRM_TITLE, RETENTION_PURGE_CONFIRM_OK]) assert.ok(STORAGE_TEXTS.includes(k), k)
})
