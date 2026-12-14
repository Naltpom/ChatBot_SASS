// FICHIER COPIÉ depuis shared/cm-core/socle/planning-actions.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  PLANNING_TEXTS, cardMetrics, metricWord, confirmationOf, listNames, mediaPreview, namesOf, planningActions, refreshAction, resultMessage,
  runSteps, shownMetrics, stepsOf, subjectFromItems, textExcerpt, withPost, type ActionTarget, type PlanningSubject, type Step, type Translate,
} from './planning-actions.ts'

// t de test : remplace {nom} comme le t des projets (le français est la langue source).
const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const defined = <T>(x: T | null | undefined): T => { assert.ok(x); return x }
const tg = (id: number, platform: string, status: string, extra: Partial<ActionTarget> = {}): ActionTarget =>
  ({ id, platform, account_id: id, account_name: `Compte ${id}`, status, post_id: 7, ...extra })
const subject = (targets: ActionTarget[], extra: Partial<PlanningSubject> = {}): PlanningSubject =>
  ({ postId: 7, kind: 'video', targets, published: [], complete: true, ...extra })
const editor = { canEdit: true }
const ids = (s: PlanningSubject, r = editor) => planningActions(s, r).map(a => a.id)

test('menu : ordre fixe, actions selon l\'état des cibles', () => {
  assert.deepEqual(ids(subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'instagram', 'SCHEDULED')])), ['open', 'publishNow', 'markPublished', 'hold', 'remove'])
  // Échec : pas de « Publier maintenant » (c'est « Réessayer » dans la fiche), mais notable et retirable.
  assert.deepEqual(ids(subject([tg(1, 'tiktok', 'FAILED')])), ['open', 'markPublished', 'remove'])
  // Brouillon TikTok : notable à la main (published-by-hand accepte INBOX) et retirable.
  assert.deepEqual(ids(subject([tg(1, 'tiktok', 'INBOX')])), ['open', 'markPublished', 'remove'])
  // Tout est parti : supprimable quand même (ce qui est en ligne) ; un envoi en cours seul : seulement ouvrir.
  assert.deepEqual(ids(subject([tg(1, 'tiktok', 'PUBLISHED'), tg(2, 'youtube', 'PUBLISHING')])), ['open', 'remove'])
  assert.deepEqual(ids(subject([tg(2, 'youtube', 'PUBLISHING')])), ['open'])
  // En attente de la routine du téléphone : annulable seulement.
  assert.deepEqual(ids(subject([tg(1, 'instagram', 'AWAITING_ROUTINE')])), ['open', 'remove'])
  // Vidéo publiée ailleurs (pas de publication Chapote) : supprimable si on connaît son id.
  assert.deepEqual(ids({ postId: null, targets: [], published: [{ platform: 'tiktok', account_id: 1 }] }), ['open'])
  assert.deepEqual(ids({ postId: null, targets: [], published: [{ platform: 'tiktok', account_id: 1, id: 40 }] }), ['open', 'remove'])
  assert.deepEqual(ids({ postId: null, targets: [], published: [{ platform: 'tiktok', account_id: 1, id: 40 }] }, { canEdit: false }), ['open'])
  assert.deepEqual(planningActions(subject([tg(1, 'tiktok', 'SCHEDULED')]), editor, { openable: false }).map(a => a.id), ['publishNow', 'markPublished', 'hold', 'remove'])
  // Annulées ignorées.
  assert.deepEqual(ids(subject([tg(1, 'tiktok', 'CANCELLED')])), ['open'])
})

test('menu : une cible podcast ne se marque jamais publiée à la main, le reste de la carte si', () => {
  assert.deepEqual(ids(subject([tg(1, 'podcast', 'SCHEDULED')])), ['open', 'publishNow', 'hold', 'remove'])
  assert.deepEqual(ids(subject([tg(1, 'podcast', 'FAILED')])), ['open', 'remove'])
  const mixed = planningActions(subject([tg(1, 'podcast', 'SCHEDULED'), tg(2, 'tiktok', 'SCHEDULED')]), editor)
  assert.deepEqual(mixed.find(a => a.id === 'markPublished')?.targets.map(x => x.platform), ['tiktok'])
})

