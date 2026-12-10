// FICHIER COPIÉ depuis shared/cm-core/references.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  AGENT_BY_ASSISTANT, agentActionLabel, agentBy, insertKey, keywordState, noRuleReads, ownValues, placeholders, refChanges, refKeyError, refKeysOf,
  refSlotsPath, refValueError, showRefsBlock, slotEffect, slotState, slotsErrors, sortSlots, unknownRefs, valueItems,
  REF_VALUES_PATH,
} from './references.ts'
import type { RefSlot, RefSlotRule, RefSlots, RefSlotsQuery, RefWriteTarget } from './references.ts'

test('clés citées : dans l’ordre, sans doublon ; {pseudo} n’est pas une référence', () => {
  const texts = ['Salut {pseudo}, la partition : {url_music}', null, 'Encore {url_music} et {Majuscule} {x}', '{lien_2}']
  assert.deepEqual(placeholders(texts), ['pseudo', 'url_music', 'lien_2'])
  assert.deepEqual(refKeysOf(texts), ['url_music', 'lien_2'])
  assert.deepEqual(unknownRefs(texts, ['url_music']), ['lien_2'])
  assert.deepEqual(unknownRefs(['{pseudo} merci'], []), [])
})

test('clé et valeur : mêmes règles que le serveur', () => {
  assert.equal(refKeyError('url_music'), null)
  assert.equal(refKeyError(' URL_music '), null)
  assert.equal(refKeyError('pseudo'), 'reserved')
  assert.equal(refKeyError('1abc'), 'invalid')
  assert.equal(refKeyError('a'), 'invalid')
  assert.equal(refKeyError('a-b'), 'invalid')
  assert.equal(refValueError('url', ''), null)
  assert.equal(refValueError('url', 'https://music.chapote.fr/s/x?i=piano'), null)
  assert.equal(refValueError('url', 'http://x.fr'), 'not_url')
  assert.equal(refValueError('url', 'https://x.fr/a b'), 'not_url')
  assert.equal(refValueError('text', 'n’importe quoi'), null)
  assert.equal(refValueError('text', 'x'.repeat(1001)), 'too_long')
})

test('valeurs à envoyer : seulement les changements, vide = effacer', () => {
  assert.deepEqual(refChanges({ a: 'x', b: 'y' }, { a: 'x ', b: '', c: ' z ' }), { b: null, c: 'z' })
  assert.deepEqual(refChanges({}, { a: '' }), {})
})

test('insertion d’une clé au curseur', () => {
  assert.deepEqual(insertKey('Lien : ', 7, 7, 'url_music'), { text: 'Lien : {url_music}', caret: 18 })
  assert.deepEqual(insertKey('abc', 1, 2, 'pseudo'), { text: 'a{pseudo}c', caret: 9 })
  assert.deepEqual(insertKey('abc', 99, 99, 'k1'), { text: 'abc{k1}', caret: 7 })
})

test('état d’un commentaire pour une règle', () => {
  assert.deepEqual(keywordState('will_send'), { kind: 'will_send', detail: null })
  assert.deepEqual(keywordState('missing_reference:url_music'), { kind: 'missing_reference', detail: 'url_music' })
  assert.deepEqual(keywordState('failed:Message refusé: 24 h'), { kind: 'failed', detail: 'Message refusé: 24 h' })
  assert.deepEqual(keywordState('nouveau'), { kind: 'unknown', detail: null })
  assert.deepEqual(keywordState(null), { kind: 'unknown', detail: null })
})

test('« Traité MCP » : action et auteur', () => {
  assert.equal(agentActionLabel('private_replied'), 'réponse privée')
  assert.equal(agentActionLabel('skipped'), 'rien à faire')
  assert.equal(agentActionLabel('autre'), null)
  assert.equal(agentActionLabel(null), null)
  assert.equal(agentBy({ by: 'routine' }), 'routine')
  assert.equal(agentBy({ by: 'human' }), null)
  assert.equal(agentBy({ by: null }), null)
  assert.equal(agentBy({ by: 'mcp:12' }), AGENT_BY_ASSISTANT)
})

const rule = (id: number, words: string[], blocks: boolean): RefSlotRule => ({ id, words, blocks })
const slot = (key: string, over: Partial<RefSlot> = {}): RefSlot =>
  ({ key, label: key, kind: 'url', value: null, source: null, rules: [], ...over })
const slots = (over: Partial<RefSlots> = {}): RefSlots =>
  ({ slots: [slot('url_music')], can_edit: true, read_by_rules: true, target: { post_id: 1 }, cited_by_rules: true, ...over })

