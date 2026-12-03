// FICHIER COPIÉ depuis shared/cm-core/comments.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Logique des commentaires (site et app) : regroupement par vidéo, carte après action (keepListFields, déplacé de
// cm/src/components/comment-merge.test.ts), message personnalisé, statut traité, ce qu'une carte permet,
// « Traité MCP », règles de mots-clés (tests repris de mobile/src/features/insights/logic.test.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Comment } from './api-inbox.ts'
import {
  agentBadge, applyChanges, byVideo, cleanVariants, commentRules, keepListFields, KEYWORD_MAX_WORDS, KEYWORD_MESSAGE_MAX, KEYWORD_PUBLIC_MAX,
  parseWords, personalize, ruleName, ruleWebOnly, STATUS_LABEL, statusDone, type MergeableComment,
} from './comments.ts'

const cm = (o: Partial<Comment>): Comment => ({
  id: 1, platform: 'instagram', account_id: 1, account_name: 'a', media_id: 'm1', video_title: 'V1', video_url: null,
  external_id: 'x', parent_id: null, author: 'bob', text: 'hi', like_count: 0, published_at: null, status: 'new',
  reply_text: null, replied_at: null, private_replied_at: null, pending: null, error: null, profile_url: null, dm_url: null, ...o,
})

test('byVideo groupe par vidéo en gardant l’ordre', () => {
  const g = byVideo([cm({ id: 1 }), cm({ id: 2, media_id: 'm2', video_title: 'V2', platform: 'youtube' }), cm({ id: 3, status: 'replied' })])
  assert.equal(g.length, 2)
  assert.deepEqual(g[0].items.map(c => c.id), [1, 3])
  assert.equal(g[0].fresh, 1)
  assert.equal(g[0].key, 'instagram:1:m1')
  assert.equal(g[1].title, 'V2')
  assert.deepEqual(g[1].platforms, ['youtube'])
  assert.equal(byVideo([cm({ media_id: null })])[0].key, 'instagram:1:?')
})

test('applyChanges remplace, retire et filtre « À traiter »', () => {
  const items = [cm({ id: 1 }), cm({ id: 2 }), cm({ id: 3 })]
  const out = applyChanges(items, { 1: null, 2: cm({ id: 2, status: 'replied' }) }, 'todo')
  assert.deepEqual(out.map(c => c.id), [3])
  assert.equal(applyChanges(items, { 2: cm({ id: 2, status: 'replied' }) }, 'all').length, 3)
  // Fiche vidéo du site : pas de filtre, seulement les cartes changées ou retirées.
  assert.deepEqual(applyChanges(items, { 1: null }, '').map(c => c.id), [2, 3])
})

test('personalize remplace {pseudo}', () => {
  assert.equal(personalize('Hello {pseudo}!', 'bob'), 'Hello @bob!')
  assert.equal(personalize('Hello {pseudo}!', null), 'Hello !')
})

test('statut traité : « Traité » pour ignored (« Lu » sur le site), rien pendant un envoi de la routine', () => {
  assert.equal(STATUS_LABEL.ignored, 'Traité')
  assert.equal(statusDone(cm({ status: 'ignored' })), 'Traité')
  assert.equal(statusDone(cm({ status: 'ignored' }), 'Lu'), 'Lu')
  assert.equal(statusDone(cm({ status: 'replied' }), 'Lu'), 'Répondu')
  assert.equal(statusDone(cm({ status: 'ignored', pending: 'reply' }), 'Lu'), null)
  assert.equal(statusDone(cm({ status: 'replied' })), 'Répondu')
  assert.equal(statusDone(cm({ status: 'new' })), null)
  assert.equal(statusDone(cm({ status: 'replied', pending: 'reply' })), null)
})

test('commentRules : références manquantes, message trop long, réponse privée, lisible, répondre dans l’app', () => {
  const ig = commentRules(cm({}), false)
  assert.deepEqual(ig, { blocked: false, tooLong: false, canPrivate: true, readable: true, replyInApp: false })
  // Le serveur l'emporte ; réponse privée déjà faite ou « contacté » : plus possible.
  assert.equal(commentRules(cm({ can_private_reply: false }), false).canPrivate, false)
  assert.equal(commentRules(cm({ private_replied_at: 'x' }), false).canPrivate, false)
  assert.equal(commentRules(cm({ status: 'contacted', can_private_reply: true }), false).canPrivate, false)
  assert.equal(commentRules(cm({ platform: 'youtube' }), false).canPrivate, false)
  // Mode « À contacter » : une référence sans valeur bloque ; message null sans référence manquante = trop long.
  assert.deepEqual(commentRules(cm({ missing_refs: ['url_music'], message: null }), true), { blocked: true, tooLong: false, canPrivate: true, readable: true, replyInApp: false })
  assert.equal(commentRules(cm({ message: null, missing_refs: [] }), true).tooLong, true)
  assert.equal(commentRules(cm({}), true).tooLong, false)          // message absent : serveur plus ancien, le modèle
  assert.equal(commentRules(cm({ missing_refs: ['url_music'], message: null }), false).blocked, false)
  // TikTok : pas de commentaires par l'API, répondre dans l'app par le lien de la vidéo.
  assert.deepEqual(commentRules(cm({ platform: 'tiktok', video_url: 'https://t' }), false),
    { blocked: false, tooLong: false, canPrivate: false, readable: false, replyInApp: true })
  assert.equal(commentRules(cm({ platform: 'tiktok' }), false).replyInApp, false)
})