test('droits : rôle « viewer » → seulement ouvrir ; compte en lecture seule → ses cibles exclues', () => {
  const s = subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'instagram', 'SCHEDULED')])
  assert.deepEqual(ids(s, { canEdit: false }), ['open'])
  const r = { canEdit: true, canEditAccount: (p: string) => p !== 'instagram' }
  const acts = planningActions(s, r)
  assert.deepEqual(acts.find(a => a.id === 'publishNow')?.targets.map(x => x.id), [1])
  const rm = defined(acts.find(a => a.id === 'remove'))
  assert.equal(rm.deletesPost, false)                     // la cible Instagram reste : pas de suppression
  assert.match(defined(confirmationOf(rm, s, t)).message, /Rien ne change sur Instagram/)
  assert.deepEqual(ids(subject([tg(2, 'instagram', 'SCHEDULED')]), r), ['open'])
})

test('supprimer : supprime la publication seulement si plus rien n\'en reste (rien en cours) et si elle est complète', () => {
  const rm = (s: PlanningSubject) => defined(planningActions(s, editor).find(a => a.id === 'remove'))
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'threads', 'FAILED')])).deletesPost, true)
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'youtube', 'PUBLISHED')])).deletesPost, true)
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'youtube', 'PUBLISHED')]), ).targets.map(x => x.id).join(), '1,2')
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'youtube', 'DISPATCHING')])).deletesPost, false)
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED')], { published: [{ platform: 'youtube', account_id: 3 }] })).deletesPost, false)
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED')], { published: [{ platform: 'youtube', account_id: 3, id: 8 }] })).deletesPost, true)
  assert.equal(rm(subject([tg(1, 'tiktok', 'SCHEDULED')], { complete: false })).deletesPost, false)   // carte du planning : pas sûr
})

test('confirmations : phrases et plateformes nommées (exemple du propriétaire)', () => {
  const s = subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'instagram', 'SCHEDULED'), tg(3, 'youtube', 'PUBLISHED')])
  const [, now, hand, , rm] = planningActions(s, editor)
  assert.deepEqual(confirmationOf(rm, s, t), {
    title: 'Supprimer du planning ?',
    message: 'La vidéo ne partira pas sur TikTok et Instagram. Elle disparaît du planning et des statistiques, pour de bon. '
      + 'Elle reste en ligne sur YouTube : rien n’y est supprimé.',
    confirmLabel: 'Supprimer du planning', cancelLabel: 'Garder', danger: true,
  })
  // À venir seulement : confirmation simple.
  const up = subject([tg(1, 'tiktok', 'SCHEDULED')])
  assert.deepEqual(confirmationOf(defined(planningActions(up, editor).find(a => a.id === 'remove')), up, t), {
    title: 'Supprimer du planning ?', message: 'La vidéo ne partira pas sur TikTok. Rien n’est encore publié : la publication est supprimée.',
    confirmLabel: 'Supprimer', cancelLabel: 'Garder', danger: true,
  })
  // Déjà passée : retirée du calendrier seulement, rien n'est supprimé chez les plateformes.
  const past = subject([tg(1, 'tiktok', 'PUBLISHED'), tg(2, 'instagram', 'PUBLISHED'), tg(3, 'threads', 'PUBLISHED')])
  assert.equal(confirmationOf(defined(planningActions(past, editor).find(a => a.id === 'remove')), past, t)?.message,
    'Elle disparaît du planning et des statistiques, pour de bon. Elle reste en ligne sur TikTok, Instagram et Threads : '
    + 'rien n’y est supprimé.')
  assert.equal(confirmationOf(now, s, t)?.message, 'La vidéo part tout de suite sur TikTok et Instagram. Impossible de l’annuler ensuite.')
  assert.equal(confirmationOf(hand, s, t)?.message, 'À faire seulement si vous avez déjà publié vous-même sur TikTok et Instagram. '
    + 'La publication programmée sur TikTok et Instagram est retirée : rien ne partira en double. Vous pourrez ajouter le lien dans la fiche.')
  assert.equal(confirmationOf(planningActions(s, editor)[0], s, t), null)          // Ouvrir : sans confirmation
  // Nature : image, texte, carrousel ; brouillon TikTok ; envoi en cours ; suppression.
  const img = subject([tg(4, 'threads', 'SCHEDULED'), tg(5, 'facebook', 'SCHEDULED'), tg(6, 'instagram', 'PUBLISHING')], { kind: 'image' })
  const rmImg = defined(planningActions(img, editor).find(a => a.id === 'remove'))
  assert.equal(confirmationOf(rmImg, img, t)?.message, 'L’image ne partira pas sur Threads et Facebook. L’envoi déjà commencé sur Instagram continue.')
  const txt = subject([tg(4, 'threads', 'SCHEDULED'), tg(7, 'tiktok', 'INBOX')], { kind: 'text' })
  const rmTxt = defined(planningActions(txt, editor).find(a => a.id === 'remove'))
  assert.equal(confirmationOf(rmTxt, txt, t)?.message,
    'Le texte ne partira pas sur Threads. Le brouillon reste dans l’app TikTok : supprimez-le vous-même. Rien n’est encore publié : la publication est supprimée.')
  const car = subject([tg(4, 'threads', 'SCHEDULED')], { kind: 'carousel' })
  assert.match(defined(confirmationOf(planningActions(car, editor)[1], car, t)).message, /^Le carrousel part tout de suite sur Threads\./)
  const unknown = subject([tg(4, 'threads', 'SCHEDULED')], { kind: null })
  assert.match(defined(confirmationOf(planningActions(unknown, editor)[1], unknown, t)).message, /^La publication part/)
})

