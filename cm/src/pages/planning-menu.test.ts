import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { PLANNING_TEXTS, planningActions, type ActionTarget, type Step, type Translate } from '../core/socle/planning-actions.ts'
import { POST_PREVIEW_TEXTS } from '../core/socle/post-preview.ts'
import { APPLY_OTHERS_TEXTS } from '../core/apps/content/composer/apply-others.ts'
import applyOthersEn from '../core/apps/content/composer/i18n.en.ts'
import { execWith, hasMenu, kindMarkOf, menuItemsOf, PLANNING_MENU_UI_TEXTS, rightsOf, targetButtons, viewsTitleOf } from './planning-menu.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs.
const dictDir = new URL('../lib/i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}
for (const k of Object.keys(applyOthersEn)) keys.add(k)
const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const tg = (id: number, platform: string, status: string, account_id = id): ActionTarget =>
  ({ id, platform, account_id, account_name: `Compte ${id}`, status, post_id: 7 })

test('textes du menu (logique commune et interface du site) : tous traduits en anglais', () => {
  const missing = [...PLANNING_TEXTS, ...PLANNING_MENU_UI_TEXTS, ...APPLY_OTHERS_TEXTS].filter(k => !keys.has(k))
  assert.deepEqual(missing, [])
})

test('textes de l’aperçu et du téléchargement de la fiche Publication : chaque clé a son anglais', () => {
  assert.deepEqual(POST_PREVIEW_TEXTS.filter(k => !keys.has(k)), [])
})

test('menuItemsOf : média retiré, « Publier maintenant » grisé avec son motif traduit, les autres actions libres', () => {
  const subject = { postId: 7, kind: 'video', targets: [tg(1, 'tiktok', 'SCHEDULED')], published: [], complete: true, mediaRemoved: true }
  const items = menuItemsOf(planningActions(subject, { canEdit: true }), t)
  assert.equal(items.find(i => i.id === 'publishNow')?.disabled, 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  const image = menuItemsOf(planningActions({ ...subject, kind: 'image' }, { canEdit: true }), t)
  assert.equal(image.find(i => i.id === 'publishNow')?.disabled, 'Média supprimé : recréez la publication pour la réutiliser.')
  assert.deepEqual(items.filter(i => i.disabled).map(i => i.id), ['publishNow'])
})

test('execWith : chaque étape appelle la fonction d\'API existante', async () => {
  const calls: string[] = []
  const rec = (name: string) => async (id: number) => { calls.push(`${name}:${id}`) }
  const exec = execWith({ cancelTarget: rec('cancel'), publishNow: rec('publishNow'), publishedByHand: rec('byHand'), deletePost: rec('delete'),
    holdPost: rec('hold'), removePublished: rec('removePublished'), removeVideo: rec('removeVideo') })
  const steps: Step[] = [{ op: 'cancel', id: 1 }, { op: 'publishNow', id: 2 }, { op: 'publishedByHand', id: 3 },
    { op: 'removePublished', id: 4 }, { op: 'removeVideo', id: 5 }, { op: 'hold', id: 6, targets: [1] }, { op: 'deletePost', id: 7 }]
  for (const s of steps) await exec(s)
  assert.deepEqual(calls, ['cancel:1', 'publishNow:2', 'byHand:3', 'removePublished:4', 'removeVideo:5', 'hold:6', 'delete:7'])
})

test('rightsOf : un compte « viewer » ne donne aucune action ; rôle sans édition : seulement Ouvrir', () => {
  const subject = { postId: 7, kind: 'video', targets: [tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'threads', 'SCHEDULED')], published: [], complete: true }
  const roleOf = (p: string) => (p === 'threads' ? 'viewer' : 'editor')
  const acts = planningActions(subject, rightsOf(true, roleOf))
  assert.deepEqual(acts.map(a => a.id), ['open', 'publishNow', 'markPublished', 'hold', 'remove'])
  assert.ok(acts.every(a => a.targets.every(x => x.platform === 'tiktok')))
  const none = planningActions(subject, rightsOf(false, () => 'admin'))
  assert.deepEqual(none.map(a => a.id), ['open'])
  assert.equal(hasMenu(none), false)
  assert.equal(hasMenu(acts), true)
})

test('menuItemsOf : libellés traduits, plateformes nommées (sauf Ouvrir), Supprimer en rouge', () => {
  const subject = { postId: 7, kind: 'image', targets: [tg(1, 'threads', 'SCHEDULED'), tg(2, 'facebook', 'FAILED')], published: [], complete: true }
  const items = menuItemsOf(planningActions(subject, { canEdit: true }), t)
  assert.deepEqual(items.map(i => [i.id, i.label, i.detail ?? null, i.danger]), [
    ['open', 'Ouvrir', null, false],
    ['publishNow', 'Publier maintenant', 'Threads', false],
    ['markPublished', 'Marquer comme publiée', 'Threads et Facebook', false],
    ['hold', 'Mettre en brouillon', 'Threads', false],
    ['remove', 'Supprimer', 'Threads et Facebook', true],
  ])
})

test('kindMarkOf : marque image / texte / carrousel / story / son, jamais pour une vidéo ni sans nature connue', () => {
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'story' }]), { kind: 'story', badge: 'Story', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'image' }]), { kind: 'image', badge: 'Image', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'carousel', item_count: 4 }]), { kind: 'carousel', badge: 'Carrousel · {n} éléments', n: 4 })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'text' }]), { kind: 'text', badge: 'Texte', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'audio' }]), { kind: 'audio', badge: 'Son', n: null })
  assert.equal(kindMarkOf([{ kind: 'target', post_kind: 'video' }]), null)
  assert.equal(kindMarkOf([{ kind: 'target' }, { kind: 'video' }]), null)
})

test('kindMarkOf : sondage, texte long et fil de posts Threads → leur badge, icône du texte, sans nombre', () => {
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'poll' }]), { kind: 'text', badge: 'Sondage', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'long_text' }]), { kind: 'text', badge: 'Texte long', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'target', post_kind: 'thread', item_count: 3 }]), { kind: 'text', badge: 'Fil de posts', n: null })
  assert.deepEqual(kindMarkOf([{ kind: 'video' }, { kind: 'target', post_kind: 'poll' }]), { kind: 'text', badge: 'Sondage', n: null })
})

test('targetButtons : cible podcast en échec → Relancer, jamais « Publier moi-même » ; un réseau garde les deux', () => {
  assert.deepEqual(targetButtons({ platform: 'podcast', status: 'FAILED', can_retry: true }), { retry: true, byHand: false })
  assert.deepEqual(targetButtons({ platform: 'podcast', status: 'SCHEDULED', can_retry: false }), { retry: false, byHand: false })
  assert.deepEqual(targetButtons({ platform: 'tiktok', status: 'FAILED', can_retry: true }), { retry: true, byHand: true })
  assert.deepEqual(targetButtons({ platform: 'youtube', status: 'PUBLISHED' }), { retry: false, byHand: true })
})

test('viewsTitleOf : écoutes quand les vidéos relevées sont toutes des épisodes, vues sinon', () => {
  assert.equal(viewsTitleOf([{ kind: 'target', platform: 'podcast' }, { kind: 'video', platform: 'podcast' }]), '{n} écoutes')
  assert.equal(viewsTitleOf([{ kind: 'video', platform: 'podcast' }, { kind: 'video', platform: 'youtube' }]), '{n} vues')
  assert.equal(viewsTitleOf([{ kind: 'video', platform: 'tiktok' }]), '{n} vues')
  assert.equal(viewsTitleOf([]), '{n} vues')
})