test('emplacement : valeur, héritée de la principale, posée sur le média, manquante', () => {
  assert.equal(slotState(slot('a', { value: 'https://x.fr', source: 'post' })), 'value')
  assert.equal(slotState(slot('a', { value: 'https://x.fr', source: 'main' })), 'inherited')
  assert.equal(slotState(slot('a', { value: 'https://x.fr', source: 'media' })), 'media')
  assert.equal(slotState(slot('a')), 'missing')
  assert.equal(slotState(slot('a', { value: '  ', source: 'post' })), 'missing')
})

test('effet d’une valeur manquante', () => {
  const sheet = rule(1, ['SHEET'], true), pdf = rule(2, ['PDF', 'partition'], false)
  assert.deepEqual(slotEffect(slot('url_music', { rules: [sheet] })), { kind: 'nothing_sent', words: ['SHEET'] })
  assert.deepEqual(slotEffect(slot('url_music', { rules: [pdf] })), { kind: 'variant_without_key', words: ['PDF', 'partition'] })
  assert.deepEqual(slotEffect(slot('url_music', { rules: [pdf, sheet] })), { kind: 'nothing_sent', words: ['SHEET'] })
  const pdf2 = rule(3, ['partition', 'PDF', 'score'], true)
  assert.deepEqual(slotEffect(slot('url_music', { rules: [pdf, sheet, pdf2] })),
    { kind: 'nothing_sent', words: ['SHEET', 'partition', 'PDF', 'score'] })
  assert.deepEqual(slotEffect(slot('url_music', { rules: [pdf, rule(4, ['PDF'], false)] })),
    { kind: 'variant_without_key', words: ['PDF', 'partition'] })
  assert.equal(slotEffect(slot('url_music')), null)
  assert.equal(slotEffect(slot('url_music', { rules: [sheet], value: 'https://x.fr', source: 'main' })), null)
})

test('tri : citées, puis non citées avec valeur, puis autres ; ordre reçu gardé', () => {
  const r = [rule(1, ['SHEET'], true)]
  const list = [
    slot('vide'), slot('lien_produit', { value: 'https://p.fr', source: 'post' }), slot('url_music', { rules: r }),
    slot('autre', { value: 'x', source: 'media' }), slot('url_2', { rules: r, value: 'https://y.fr', source: 'post' }), slot('vide_2'),
  ]
  const keys = (l: RefSlot[]) => l.map(s => s.key)
  const out = sortSlots(list)
  assert.deepEqual(keys(out.cited), ['url_music', 'url_2'])
  assert.deepEqual(keys(out.withValue), ['lien_produit', 'autre'])
  assert.deepEqual(keys(out.others), ['vide', 'vide_2'])
})

test('bloc : absent si la fonction est fermée ou sans clé', () => {
  assert.equal(showRefsBlock(true, slots()), true)
  assert.equal(showRefsBlock(false, slots()), false)
  assert.equal(showRefsBlock(undefined, slots()), false)
  assert.equal(showRefsBlock(true, slots({ slots: [] })), false)
  assert.equal(showRefsBlock(true, null), false)
})

test('aucune règle ne lit la fiche', () => {
  assert.equal(noRuleReads(slots({ read_by_rules: false, cited_by_rules: true })), true)
  assert.equal(noRuleReads(slots({ read_by_rules: true, cited_by_rules: true })), false)
  assert.equal(noRuleReads(slots({ read_by_rules: false, cited_by_rules: false })), false)
})

test('erreurs de saisie par clé', () => {
  const list = [slot('url_music'), slot('note', { kind: 'text' })]
  assert.deepEqual(slotsErrors(list, { url_music: 'http://x' }), { url_music: 'not_url' })
  assert.deepEqual(slotsErrors(list, { url_music: 'https://x.fr', note: 'x'.repeat(1001) }), { note: 'too_long' })
  assert.deepEqual(slotsErrors(list, { url_music: '', note: '' }), {})
  assert.deepEqual(slotsErrors(list, { inconnue: 'http://x' }), {})
})

test('éléments de l’écriture en lot', () => {
  const before = { url_music: 'https://a.fr', lien: 'https://b.fr', note: 'x' }
  const changes = refChanges(before, { url_music: 'https://c.fr', lien: '', note: 'x' })
  assert.deepEqual(valueItems({ post_id: 7 }, changes), [
    { key: 'url_music', value: 'https://c.fr', post_id: 7 }, { key: 'lien', value: null, post_id: 7 },
  ])
  assert.deepEqual(valueItems({ account: 'instagram:@kiwi', media_id: '179' }, changes), [
    { key: 'url_music', value: 'https://c.fr', account: 'instagram:@kiwi', media_id: '179' },
    { key: 'lien', value: null, account: 'instagram:@kiwi', media_id: '179' },
  ])
  assert.deepEqual(valueItems({ post_id: 7 }, refChanges(before, before)), [])
})