test('noms : registre, ordre du registre, deux comptes d\'une même plateforme', () => {
  assert.deepEqual(namesOf([{ platform: 'facebook' }, { platform: 'tiktok' }]), ['TikTok', 'Facebook'])
  assert.deepEqual(namesOf([{ platform: 'tiktok', account_name: 'A' }, { platform: 'tiktok', account_name: 'B' }]), ['TikTok (A)', 'TikTok (B)'])
  assert.equal(listNames(['TikTok', 'YouTube', 'Instagram'], t), 'TikTok, YouTube et Instagram')
  assert.equal(listNames(['TikTok'], t), 'TikTok')
  assert.equal(listNames([], t), '')
})

test('carte du planning → publication relue (Reels d\'essai : les variantes restent, sujet incomplet)', () => {
  const items = [
    { kind: 'target' as const, id: 1, platform: 'tiktok', account_id: 1, status: 'SCHEDULED', post_id: 7, group: 'p7' },
    { kind: 'video' as const, id: 50, platform: 'youtube', account_id: 2, group: 'p7' },
    { kind: 'target' as const, id: 9, platform: 'instagram', account_id: 3, status: 'SCHEDULED', post_id: 8, group: 'p7' },
    { kind: 'target' as const, id: 4, platform: 'threads', account_id: 4, status: 'CANCELLED', post_id: 7, group: 'p7' },
  ]
  const card = subjectFromItems(items)
  assert.equal(card.postId, 7)
  assert.equal(card.complete, false)
  assert.deepEqual(card.targets.map(x => x.id), [1, 9])
  assert.deepEqual(subjectFromItems([items[1]], 'p7#1').postId, 7)
  assert.equal(subjectFromItems([{ kind: 'video', id: 3, platform: 'tiktok', account_id: 1, group: 'tchat|2026-12-01' }]).postId, null)
  const fresh = withPost(card, { id: 7, kind: 'image', targets: [tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'youtube', 'PUBLISHED', { account_id: 2 })] })
  assert.equal(fresh.kind, 'image')
  assert.equal(fresh.complete, false)                     // variante Instagram (post 8) gardée
  assert.deepEqual(fresh.targets.map(x => x.id).sort(), [1, 2, 9])
  assert.deepEqual(fresh.published, [])                   // la vidéo relevée a maintenant sa cible publiée
  const solo = withPost(subjectFromItems([items[0]]), { id: 7, targets: [tg(1, 'tiktok', 'SCHEDULED')] })
  assert.equal(solo.complete, true)
  assert.equal(solo.kind, 'video')                         // serveur plus ancien sans `kind` : vidéo
  // L'action choisie sur la carte, recalculée : disparue si la publication a changé.
  const pub = defined(planningActions(card, editor).find(a => a.id === 'publishNow'))
  assert.deepEqual(refreshAction(pub, solo, editor)?.targets.map(x => x.id), [1])
  assert.equal(refreshAction(pub, withPost(card, { id: 7, targets: [tg(1, 'tiktok', 'PUBLISHED')] }), { canEdit: true, canEditAccount: (p) => p !== 'instagram' }), null)
})

