import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Comment } from '../../../lib/api'
import { agentBadge, applyChanges, byVideo, commentActions, dmName, loadOneByOne, oneByOneStart, personalize } from './logic.ts'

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
  assert.equal(g[1].title, 'V2')
  assert.deepEqual(g[1].platforms, ['youtube'])
})

test('applyChanges remplace, retire et filtre « À traiter »', () => {
  const items = [cm({ id: 1 }), cm({ id: 2 }), cm({ id: 3 })]
  const out = applyChanges(items, { 1: null, 2: cm({ id: 2, status: 'replied' }) }, 'todo')
  assert.deepEqual(out.map(c => c.id), [3])
  assert.equal(applyChanges(items, { 2: cm({ id: 2, status: 'replied' }) }, 'all').length, 3)
})

test('commentActions : une action principale, le reste dans le menu', () => {
  const ig = commentActions(cm({}), false)
  assert.equal(ig.main?.id, 'reply')
  assert.ok(ig.more.some(a => a.id === 'private'))
  assert.ok(ig.more.some(a => a.id === 'hide'))
  const tt = commentActions(cm({ platform: 'tiktok', video_url: 'https://t' }), false)
  assert.equal(tt.main?.id, 'tiktok')
  assert.ok(!tt.more.some(a => a.id === 'hide'))
  const kw = commentActions(cm({ dm_url: 'https://ig.me/m/bob' }), true)
  assert.equal(kw.main?.id, 'private')
  assert.ok(kw.more.some(a => a.id === 'dm'))
  assert.equal(kw.more.find(a => a.id === 'done')?.label, 'Marquer comme contacté')
  const done = commentActions(cm({ status: 'replied', platform: 'youtube' }), false)
  assert.equal(done.main, null)
  assert.ok(done.more.some(a => a.id === 'reopen'))
})

test('commentaires Threads et Facebook : répondre ; réponse privée sur Facebook seulement', () => {
  const th = commentActions(cm({ platform: 'threads' }), false)
  assert.equal(th.main?.id, 'reply')
  assert.ok(!th.more.some(a => a.id === 'private'))
  assert.ok(th.more.some(a => a.id === 'hide'))
  const fb = commentActions(cm({ platform: 'facebook' }), false)
  assert.ok(fb.more.some(a => a.id === 'private'))
  assert.ok(!commentActions(cm({ platform: 'facebook', can_private_reply: false }), false).more.some(a => a.id === 'private'))
})

test('dmName : @pseudo sur Instagram, nom affiché sur Messenger', () => {
  assert.equal(dmName('bob', 'instagram'), '@bob')
  assert.equal(dmName('@bob', 'instagram'), '@bob')
  assert.equal(dmName('Marie Curie', 'facebook'), 'Marie Curie')
  assert.equal(dmName(null, 'facebook'), '')
})

test('personalize remplace {pseudo}', () => {
  assert.equal(personalize('Hello {pseudo}!', 'bob'), 'Hello @bob!')
  assert.equal(personalize('Hello {pseudo}!', null), 'Hello !')
})

test('agentBadge : « Traité MCP » lu dans agent, indépendant du statut', () => {
  assert.equal(agentBadge(cm({})), null)
  assert.equal(agentBadge(cm({ agent: null })), null)
  assert.deepEqual(agentBadge(cm({ status: 'new', agent: { processed_at: '2026-12-02T10:00:00Z', by: 'claude-cloud', action: 'skipped', note: 'déjà vu' } })),
    { action: 'rien à faire', by: 'claude-cloud', note: 'déjà vu', at: '2026-12-02T10:00:00Z' })
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: null, action: 'private_replied' } }))?.action, 'réponse privée')
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: null, action: 'nouvelle' } }))?.action, null)
  // Agent-done posé depuis le site ou l'app (cookie) : by = « human », pas de nom de client affiché.
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: 'human', action: 'skipped' } }))?.by, null)
  // Assistant du MCP utilisateur : son identifiant `mcp:<personne>` n'est jamais affiché.
  assert.equal(agentBadge(cm({ agent: { processed_at: 'x', by: 'mcp:12', action: 'replied' } }))?.by, 'Assistant IA')
})

test('commentActions : une référence sans valeur bloque réponse privée et copie (mot-clé)', () => {
  const ok = commentActions(cm({ can_private_reply: true }), true)
  assert.equal(ok.main?.id, 'private')
  const blocked = commentActions(cm({ can_private_reply: true, missing_refs: ['url_music'] }), true)
  assert.notEqual(blocked.main?.id, 'private')
  assert.ok(![blocked.main, ...blocked.more].some(a => a && (a.id === 'private' || a.id === 'copy')))
  // Hors mode mot-clé, missing_refs n'a pas d'effet.
  assert.equal(commentActions(cm({ can_private_reply: true, missing_refs: ['url_music'] }), false).more.some(a => a.id === 'private'), true)
  // message: null sans référence manquante (trop long une fois rempli, serveur récent) : bloqué aussi.
  const tooLong = commentActions(cm({ can_private_reply: true, message: null, missing_refs: [] }), true)
  assert.ok(![tooLong.main, ...tooLong.more].some(a => a && (a.id === 'private' || a.id === 'copy')))
  // message absent (serveur plus ancien) : repli sur le modèle, rien n'est bloqué.
  assert.equal(commentActions(cm({ can_private_reply: true }), true).more.some(a => a.id === 'copy'), true)
  assert.equal(commentActions(cm({ can_private_reply: true, message: 'Bonjour' }), true).main?.id, 'private')
})


test('loadOneByOne lit vidéo après vidéo, page après page, et saute les traités', async () => {
  const pages: Record<string, { items: Comment[]; next: string | null }> = {
    'a:': { items: [cm({ id: 1 }), cm({ id: 2, status: 'replied' })], next: 'c2' },
    'a:c2': { items: [cm({ id: 3, pending: 'reply' })], next: null },
    'b:': { items: [cm({ id: 4 }), cm({ id: 5 })], next: null },
  }
  const asked: string[] = []
  const page = async (media: string, cursor: string | null) => { asked.push(`${media}:${cursor || ''}`); return pages[`${media}:${cursor || ''}`] }
  const src = oneByOneStart(2)
  assert.deepEqual((await loadOneByOne(src, ['a', 'b'], page)).map(c => c.id), [1])
  assert.equal(src.done, false)
  assert.deepEqual((await loadOneByOne(src, ['a', 'b'], page)).map(c => c.id), [4, 5])
  assert.equal(src.done, true)
  assert.deepEqual(await loadOneByOne(src, ['a', 'b'], page), [])
  assert.deepEqual(asked, ['a:', 'a:c2', 'b:'])
})

test('loadOneByOne sans vidéo : fini tout de suite', async () => {
  const src = oneByOneStart(0)
  assert.equal(src.done, true)
  assert.deepEqual(await loadOneByOne(src, [], async () => { throw new Error('jamais') }), [])
})