test('valeurs propres à la cible : base des changements', () => {
  const v = 'https://h.fr'
  const inherited = { slots: [slot('url_music', { value: v, source: 'main' })], target: { post_id: 7 } }
  assert.deepEqual(ownValues(inherited), {})
  assert.deepEqual(valueItems({ post_id: 7 }, refChanges(ownValues(inherited), { url_music: '' })), [])
  assert.deepEqual(valueItems({ post_id: 7 }, refChanges(ownValues(inherited), { url_music: v })),
    [{ key: 'url_music', value: v, post_id: 7 }])

  const mediaOnPost = { slots: [slot('url_music', { value: v, source: 'media' })], target: { post_id: 7 } }
  assert.deepEqual(ownValues(mediaOnPost), {})
  assert.deepEqual(valueItems({ post_id: 7 }, refChanges(ownValues(mediaOnPost), { url_music: '' })), [])
  assert.deepEqual(valueItems({ post_id: 7 }, refChanges(ownValues(mediaOnPost), { url_music: v })),
    [{ key: 'url_music', value: v, post_id: 7 }])

  const media = { account: 'instagram:@kiwi', media_id: '179' }
  const mediaOnMedia = { slots: [slot('url_music', { value: v, source: 'media' }), slot('vide')], target: media }
  assert.deepEqual(ownValues(mediaOnMedia), { url_music: v })
  assert.deepEqual(valueItems(media, refChanges(ownValues(mediaOnMedia), { url_music: '', vide: '' })),
    [{ key: 'url_music', value: null, ...media }])

  assert.deepEqual(ownValues({ slots: [slot('a', { value: v, source: 'post' })], target: { post_id: 7 } }), { a: v })
  assert.deepEqual(ownValues({ slots: [slot('a', { value: v, source: 'post' })], target: null }), {})
  assert.deepEqual(ownValues({ slots: [slot('a', { value: '  ', source: 'post' })], target: { post_id: 7 } }), {})
})

test('cible ou requête avec des champs nuls (JSON du serveur) : le mode vient des champs non nuls', () => {
  const v = 'https://h.fr'
  const target = { post_id: null, account: 'instagram:@kiwi', media_id: '179' } as unknown as RefWriteTarget
  assert.deepEqual(ownValues({ slots: [slot('url_music', { value: v, source: 'media' })], target }), { url_music: v })
  assert.deepEqual(valueItems(target, { url_music: null }),
    [{ key: 'url_music', value: null, account: 'instagram:@kiwi', media_id: '179' }])
  const byPost = { post_id: 7, account: null, media_id: null } as unknown as RefWriteTarget
  assert.deepEqual(valueItems(byPost, { url_music: v }), [{ key: 'url_music', value: v, post_id: 7 }])

  assert.equal(refSlotsPath(target as unknown as RefSlotsQuery),
    '/api/cm/references/slots?account=instagram%3A%40kiwi&media_id=179')
  const creation = { post_id: null, accounts: ['instagram:9'], account: null, media_id: null } as unknown as RefSlotsQuery
  assert.equal(refSlotsPath(creation), '/api/cm/references/slots?accounts=instagram%3A9')
  const post = { post_id: 12, account: null, media_id: null, accounts: null, org_id: null } as unknown as RefSlotsQuery
  assert.equal(refSlotsPath(post), '/api/cm/references/slots?post_id=12')
})

test('adresses des emplacements et des valeurs', () => {
  assert.equal(refSlotsPath({ post_id: 12, org_id: null }), '/api/cm/references/slots?post_id=12')
  assert.equal(refSlotsPath({ post_id: 12, org_id: 3 }), '/api/cm/references/slots?post_id=12&org_id=3')
  assert.equal(refSlotsPath({ account: 'instagram:@a b', media_id: '17&9' }),
    '/api/cm/references/slots?account=instagram%3A%40a%20b&media_id=17%269')
  assert.equal(refSlotsPath({ accounts: ['instagram:9', 'tiktok:@x'], org_id: 4 }),
    '/api/cm/references/slots?accounts=instagram%3A9%2Ctiktok%3A%40x&org_id=4')
  assert.equal(refSlotsPath({ accounts: [] }), '/api/cm/references/slots?accounts=')
  assert.equal(REF_VALUES_PATH, '/api/cm/references/values')
})