test('étapes : ordre des appels, 409 sauté, erreur qui arrête, suppression jamais après un 409', async () => {
  const s = subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'threads', 'FAILED')])
  const rm = defined(planningActions(s, editor).find(a => a.id === 'remove'))
  const steps = stepsOf(rm, 7)
  assert.deepEqual(steps.map(x => `${x.op}:${x.id}`), ['cancel:1', 'cancel:2', 'deletePost:7'])
  assert.deepEqual(stepsOf(defined(planningActions(s, editor).find(a => a.id === 'markPublished')), 7).map(x => `${x.op}:${x.id}`), ['publishedByHand:1', 'publishedByHand:2'])
  assert.deepEqual(stepsOf(planningActions(s, editor)[0], 7), [])

  const calls: string[] = []
  const ok = await runSteps(steps, async st => { calls.push(`${st.op}:${st.id}`) })
  assert.deepEqual(calls, ['cancel:1', 'cancel:2', 'deletePost:7'])
  assert.deepEqual(resultMessage(rm, ok, t), { kind: 'ok', text: 'Publication supprimée du planning.' })

  const conflict = Object.assign(new Error('Cette publication est déjà partie'), { status: 409 })
  const r409 = await runSteps(steps, async st => { if (st.id === 1 && st.op === 'cancel') throw conflict })
  assert.deepEqual(r409.done.map(x => x.id), [2])
  assert.deepEqual(r409.skipped.map(x => x.id), [1])
  assert.deepEqual(r409.notRun.map(x => x.op), ['deletePost'])
  assert.deepEqual(resultMessage(rm, r409, t), { kind: 'ok', text: 'Plus rien ne partira sur Threads. Déjà parti ou en cours d’envoi sur TikTok : rien n’a changé là.' })

  const denied = Object.assign(new Error('Accès refusé'), { status: 403 })
  const r403 = await runSteps(steps, async st => { if (st.id === 2) throw denied })
  assert.deepEqual(r403.done.map(x => x.id), [1])
  assert.deepEqual(r403.notRun.map(x => `${x.op}:${x.id}`), ['cancel:2', 'deletePost:7'])
  assert.equal(r403.error, 'Accès refusé')
  assert.deepEqual(resultMessage(rm, r403, t), { kind: 'err', text: 'Plus rien ne partira sur TikTok. Action interrompue : Accès refusé' })

  const now = defined(planningActions(s, editor).find(a => a.id === 'publishNow'))
  const all409 = await runSteps(stepsOf(now, 7), async () => { throw conflict })
  assert.equal(resultMessage(now, all409, t).kind, 'err')
  const sent: Step[] = []
  assert.deepEqual(resultMessage(now, await runSteps(stepsOf(now, 7), async st => { sent.push(st) }), t).text, 'Envoi lancé sur TikTok.')
})

test('supprimer ce qui est en ligne : retiré du calendrier seulement, étapes et message', async () => {
  const s = subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'threads', 'PUBLISHED')],
    { published: [{ platform: 'instagram', account_id: 5, id: 40, account_name: 'Compte 5' }] })
  const rm = defined(planningActions(s, editor).find(a => a.id === 'remove'))
  assert.deepEqual(rm.platforms, ['tiktok', 'instagram', 'threads'])
  const steps = stepsOf(rm, 7)
  assert.deepEqual(steps.map(x => `${x.op}:${x.id}`), ['cancel:1', 'removePublished:2', 'removeVideo:40', 'deletePost:7'])
  assert.deepEqual(steps[3].targets, [1])
  const r = await runSteps(steps, async st => (st.op === 'deletePost' ? { ok: true, deleted: true } : { platform: st.platform }))
  assert.deepEqual(resultMessage(rm, r, t), { kind: 'ok', text: 'Plus rien ne partira sur TikTok. '
    + 'Retirée du planning (toujours en ligne sur Instagram et Threads).' })
  // Carte d'une vidéo publiée hors Chapote.
  const other = { postId: null, targets: [], published: [{ platform: 'youtube', account_id: 2, id: 9 }] }
  const rmo = defined(planningActions(other, editor).find(a => a.id === 'remove'))
  assert.deepEqual(stepsOf(rmo, null).map(x => `${x.op}:${x.id}`), ['removeVideo:9'])
  assert.equal(confirmationOf(rmo, other, t)?.confirmLabel, 'Supprimer du planning')
})

