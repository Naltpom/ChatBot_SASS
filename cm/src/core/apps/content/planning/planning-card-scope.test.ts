// FICHIER COPIÉ depuis shared/cm-core/apps/content/planning/planning-card-scope.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Menu des cartes du planning : les actions portent sur la CARTE (pas toute la publication), la suppression n'a
// lieu que si la personne voit toute la publication, DELETE ne vise que les cibles confirmées ; chiffres montrés
// et nature d'une vidéo relevée. Complète planning-actions.test.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  confirmationOf, fetchedKind, mediaPreview, planningActions, refreshAction, resultMessage, runSteps, shownMetrics, stepsOf,
  subjectFromItems, withPost, type ActionTarget, type Translate,
} from '../../../socle/planning-actions.ts'

const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const editor = { canEdit: true }
const tg = (id: number, platform: string, status: string, post_id = 123, account_id = id): ActionTarget =>
  ({ id, platform, account_id, account_name: `Compte ${id}`, status, post_id })
const item = (x: ActionTarget, group = 'p123') => ({ kind: 'target' as const, ...x, group })
const remove = (s: ReturnType<typeof withPost>) => {
  const action = planningActions(s, editor).find(a => a.id === 'remove')
  assert.ok(action)
  return action
}

test('carte d’un jour : les actions ne touchent que ses cibles, le reste de la publication est nommé à part', () => {
  // Lundi : TikTok ; la même publication part sur Instagram mercredi (autre carte).
  const monday = subjectFromItems([item(tg(1, 'tiktok', 'SCHEDULED'))], 'p123')
  const fresh = withPost(monday, { id: 123, kind: 'video', targets: [tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'instagram', 'SCHEDULED')] })
  assert.deepEqual(fresh.targets.map(x => x.id), [1])
  assert.deepEqual(fresh.elsewhere?.map(x => x.id), [2])
  assert.equal(fresh.complete, false)
  const publishNow = planningActions(monday, editor).find(a => a.id === 'publishNow')
  assert.ok(publishNow)
  const now = refreshAction(publishNow, fresh, editor)
  assert.ok(now)
  assert.equal(confirmationOf(now, fresh, t)?.message, 'La vidéo part tout de suite sur TikTok. Impossible de l’annuler ensuite.')
  assert.deepEqual(stepsOf(now, fresh.postId).map(s => `${s.op}:${s.id}`), ['publishNow:1'])
  const rm = remove(fresh)
  assert.equal(rm.deletesPost, false)
  assert.equal(confirmationOf(rm, fresh, t)?.message,
    'La vidéo ne partira pas sur TikTok. Le reste de la publication, sur Instagram, ne change pas.')
  assert.deepEqual(stepsOf(rm, fresh.postId).map(s => `${s.op}:${s.id}`), ['cancel:1'])
})

test('carte d’un Reel d’essai seul : la variante, jamais la publication principale', () => {
  const card = subjectFromItems([item(tg(9, 'instagram', 'SCHEDULED', 456))], 'p123')
  assert.equal(card.postId, 456)
  const fresh = withPost(card, { id: 456, targets: [tg(9, 'instagram', 'SCHEDULED', 456)] })
  const rm = remove(fresh)
  assert.deepEqual(rm.targets.map(x => x.id), [9])
  assert.deepEqual(stepsOf(rm, fresh.postId).map(s => `${s.op}:${s.id}`), ['cancel:9', 'deletePost:456'])
  // Carte avec la publication principale et sa variante : la principale.
  assert.equal(subjectFromItems([item(tg(9, 'instagram', 'SCHEDULED', 456)), item(tg(1, 'tiktok', 'SCHEDULED'))], 'p123').postId, 123)
})

test('cibles cachées (tiroir partagé) : jamais de suppression, la confirmation le dit', () => {
  const card = subjectFromItems([item(tg(1, 'tiktok', 'SCHEDULED'))], 'p123')
  const fresh = withPost(card, { id: 123, targets: [tg(1, 'tiktok', 'SCHEDULED')], hidden_targets: 1 })
  assert.equal(fresh.complete, false)
  const rm = remove(fresh)
  assert.equal(rm.deletesPost, false)
  assert.equal(confirmationOf(rm, fresh, t)?.message,
    'La vidéo ne partira pas sur TikTok. Elle vise aussi des comptes que vous ne gérez pas : rien n’y change.')
  assert.deepEqual(stepsOf(rm, fresh.postId).map(s => s.op), ['cancel'])
  // Tout visible et sur la carte : suppression, DELETE avec les seules cibles confirmées.
  const all = withPost(card, { id: 123, targets: [tg(1, 'tiktok', 'SCHEDULED')], hidden_targets: 0 })
  const steps = stepsOf(remove(all), all.postId)
  assert.deepEqual(steps.at(-1), { op: 'deletePost', id: 123, targets: [1] })
})

