// FICHIER COPIÉ depuis shared/cm-core/api-inbox.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels de la boîte de réception : chemins, méthodes et corps EXACTS (transport factice) ; plateformes des messages
// privés, ?platform= seulement hors Instagram, accusé de lecture.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { DM_DEFAULT, DM_PLATFORMS, dmQuery, inboxCalls, isDmPlatform, seenId, type DmMessage } from './api-inbox.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: inboxCalls(t), sent }
}

test('commentaires : compteur, comptes, liste, fil, vidéos, « Lu » en lot, actions, mot-clé', async () => {
  const { api, sent } = fake()
  await api.getUnread()
  await api.getUnread(['messages', 'instagram:9:comments'])
  await api.markMessagesSeen()
  await api.markMessagesSeen(9)
  await api.getInboxAccounts({ org: -3, group: 4 })
  await api.getCommentsPage(null, { status: 'todo', cursor: null })
  await api.getCommentsPage({ org: null, group: null, scope: 'all' }, { q: 'a b', agent: 'todo', flags_open: '1', flags: 'x,y', cursor: 'c1' })
  await api.getCommentThread(-3, 12)
  await api.getInboxVideos(null, 'todo')
  await api.markCommentsRead(null, { ids: [1, 2] })
  await api.markCommentsRead(-3, { media: 'instagram:9:m' }, { flags: 'x', unconfirmed: '1' })
  await api.syncInbox(null)
  await api.commentAction(null, 5, 'ignore')
  await api.commentAction(-3, 5, 'reply', 'Merci')
  await api.getKeyword(null, 'SHEET')
  await api.getRulePeople(-3, 7)
  assert.deepEqual(sent, [
    ['GET', '/api/cm/inbox/unread', undefined],
    ['GET', '/api/cm/inbox/unread?off=messages%2Cinstagram%3A9%3Acomments', undefined],
    ['POST', '/api/cm/inbox/messages/seen', undefined],
    ['POST', '/api/cm/inbox/messages/seen?account_id=9', undefined],
    ['GET', '/api/cm/inbox/accounts?org_id=-3&group_id=4', undefined],
    ['PAGE', '/api/cm/inbox/comments?status=todo&limit=30', undefined],
    ['PAGE', '/api/cm/inbox/comments?scope=all&q=a+b&agent=todo&flags_open=1&flags=x%2Cy&cursor=c1&limit=30', undefined],
    ['GET', '/api/cm/inbox/comments/12/thread?org_id=-3', undefined],
    ['GET', '/api/cm/inbox/videos?agent=todo', undefined],
    ['POST', '/api/cm/inbox/comments/read', '{"ids":[1,2]}'],
    ['POST', '/api/cm/inbox/comments/read?org_id=-3&flags=x&unconfirmed=1', '{"media":"instagram:9:m","flags":"x","unconfirmed":true}'],
    ['POST', '/api/cm/inbox/sync', undefined],
    ['POST', '/api/cm/comments/5/ignore', undefined],
    ['POST', '/api/cm/comments/5/reply?org_id=-3', '{"text":"Merci"}'],
    ['GET', '/api/cm/inbox/keyword?word=SHEET', undefined],
    ['GET', '/api/cm/inbox/keyword?org_id=-3&rule_id=7', undefined],
  ])
})

test('règles de mots-clés et références', async () => {
  const { api, sent } = fake()
  const rule = { words: ['BETA'], messages: ['Hi {pseudo}'], public_replies: [], public_replies_new: [], auto: true, accounts: ['instagram:9'], groups: [] }
  await api.getKeywordRules(null)
  await api.getKeywordTargets(-3)
  await api.createKeywordRule(null, rule)
  await api.updateKeywordRule(-3, 7, { auto: false })
  await api.deleteKeywordRule(null, 7)
  await api.getKeywordSends(null, 7)
  await api.getKeywordPreview(-3, 7)
  await api.getReferences(null)
  await api.createReference(null, { key: 'url_music', kind: 'url' })
  await api.updateReference(-3, 2, { label: 'Partition' })
  await api.deleteReference(null, 2)
  assert.deepEqual(sent, [
    ['GET', '/api/cm/inbox/keyword-rules', undefined],
    ['GET', '/api/cm/inbox/keyword-targets?org_id=-3', undefined],
    ['POST', '/api/cm/inbox/keyword-rules', JSON.stringify(rule)],
    ['PATCH', '/api/cm/inbox/keyword-rules/7?org_id=-3', '{"auto":false}'],
    ['DELETE', '/api/cm/inbox/keyword-rules/7', undefined],
    ['GET', '/api/cm/inbox/keyword-rules/7/sends', undefined],
    ['GET', '/api/cm/inbox/keyword-rules/7/preview?org_id=-3', undefined],
    ['GET', '/api/cm/references', undefined],
    ['POST', '/api/cm/references', '{"key":"url_music","kind":"url"}'],
    ['PATCH', '/api/cm/references/2?org_id=-3', '{"label":"Partition"}'],
    ['DELETE', '/api/cm/references/2', undefined],
  ])
})

test('messages privés : ?platform= seulement hors Instagram (règle du site, l’app l’envoyait toujours)', async () => {
  const { api, sent } = fake()
  await api.getConversations(null, 9)
  await api.getConversations(-3, 9, 'facebook')
  await api.getConversation(null, 9, 'a/b')
  await api.getConversation(null, 9, 'c', 'facebook')
  await api.waitDm(null, 9, 100)
  await api.waitDm(null, 9, 100, 'facebook')
  await api.sendDm(null, 9, 'c', 'r1', 'Salut')
  await api.sendDm(-3, 9, 'c', 'r1', 'Salut', 'facebook')
  assert.deepEqual(sent, [
    ['GET', '/api/cm/inbox/conversations?account_id=9', undefined],
    ['GET', '/api/cm/inbox/conversations?org_id=-3&platform=facebook&account_id=9', undefined],
    ['GET', '/api/cm/inbox/conversations/a%2Fb?account_id=9', undefined],
    ['GET', '/api/cm/inbox/conversations/c?platform=facebook&account_id=9', undefined],
    ['GET', '/api/cm/inbox/wait?account_id=9&since=100', undefined],
    ['GET', '/api/cm/inbox/wait?platform=facebook&account_id=9&since=100', undefined],
    ['POST', '/api/cm/inbox/conversations/c/send?account_id=9', '{"recipient_id":"r1","text":"Salut"}'],
    ['POST', '/api/cm/inbox/conversations/c/send?org_id=-3&platform=facebook&account_id=9', '{"recipient_id":"r1","text":"Salut"}'],
  ])
  assert.deepEqual(dmQuery(DM_DEFAULT), {})
  assert.deepEqual(dmQuery('facebook'), { platform: 'facebook' })
})

test('plateformes à messages privés : registre commun', () => {
  assert.deepEqual(DM_PLATFORMS, ['instagram', 'facebook'])
  assert.equal(isDmPlatform('instagram'), true)
  assert.equal(isDmPlatform('tiktok'), false)
})

test('seenId : « Vu » seulement si le dernier message est le mien et lu', () => {
  const m = (over: Partial<DmMessage>): DmMessage => ({ id: 'm1', text: 'x', at: '2026-12-03T10:00:00+0000', from_me: true, from: null, ...over })
  const at = Date.parse('2026-12-03T10:00:00Z') / 1000
  assert.equal(seenId([m({})], at), 'm1')
  assert.equal(seenId([m({})], at - 2), null)
  assert.equal(seenId([m({ from_me: false })], at), null)
  assert.equal(seenId([m({})], null), null)
  assert.equal(seenId([], at), null)
})