test('chiffres d\'une carte : ceux que l\'API déclare (Facebook : ni partages ni enregistrements)', () => {
  const v = { views: 120, likes: 8, comments: null, shares: null, saves: null }
  assert.deepEqual(cardMetrics('facebook', v).map(m => [m.metric, m.value]), [['views', 120], ['likes', 8], ['comments', null]])
  assert.deepEqual(cardMetrics('threads', v).map(m => m.metric), ['views', 'likes', 'comments', 'shares'])
  assert.deepEqual(cardMetrics('instagram', v).map(m => m.metric), ['views', 'likes', 'comments', 'shares', 'saves'])
  // Déclaration de l'API (GET /stats → metrics[p]) : passe avant le registre ; `followers` n'est pas un chiffre de publication.
  assert.deepEqual(cardMetrics('facebook', v, ['followers', 'views']).map(m => m.metric), ['views'])
  // Plateforme inconnue de ce front : seulement les chiffres présents.
  assert.deepEqual(cardMetrics('bluesky', { views: 3, likes: null }).map(m => m.metric), ['views'])
  assert.equal(cardMetrics('tiktok', v)[0].label, 'vues')
})

test('chiffres d\'une carte podcast : les vues s\'appellent « écoutes », les autres plateformes gardent « vues »', () => {
  const v = { views: 42, likes: 3, comments: 1, shares: null, saves: null }
  assert.deepEqual(cardMetrics('podcast', v), [{ metric: 'views', label: 'écoutes', value: 42 }])
  assert.deepEqual(cardMetrics('podcast', v, ['views']), [{ metric: 'views', label: 'écoutes', value: 42 }])
  assert.deepEqual(shownMetrics('podcast', { views: null }), [{ metric: 'views', label: 'écoutes', value: null }])
  for (const p of ['tiktok', 'youtube', 'instagram', 'threads', 'facebook']) assert.equal(cardMetrics(p, v)[0].label, 'vues', p)
  assert.equal(cardMetrics('bluesky', v)[0].label, 'vues')
  assert.equal(metricWord('podcast', 'views'), 'écoutes')
  assert.equal(metricWord('podcast', 'likes'), 'j’aime')
  assert.equal(metricWord('youtube', 'views'), 'vues')
  assert.equal(metricWord('bluesky', 'views'), 'vues')
})

test('aperçu par nature : jamais d\'icône vidéo pour une image, un texte ou un carrousel', () => {
  assert.deepEqual(mediaPreview({ kind: 'image', platform: 'facebook' }), { look: 'image', badge: 'Image', excerpt: null, playable: false })
  assert.deepEqual(mediaPreview({ kind: 'carousel', itemCount: 3 }), { look: 'image', badge: 'Carrousel · {n} éléments', excerpt: null, playable: false })
  assert.equal(mediaPreview({ kind: 'carousel' }).badge, 'Carrousel')
  assert.deepEqual(mediaPreview({ kind: 'text', text: 'Bonjour à tous\nsuite #promo #nouveau' }),
    { look: 'text', badge: 'Texte', excerpt: 'Bonjour à tous suite', playable: false })
  assert.equal(mediaPreview({ kind: 'video' }).look, 'video')
  assert.deepEqual(mediaPreview({ kind: 'audio', platform: 'podcast', text: 'Épisode 3' }),
    { look: 'logo', badge: 'Son', excerpt: 'Épisode 3', playable: false })
  for (const [kind, badge] of [['poll', 'Sondage'], ['long_text', 'Texte long'], ['thread', 'Fil de posts']]) {
    assert.deepEqual(mediaPreview({ kind, platform: 'threads', text: 'Quel format ?\nVidéo ou photo #avis' }),
      { look: 'text', badge, excerpt: 'Quel format ? Vidéo ou photo', playable: false }, kind)
    assert.deepEqual(mediaPreview({ kind, platform: 'threads', thumb: 'https://cdn/x.jpg' }),
      { look: 'text', badge, excerpt: null, playable: false }, kind)
  }
  assert.deepEqual(mediaPreview({ kind: 'reel', platform: 'threads', text: 'Un fil' }), { look: 'text', badge: null, excerpt: 'Un fil', playable: false })
  assert.equal(mediaPreview({ kind: 'reel', platform: 'tiktok' }).look, 'video')
  // Relevée hors Chapote (nature inconnue) : TikTok ne publie que des vidéos ; Threads / Facebook : image, texte ou logo.
  assert.equal(mediaPreview({ platform: 'tiktok' }).look, 'video')
  assert.equal(mediaPreview({ platform: 'threads', thumb: 'https://cdn/x.jpg' }).look, 'image')
  assert.equal(mediaPreview({ platform: 'threads', text: 'Un fil' }).look, 'text')
  assert.equal(mediaPreview({ platform: 'facebook' }).look, 'logo')
  assert.equal(textExcerpt('a'.repeat(200))?.length, 140)
  assert.equal(textExcerpt('   '), null)
})