test('cible publiée montrée comme vidéo relevée : sur la carte (déjà en ligne), pas « ailleurs »', () => {
  const card = subjectFromItems([item(tg(1, 'tiktok', 'SCHEDULED')), { kind: 'video', id: 50, platform: 'youtube', account_id: 2, group: 'p123' }], 'p123')
  const fresh = withPost(card, { id: 123, targets: [tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'youtube', 'PUBLISHED', 123, 2)] })
  assert.deepEqual(fresh.elsewhere, [])
  assert.equal(confirmationOf(remove(fresh), fresh, t)?.message,
    'La vidéo ne partira pas sur TikTok. Elle disparaît du planning et des statistiques, pour de bon. '
    + 'Elle reste en ligne sur YouTube : rien n’y est supprimé.')
  // La vidéo relevée est retirée par sa cible (DELETE /targets/{id}/published), pas deux fois.
  assert.deepEqual(stepsOf(remove(fresh), fresh.postId).map(s => `${s.op}:${s.id}`), ['cancel:1', 'removePublished:2', 'deletePost:123'])
})

test('DELETE : le serveur dit si plus rien n’est à venir ; sinon pas de « publication supprimée »', async () => {
  const card = subjectFromItems([item(tg(1, 'tiktok', 'SCHEDULED'))], 'p123')
  const fresh = withPost(card, { id: 123, targets: [tg(1, 'tiktok', 'SCHEDULED')] })
  const rm = remove(fresh)
  const steps = stepsOf(rm, fresh.postId)
  const kept = await runSteps(steps, async s => (s.op === 'deletePost' ? { ok: true, deleted: false } : {}))
  assert.equal(kept.postDeleted, false)
  assert.deepEqual(resultMessage(rm, kept, t), { kind: 'ok', text: 'Plus rien ne partira sur TikTok.' })
  const gone = await runSteps(steps, async s => (s.op === 'deletePost' ? { ok: true, deleted: true } : {}))
  assert.deepEqual(resultMessage(rm, gone, t), { kind: 'ok', text: 'Publication supprimée du planning.' })
})

test('chiffres montrés : vues et j’aime toujours, le reste seulement s’il est relevé, jamais ce qui n’existe pas', () => {
  const none = { views: null, likes: null, comments: null, shares: null, saves: null }
  assert.deepEqual(shownMetrics('instagram', none).map(m => m.metric), ['views', 'likes'])
  assert.deepEqual(shownMetrics('instagram', { ...none, views: 5, shares: 2 }).map(m => [m.metric, m.value]), [['views', 5], ['likes', null], ['shares', 2]])
  assert.deepEqual(shownMetrics('facebook', { views: 1, likes: 2, comments: 3, shares: 4, saves: 5 }).map(m => m.metric), ['views', 'likes', 'comments'])
  assert.deepEqual(shownMetrics('facebook', { views: 1 }, ['followers', 'views', 'likes', 'comments']).map(m => m.metric), ['views', 'likes'])
})

test('vidéo relevée hors Chapote (Facebook, Threads) : une vidéo si miniature ou durée, jamais une image', () => {
  const fb = { thumbnail_url: 'https://cdn/fb.jpg', duration_sec: 12 }
  assert.equal(fetchedKind(fb), 'video')
  assert.equal(fetchedKind({ thumbnail_url: null, duration_sec: 8 }), 'video')
  assert.equal(fetchedKind({ thumbnail_url: null, duration_sec: null }), null)
  assert.equal(fetchedKind(undefined), null)
  assert.deepEqual(mediaPreview({ kind: fetchedKind(fb), platform: 'facebook', thumb: fb.thumbnail_url }), { look: 'video', badge: null, excerpt: null, playable: true })
  // Fil Threads relevé sans miniature (texte, image) : début du texte, pas d'icône vidéo.
  assert.equal(mediaPreview({ kind: fetchedKind({ thumbnail_url: null }), platform: 'threads', text: 'Un fil' }).look, 'text')
})