test('agentBadge : « Traité MCP » lu dans agent, indépendant du statut', () => {
  assert.equal(agentBadge(cm({})), null)
  assert.equal(agentBadge(cm({ agent: null })), null)
  assert.deepEqual(agentBadge(cm({ status: 'new', agent: { processed_at: '2026-12-02T10:00:00Z', by: 'claude-cloud', action: 'skipped', note: 'déjà vu' } })),
    { action: 'rien à faire', by: 'claude-cloud', note: 'déjà vu', at: '2026-12-02T10:00:00Z' })
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: null, action: 'private_replied' } }))!.action, 'réponse privée')
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: null, action: 'nouvelle' } }))!.action, null)
  // Agent-done posé depuis le site ou l'app (cookie) : by = « human », pas de nom de client affiché.
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: 'human', action: 'skipped' } }))!.by, null)
})

test('règles de mots-clés : mots, variantes, limites, nom, lecture seule dans l’app', () => {
  assert.deepEqual(parseWords(' BETA, SHEET ;pdf\n\n,'), ['BETA', 'SHEET', 'pdf'])
  assert.deepEqual(cleanVariants(['  Hi {pseudo} ', '', '   ']), ['Hi {pseudo}'])
  assert.deepEqual([KEYWORD_MAX_WORDS, KEYWORD_MESSAGE_MAX, KEYWORD_PUBLIC_MAX], [80, 1000, 300])
  assert.equal(ruleName({ words: [], flags: ['demande_partition'] }), '#demande_partition')
  assert.equal(ruleName({ words: ['SHEET', 'PDF'], flags: ['x'] }), 'SHEET, PDF')
  // Le site nomme les étiquettes par leur libellé (catalogue).
  assert.equal(ruleName({ words: [], flags: ['a', 'b'] }, k => k.toUpperCase()), 'A, B')
  assert.equal(ruleWebOnly({ words: ['BETA'] }), false)
  assert.equal(ruleWebOnly({ words: ['BETA'], match: 'word', flags: [], per_post: false }), false)
  assert.equal(ruleWebOnly({ words: [], flags: ['demande_partition'] }), true)
  assert.equal(ruleWebOnly({ words: ['SHEET'], per_post: true }), true)
  assert.equal(ruleWebOnly({ words: ['SHEET'], match: 'exact' }), true)
  assert.equal(ruleWebOnly({ words: [] }), true)
})

const base: MergeableComment = { status: 'new', private_replied_at: null, reply_mode: null }
test('keepListFields : message rendu et références manquantes de « À contacter » gardés après un changement d’étiquettes', () => {
  const prev = { ...base, message: 'Hi nathan, here: https://music.chapote.fr/x', missing_refs: [] }
  const next = { ...base, reply_mode: null }
  const out = keepListFields(prev, next)
  assert.equal(out.message, 'Hi nathan, here: https://music.chapote.fr/x')
  assert.deepEqual(out.missing_refs, [])
  const blocked = keepListFields({ ...base, message: null, missing_refs: ['url_music'] }, { ...base })
  assert.equal(blocked.message, null)
  assert.deepEqual(blocked.missing_refs, ['url_music'])
})

test('keepListFields : la réponse du serveur l’emporte quand elle porte le champ', () => {
  const out = keepListFields({ ...base, message: 'ancien', video_refs: { url_music: 'a' } }, { ...base, message: 'nouveau', video_refs: {} })
  assert.equal(out.message, 'nouveau')
  assert.deepEqual(out.video_refs, {})
})

test('keepListFields : état du mot-clé et références de la publication gardés si le commentaire n’a pas changé', () => {
  const prev = { ...base, keyword: { rule_id: 3, state: 'will_send' }, video_refs: { url_music: 'https://x' } }
  const out = keepListFields(prev, { ...base })
  assert.deepEqual(out.keyword, { rule_id: 3, state: 'will_send' })
  assert.deepEqual(out.video_refs, { url_music: 'https://x' })
})

test('keepListFields : état du mot-clé abandonné (périmé) après une réponse privée, un statut ou un mode de réponse changés', () => {
  const prev = { ...base, keyword: { rule_id: 3, state: 'will_send' }, video_refs: { url_music: 'https://x' } }
  assert.equal(keepListFields(prev, { ...base, private_replied_at: '2026-12-02T10:00:00Z' }).keyword, undefined)
  assert.equal(keepListFields(prev, { ...base, status: 'contacted' }).keyword, undefined)
  assert.equal(keepListFields(prev, { ...base, reply_mode: 'never' }).keyword, undefined)
  // Les références de la publication, elles, ne dépendent pas du commentaire.
  assert.deepEqual(keepListFields(prev, { ...base, status: 'contacted' }).video_refs, { url_music: 'https://x' })
})