test('textes : clés françaises sans doublon, paramètres attendus', () => {
  assert.equal(new Set(PLANNING_TEXTS).size, PLANNING_TEXTS.length)
  for (const k of PLANNING_TEXTS) assert.ok(!k.includes('${'), k)
  assert.ok(PLANNING_TEXTS.includes('Supprimer du planning ?') && PLANNING_TEXTS.includes('Supprimer'))
  assert.ok(PLANNING_TEXTS.includes('La vidéo ne partira pas sur {platforms}.'))
})

test('Mettre en brouillon : cibles programmées seulement, un seul appel avec les cibles confirmées', () => {
  const s = subject([tg(1, 'tiktok', 'SCHEDULED'), tg(2, 'instagram', 'FAILED')])
  const hold = defined(planningActions(s, editor).find(a => a.id === 'hold'))
  assert.deepEqual(hold.targets.map(x => x.id), [1])
  assert.deepEqual(stepsOf(hold, 9), [{ op: 'hold', id: 9, platform: 'tiktok', account_name: 'Compte 1', targets: [1] }])
  assert.equal(stepsOf(hold, null).length, 0)
  assert.ok(!planningActions(subject([tg(3, 'tiktok', 'FAILED')]), editor).some(a => a.id === 'hold'))
  assert.equal(confirmationOf(hold, s, (k, p) => k.replace('{platforms}', String(p?.platforms ?? '')))?.danger, false)
})

test('média supprimé : « Publier maintenant » grisé avec la raison, aucune étape ; le reste du menu inchangé', () => {
  const removed = withPost(subjectFromItems([{ kind: 'target', id: 1, platform: 'tiktok', account_id: 1, status: 'SCHEDULED', post_id: 7 }]),
    { id: 7, targets: [tg(1, 'tiktok', 'SCHEDULED')], media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } })
  assert.equal(removed.mediaRemoved, true)
  const acts = planningActions(removed, editor)
  assert.deepEqual(acts.map(a => a.id), ['open', 'publishNow', 'markPublished', 'hold', 'remove'])
  const now = defined(acts.find(a => a.id === 'publishNow'))
  assert.equal(now.disabled, 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  assert.deepEqual(stepsOf(now, 7), [])
  assert.equal(acts.find(a => a.id === 'remove')?.disabled, undefined)
  // Carte du planning : l'élément le dit déjà, avant toute relecture.
  const card = subjectFromItems([{ kind: 'target', id: 1, platform: 'tiktok', account_id: 1, status: 'SCHEDULED', post_id: 7, media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } }])
  assert.equal(card.mediaRemoved, true)
  assert.ok(planningActions(card, editor).find(a => a.id === 'publishNow')?.disabled)
  // Image : pas de redépôt, nouvelle publication, sur la carte comme après relecture.
  const imageCard = subjectFromItems([{ kind: 'target', id: 1, platform: 'tiktok', account_id: 1, status: 'SCHEDULED', post_id: 7, post_kind: 'image', media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } }])
  assert.equal(planningActions(imageCard, editor).find(a => a.id === 'publishNow')?.disabled, 'Média supprimé : recréez la publication pour la réutiliser.')
  const imagePost = withPost(imageCard, { id: 7, kind: 'image', targets: [tg(1, 'tiktok', 'SCHEDULED')], media_removed: { at: '2026-11-30T10:00:00Z', reason: 'rotation' } })
  assert.equal(planningActions(imagePost, editor).find(a => a.id === 'publishNow')?.disabled, 'Média supprimé : recréez la publication pour la réutiliser.')
  // Refus du serveur sans date, puis fichier redéposé : relance possible.
  assert.equal(withPost(subject([tg(1, 'tiktok', 'SCHEDULED')]), { id: 7, targets: [tg(1, 'tiktok', 'SCHEDULED')], blocked_reason: 'media_removed' }).mediaRemoved, true)
  const back = withPost(subject([tg(1, 'tiktok', 'SCHEDULED')]), { id: 7, targets: [tg(1, 'tiktok', 'SCHEDULED')], media_removed: null })
  assert.equal(back.mediaRemoved, undefined)
  assert.equal(planningActions(back, editor).find(a => a.id === 'publishNow')?.disabled, undefined)
})
