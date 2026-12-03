// FICHIER COPIÉ depuis shared/cm-core/planning-actions.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Menu d'actions d'une carte du planning (appui long dans l'app ; « ⋯ », clic droit ou clavier sur le site) et
// affichage par nature (vidéo, image, texte, carrousel) : UNE seule source pour le site (cm/) et l'app (mobile/).
// Source unique : shared/cm-core/ (voir accounts.ts ; `node shared/sync.mjs` recopie ce fichier).
//
// Pur : pas de React, pas d'appel réseau. Chaque projet :
//   1. construit le sujet (subjectFromItems : les éléments de la carte ; puis withPost, au choix d'une action : la
//      publication relue par GET /api/cm/posts/{id}, qui met à jour les cibles DE LA CARTE) ;
//   2. affiche planningActions(sujet, droits) : Ouvrir, Publier maintenant, Marquer comme publiée, Mettre en
//      brouillon (programmée → page Brouillons, plus rien ne part), Supprimer (à venir comme déjà publié) ;
//   3. demande confirmationOf(action, sujet, t) (null : pas de confirmation), puis runSteps(stepsOf(action), exec)
//      où `exec` = execWith(api) appelle ses propres fonctions d'API (cancelTarget, publishNow, publishedByHand, deletePost avec les
//      cibles confirmées : DELETE /posts/{id}?only_targets=…, hold : POST /posts/{id}/hold?only_targets=…,
//      removePublished : DELETE /targets/{id}/published,
//      removeVideo : DELETE /videos/{id}) ;
//   4. affiche resultMessage(action, résultat, t) et relit le planning.
// Les textes sont des clés FRANÇAISES passées à `t` (celui du projet) : leur anglais est dans le dictionnaire commun
// (i18n-en-*.ts ; PLANNING_TEXTS les liste toutes, pour i18n-en.test.ts).
// Statuts : les mêmes ensembles que l'API (api/src/models/cm.py, routers/cm.py CANCELLABLE, cm_manual.py BY_HAND).
import type { Translate } from './i18n.ts'
import { PLATFORM_IDS, isPlatform, platformDef, type PostKind, type StatMetric } from './platforms.ts'

/** Traduction du projet : t(clé française, paramètres) ; type commun de i18n.ts, réexporté pour les importeurs. */
export type { Translate }

// --- statuts (miroir de l'API) ---
/** Annulables par POST /targets/{id}/cancel : pas encore partie (DRAFT, SCHEDULED, AWAITING_ROUTINE), brouillon
 *  TikTok (INBOX, il reste dans l'app TikTok), échec (FAILED), à publier à la main (MANUAL : publication programmée
 *  coupée pour la plateforme dans Administration → Diffusion). */
export const CANCELLABLE: readonly string[] = ['DRAFT', 'SCHEDULED', 'AWAITING_ROUTINE', 'INBOX', 'FAILED', 'MANUAL']
/** Publiables tout de suite par POST /targets/{id}/publish-now. */
export const PUBLISHABLE_NOW: readonly string[] = ['SCHEDULED']
/** Notables « publiée à la main » par POST /targets/{id}/published-by-hand. */
export const BY_HAND: readonly string[] = ['SCHEDULED', 'FAILED', 'INBOX', 'MANUAL']
/** Remises en brouillon par POST /posts/{id}/hold (elles quittent le planning, rien ne part). */
export const HOLDABLE: readonly string[] = ['SCHEDULED']
/** Envoi commencé : ni annulable, ni publiable, ni notable. */
export const IN_FLIGHT: readonly string[] = ['DISPATCHING', 'PUBLISHING', 'ROUTINE_CLAIMED']

// --- sujet : une publication et ses cibles ---
/** Cible (le type Target / l'élément « target » du calendrier de chaque projet convient). */
export interface ActionTarget {
  id: number; platform: string; account_id: number; status: string
  account_name?: string | null; post_id?: number
}
/** Ce qui est déjà en ligne sans cible connue (vidéo relevée du calendrier ; `id` : son id, pour la supprimer). */
export interface PublishedRef { platform: string; account_id: number; id?: number; account_name?: string | null }
export interface PlanningSubject {
  /** Publication Chapote (null : vidéo publiée ailleurs, seulement « Ouvrir »). */
  postId: number | null
  /** Nature (Post.kind ; absent : inconnue tant que la publication n'est pas relue). */
  kind?: PostKind | string | null
  /** Cibles vivantes (les annulées sont ignorées). */
  targets: ActionTarget[]
  published?: PublishedRef[]
  /** Toutes les cibles de la publication sont sur la carte, et la personne les voit toutes (relue par
   *  GET /posts/{id}) : seule condition pour la supprimer. */
  complete?: boolean
  /** Cibles vivantes de la publication qui ne sont pas sur la carte (autre jour, compte filtré) : rien n'y change. */
  elsewhere?: ActionTarget[]
  /** Cibles sur des comptes que la personne ne voit pas (GET /posts/{id} → hidden_targets) : rien n'y change. */
  hidden?: number
}
/** Droits : rôle (useRole().canEdit) et, si le projet le sait, droit par compte (rôle du compte ≠ « viewer »). */
export interface ActionRights { canEdit: boolean; canEditAccount?: (platform: string, accountId: number) => boolean }

/** Élément de la carte (CalendarItem de chaque projet). */
export interface ItemLike {
  kind: 'video' | 'target'; id: number; platform: string; account_id: number
  account_name?: string | null; status?: string; post_id?: number; group?: string
}
/** Numéro de publication d'une clé de groupe « p123 » ou « p123#1 ». */
const postOfKey = (k: string | null | undefined): number | null => { const m = /^p(\d+)/.exec(k || ''); return m ? Number(m[1]) : null }

/** Sujet d'une carte du planning (incomplet : le planning peut ne pas montrer toutes les cibles). Les actions portent
 *  sur les cibles DE LA CARTE. Publication : celle de la clé de la carte (« p123 », celle de groupItems) si la carte
 *  en montre une cible, sinon celle des cibles montrées (carte d'un Reel d'essai seul : la variante, pas la
 *  publication principale), sinon celle de la clé (carte sans cible). */
export function subjectFromItems(items: readonly ItemLike[], key?: string | null): PlanningSubject {
  const targets: ActionTarget[] = []
  const published: PublishedRef[] = []
  for (const i of items) {
    if (i.kind === 'target') {
      if (i.status !== 'CANCELLED') targets.push({ id: i.id, platform: i.platform, account_id: i.account_id, account_name: i.account_name ?? null, status: i.status || '', post_id: i.post_id })
    } else published.push({ platform: i.platform, account_id: i.account_id, id: i.id, account_name: i.account_name ?? null })
  }
  const keyed = postOfKey(key) ?? postOfKey(items.find(i => i.group)?.group)
  const shown = targets.map(x => x.post_id).filter((x): x is number => x != null)
  const postId = (keyed != null && shown.includes(keyed) ? keyed : shown[0]) ?? keyed ?? null
  return { postId, kind: null, targets, published, complete: false }
}

/** Publication relue (GET /posts/{id}) : ce que withPost en lit. */
export interface PostLike { id: number; kind?: string | null; targets: readonly ActionTarget[]; hidden_targets?: number | null }

/** Sujet relu : les cibles DE LA CARTE prennent leur état à jour (disparues ou annulées : retirées) ; les cibles
 *  publiées que la carte montre comme vidéo relevée en font partie. Les autres cibles de la publication (autre jour,
 *  compte filtré) vont dans `elsewhere` : aucune action ne les touche. Les cibles d'autres publications de la carte
 *  (Reels d'essai : variantes) restent telles quelles. Complet (suppression possible) seulement si la carte montre
 *  toute la publication et que la personne en voit toutes les cibles. */
export function withPost(s: PlanningSubject, post: PostLike): PlanningSubject {
  const card = new Set(s.targets.filter(x => x.post_id == null || x.post_id === post.id).map(x => x.id))
  const refs = s.published || []
  const shownAsVideo = (x: ActionTarget) => x.status === 'PUBLISHED' && refs.some(r => r.platform === x.platform && r.account_id === x.account_id)
  const others = s.targets.filter(x => x.post_id != null && x.post_id !== post.id)
  const live = post.targets.filter(x => x.status !== 'CANCELLED').map(x => ({ ...x, post_id: x.post_id ?? post.id }))
  const own = live.filter(x => card.has(x.id) || shownAsVideo(x))
  const elsewhere = live.filter(x => !own.includes(x))
  // Vidéos relevées : celles qui ont maintenant leur cible publiée sont déjà comptées.
  const published = refs.filter(r => !own.some(x => x.status === 'PUBLISHED' && x.platform === r.platform && x.account_id === r.account_id))
  const hidden = Math.max(0, post.hidden_targets || 0)
  return {
    postId: post.id, kind: post.kind ?? 'video', targets: [...own, ...others], published, elsewhere, hidden,
    complete: others.length === 0 && elsewhere.length === 0 && hidden === 0,
  }
}

// --- actions ---
export type PlanningActionId = 'open' | 'publishNow' | 'markPublished' | 'hold' | 'remove'
export interface PlanningAction {
  id: PlanningActionId
  /** Libellé (clé française). */
  label: string
  /** Rouge, à l'écart (Supprimer). */
  danger: boolean
  /** Cibles concernées, dans l'ordre du registre puis par compte. */
  targets: ActionTarget[]
  /** Plateformes concernées (ordre du registre, sans doublon). */
  platforms: string[]
  /** Supprimer : plus rien ne reste de la publication (tout annulable ou supprimable) → DELETE /posts/{id}. */
  deletesPost: boolean
  /** Supprimer : vidéos relevées (sans cible connue) supprimées par DELETE /videos/{id}. */
  videos: PublishedRef[]
}

const LABEL: Record<PlanningActionId, string> = {
  open: 'Ouvrir', publishNow: 'Publier maintenant', markPublished: 'Marquer comme publiée', hold: 'Mettre en brouillon', remove: 'Supprimer',
}
const rank = (p: string) => { const i = PLATFORM_IDS.indexOf(p as never); return i < 0 ? PLATFORM_IDS.length : i }
const sortTargets = (l: ActionTarget[]) => [...l].sort((a, b) => rank(a.platform) - rank(b.platform) || a.platform.localeCompare(b.platform) || a.account_id - b.account_id || a.id - b.id)
const uniq = (ps: string[]) => [...new Set(ps)].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))
const make = (id: PlanningActionId, targets: ActionTarget[], deletesPost = false, videos: PublishedRef[] = []): PlanningAction => {
  const sorted = sortTargets(targets)
  return { id, label: LABEL[id], danger: id === 'remove', targets: sorted,
    platforms: uniq([...sorted.map(x => x.platform), ...videos.map(v => v.platform)]), deletesPost, videos }
}
const editableBy = (r: ActionRights) => (x: { platform: string; account_id: number }) => r.canEdit && (r.canEditAccount ? r.canEditAccount(x.platform, x.account_id) : true)
const live = (s: PlanningSubject) => s.targets.filter(x => x.status !== 'CANCELLED')

/** Ce qui est déjà en ligne : cibles publiées et vidéos relevées. */
export function publishedPlatforms(s: PlanningSubject): string[] {
  return uniq([...live(s).filter(x => x.status === 'PUBLISHED').map(x => x.platform), ...(s.published || []).map(r => r.platform)])
}

/** Actions de la carte, dans l'ordre du menu. Une action sans cible permise n'apparaît pas ; « Ouvrir » toujours
 *  (sauf `openable: false`). */
export function planningActions(s: PlanningSubject, rights: ActionRights, opts: { openable?: boolean } = {}): PlanningAction[] {
  const out: PlanningAction[] = []
  if (opts.openable !== false) out.push(make('open', []))
  // Vidéos relevées qu'on peut supprimer (même publiées hors Chapote).
  const videos = (s.published || []).filter(r => r.id != null && editableBy(rights)(r))
  if (s.postId == null) {
    if (videos.length) out.push(make('remove', [], false, videos))
    return out
  }
  const mine = live(s).filter(editableBy(rights))
  const now = mine.filter(x => PUBLISHABLE_NOW.includes(x.status))
  if (now.length) out.push(make('publishNow', now))
  const hand = mine.filter(x => BY_HAND.includes(x.status))
  if (hand.length) out.push(make('markPublished', hand))
  const hold = mine.filter(x => HOLDABLE.includes(x.status))
  if (hold.length) out.push(make('hold', hold))
  // Supprimer : ce qui n'est pas parti (annulé) et ce qui est en ligne (retiré du calendrier seulement : rien n'est
  // supprimé chez la plateforme), sur toute carte, passée ou à venir.
  const cancel = mine.filter(x => CANCELLABLE.includes(x.status))
  const online = mine.filter(x => x.status === 'PUBLISHED')
  if (cancel.length || online.length || videos.length) {
    const all = live(s)
    const refsLeft = (s.published || []).filter(r => !videos.includes(r))
    const deletes = !!s.complete && refsLeft.length === 0 && all.every(x => cancel.includes(x) || online.includes(x))
    out.push(make('remove', [...cancel, ...online], deletes, videos))
  }
  return out
}

/** Même action recalculée sur un sujet relu (null : elle n'est plus possible, la publication a changé). */
export function refreshAction(a: PlanningAction, fresh: PlanningSubject, rights: ActionRights): PlanningAction | null {
  return planningActions(fresh, rights).find(x => x.id === a.id) || null
}

// --- textes ---
/** « TikTok », « TikTok et Instagram », « TikTok, YouTube et Instagram » (noms du registre, jamais traduits). Deux
 *  comptes de la même plateforme : « TikTok (Compte A) et TikTok (Compte B) ». */
export function namesOf(targets: readonly { platform: string; account_name?: string | null }[]): string[] {
  const label = (p: string) => (isPlatform(p) ? platformDef(p).label : p)
  const count = new Map<string, number>()
  for (const x of targets) count.set(x.platform, (count.get(x.platform) || 0) + 1)
  const out: string[] = []
  for (const x of [...targets].sort((a, b) => rank(a.platform) - rank(b.platform))) {
    const n = (count.get(x.platform) || 0) > 1 && x.account_name ? `${label(x.platform)} (${x.account_name})` : label(x.platform)
    if (!out.includes(n)) out.push(n)
  }
  return out
}
export function listNames(names: readonly string[], t: Translate): string {
  if (names.length <= 1) return names[0] || ''
  return t('{list} et {last}', { list: names.slice(0, -1).join(', '), last: names[names.length - 1] })
}
const platformNames = (ps: readonly string[], t: Translate) => listNames(namesOf(ps.map(platform => ({ platform }))), t)

type KindKey = 'video' | 'image' | 'text' | 'carousel' | 'other'
const kindKey = (k: string | null | undefined): KindKey => (k === 'video' || k === 'image' || k === 'text' || k === 'carousel' ? k : 'other')
const WONT_LEAVE: Record<KindKey, string> = {
  video: 'La vidéo ne partira pas sur {platforms}.',
  image: 'L’image ne partira pas sur {platforms}.',
  text: 'Le texte ne partira pas sur {platforms}.',
  carousel: 'Le carrousel ne partira pas sur {platforms}.',
  other: 'La publication ne partira pas sur {platforms}.',
}
const LEAVES_NOW: Record<KindKey, string> = {
  video: 'La vidéo part tout de suite sur {platforms}.',
  image: 'L’image part tout de suite sur {platforms}.',
  text: 'Le texte part tout de suite sur {platforms}.',
  carousel: 'Le carrousel part tout de suite sur {platforms}.',
  other: 'La publication part tout de suite sur {platforms}.',
}

export interface Confirmation { title: string; message: string; confirmLabel: string; cancelLabel: string; danger: boolean }

/** Texte de la confirmation (null : action sans confirmation, « Ouvrir »). Chaque phrase dit une conséquence, avec
 *  les plateformes concernées. Calculé de préférence sur le sujet relu (withPost) : nature et cibles exactes. */
export function confirmationOf(a: PlanningAction, s: PlanningSubject, t: Translate): Confirmation | null {
  const k = kindKey(s.kind)
  const by = (l: ActionTarget[]) => listNames(namesOf(l), t)
  const parts: string[] = []
  if (a.id === 'publishNow') {
    parts.push(t(LEAVES_NOW[k], { platforms: by(a.targets) }), t('Impossible de l’annuler ensuite.'))
    return { title: t('Publier maintenant ?'), message: parts.join(' '), confirmLabel: t('Publier maintenant'), cancelLabel: t('Annuler'), danger: false }
  }
  if (a.id === 'markPublished') {
    parts.push(t('À faire seulement si vous avez déjà publié vous-même sur {platforms}.', { platforms: by(a.targets) }))
    const planned = a.targets.filter(x => x.status === 'SCHEDULED')
    if (planned.length) parts.push(t('La publication programmée sur {platforms} est retirée : rien ne partira en double.', { platforms: by(planned) }))
    parts.push(t('Vous pourrez ajouter le lien dans la fiche.'))
    return { title: t('Marquer comme publiée ?'), message: parts.join(' '), confirmLabel: t('Marquer publiée'), cancelLabel: t('Annuler'), danger: false }
  }
  if (a.id === 'hold') {
    parts.push(t('Plus rien ne part sur {platforms} : la publication attend dans Brouillons, à programmer plus tard ou à supprimer.', { platforms: by(a.targets) }))
    const later = (s.elsewhere || []).filter(x => !['PUBLISHED', 'CANCELLED'].includes(x.status))
    if (later.length) parts.push(t('Le reste de la publication, sur {platforms}, ne change pas.', { platforms: by(later) }))
    return { title: t('Mettre en brouillon ?'), message: parts.join(' '), confirmLabel: t('Mettre en brouillon'), cancelLabel: t('Annuler'), danger: false }
  }
  if (a.id === 'remove') {
    const pending = a.targets.filter(x => x.status !== 'PUBLISHED')
    const online: { platform: string; account_name?: string | null }[] = [...a.targets.filter(x => x.status === 'PUBLISHED'), ...a.videos]
    const drafts = pending.filter(x => x.status === 'INBOX')
    const rest = pending.filter(x => x.status !== 'INBOX')
    if (rest.length) parts.push(t(WONT_LEAVE[k], { platforms: by(rest) }))
    if (drafts.length) parts.push(t('Le brouillon reste dans l’app {platforms} : supprimez-le vous-même.', { platforms: by(drafts) }))
    if (online.length) {
      parts.push(t('Elle disparaît du planning et des statistiques, pour de bon.'))
      parts.push(t('Elle reste en ligne sur {platforms} : rien n’y est supprimé.', { platforms: listNames(namesOf(online), t) }))
    }
    const going = live(s).filter(x => IN_FLIGHT.includes(x.status))
    if (going.length) parts.push(t('L’envoi déjà commencé sur {platforms} continue.', { platforms: by(going) }))
    // Annulables ou en ligne, mais pas par moi (droits du compte) : elles restent.
    const locked = [...live(s).filter(x => (CANCELLABLE.includes(x.status) || x.status === 'PUBLISHED') && !a.targets.some(y => y.id === x.id)),
      ...(s.published || []).filter(r => !a.videos.includes(r))]
    if (locked.length) parts.push(t('Rien ne change sur {platforms} : vous ne pouvez pas modifier ces comptes.', { platforms: listNames(namesOf(locked), t) }))
    const later = (s.elsewhere || []).filter(x => !['PUBLISHED', 'CANCELLED'].includes(x.status))
    if (later.length) parts.push(t('Le reste de la publication, sur {platforms}, ne change pas.', { platforms: by(later) }))
    if (s.hidden) parts.push(t('Elle vise aussi des comptes que vous ne gérez pas : rien n’y change.'))
    if (a.deletesPost && !online.length) parts.push(t('Rien n’est encore publié : la publication est supprimée.'))
    if (online.length) {
      return { title: t('Supprimer du planning ?'), message: parts.join(' '), confirmLabel: t('Supprimer du planning'), cancelLabel: t('Garder'), danger: true }
    }
    return { title: t('Supprimer du planning ?'), message: parts.join(' '), confirmLabel: t('Supprimer'), cancelLabel: t('Garder'), danger: true }
  }
  return null
}

// --- appels ---
/** Une étape, faite par la fonction d'API du projet : cancel → cancelTarget(id), publishNow → publishNow(id),
 *  publishedByHand → publishedByHand(id) (sans lien ; brouillon TikTok compris : la route accepte INBOX),
 *  deletePost → deletePost(id, targets) : DELETE /posts/{id}?only_targets=… (seulement les cibles confirmées),
 *  removePublished → removePublished(id) : DELETE /targets/{id}/published (cible en ligne),
 *  removeVideo → removeVideo(id) : DELETE /videos/{id} (vidéo relevée). Ces deux-là retirent du calendrier
 *  seulement : la publication reste en ligne chez la plateforme. */
export type StepOp = 'cancel' | 'publishNow' | 'publishedByHand' | 'hold' | 'deletePost' | 'removePublished' | 'removeVideo'
export interface Step {
  op: StepOp; id: number; platform?: string; account_name?: string | null
  /** deletePost, hold : cibles confirmées ; une cible ajoutée depuis la confirmation n'est jamais touchée. */
  targets?: number[]
}

/** Étapes d'une action, dans l'ordre. Supprimer : chaque cible annulable (POST /targets/{id}/cancel : le seul appel
 *  qui retire aussi un échec ou un brouillon TikTok), chaque cible en ligne (DELETE /targets/{id}/published), chaque
 *  vidéo relevée (DELETE /videos/{id}), puis, si plus rien ne reste, DELETE /posts/{id}?only_targets=… avec les
 *  cibles annulées (rien d'autre n'est annulé ; le serveur efface le fichier et le dit dans `deleted`). Fait par une
 *  personne, c'est définitif : la routine ne recrée rien. */
export function stepsOf(a: PlanningAction, postId: number | null): Step[] {
  const per = (op: StepOp) => a.targets.map(x => ({ op, id: x.id, platform: x.platform, account_name: x.account_name ?? null }))
  if (a.id === 'publishNow') return per('publishNow')
  if (a.id === 'markPublished') return per('publishedByHand')
  // Mettre en brouillon : un seul appel, POST /posts/{id}/hold?only_targets=… (hold(id, targets)).
  if (a.id === 'hold') {
    const first = a.targets[0]
    return postId == null || !first ? [] : [{ op: 'hold', id: postId, platform: first.platform, account_name: first.account_name ?? null, targets: a.targets.map(x => x.id) }]
  }
  if (a.id === 'remove') {
    const pending = a.targets.filter(x => x.status !== 'PUBLISHED')
    const one = (op: StepOp) => (x: { id?: number; platform: string; account_name?: string | null }) => ({ op, id: x.id!, platform: x.platform, account_name: x.account_name ?? null })
    return [
      ...pending.map(one('cancel')),
      ...a.targets.filter(x => x.status === 'PUBLISHED').map(one('removePublished')),
      ...a.videos.filter(v => v.id != null).map(one('removeVideo')),
      ...(a.deletesPost && postId != null ? [{ op: 'deletePost' as const, id: postId, targets: pending.map(x => x.id) }] : []),
    ]
  }
  return []
}

export interface StepsResult {
  /** Étapes réussies. */
  done: Step[]
  /** Refusées avec 409 (déjà partie, en cours d'envoi, plus en attente) : sautées, la suite continue. */
  skipped: Step[]
  /** Pas faites (après une erreur qui arrête tout, ou DELETE sauté après un 409). */
  notRun: Step[]
  /** Message de l'erreur qui a arrêté (403, 404, réseau…). */
  error: string | null
  /** DELETE /posts fait : le serveur dit si plus rien n'est à venir (`deleted` ; absent, serveur plus ancien : oui). */
  postDeleted?: boolean
  /** Publications en ligne retirées du calendrier (removePublished, removeVideo) ; toujours en ligne chez la plateforme. */
  online?: { platform: string; account_name?: string | null }[]
}
const statusOf = (e: unknown): number | undefined => (e as { status?: number } | null)?.status

/** Fait les étapes une à une. 409 : étape sautée (la publication a bougé), on continue ; dans ce cas la suppression
 *  de la publication n'est pas faite (quelque chose a pu partir entre-temps). Autre erreur : on s'arrête. */
export async function runSteps(steps: readonly Step[], exec: (s: Step) => Promise<unknown>): Promise<StepsResult> {
  const r: StepsResult = { done: [], skipped: [], notRun: [], error: null }
  for (let i = 0; i < steps.length; i++) {
    const s = steps[i]
    if (s.op === 'deletePost' && r.skipped.length) { r.notRun.push(s); continue }
    try {
      const res = await exec(s)
      r.done.push(s)
      if (s.op === 'deletePost') r.postDeleted = (res as { deleted?: unknown } | null | undefined)?.deleted !== false
      if (s.op === 'removePublished' || s.op === 'removeVideo') (r.online ||= []).push({ platform: s.platform || '', account_name: s.account_name })
    }
    catch (e) {
      if (statusOf(e) === 409) { r.skipped.push(s); continue }
      r.error = (e as Error)?.message || 'Erreur'
      r.notRun.push(...steps.slice(i))
      break
    }
  }
  return r
}

/** Fonctions d'API qui font les étapes : celles de chaque projet (cancelTarget, publishNow… d'api-planning.ts, sur
 *  son transport). */
export interface StepApi {
  cancelTarget: (id: number) => Promise<unknown>
  publishNow: (id: number) => Promise<unknown>
  publishedByHand: (id: number) => Promise<unknown>
  deletePost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  /** Mettre en brouillon : POST /posts/{id}/hold?only_targets=… */
  holdPost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  removePublished: (targetId: number) => Promise<unknown>
  removeVideo: (videoId: number) => Promise<unknown>
}
/** `exec` de runSteps : une étape → l'appel d'API correspondant (« marquer publiée » sans lien : corps {} ; DELETE
 *  et hold toujours avec la liste des cibles confirmées, vide si l'étape n'en dit rien). */
export const execWith = (api: StepApi) => (s: Step): Promise<unknown> =>
  s.op === 'cancel' ? api.cancelTarget(s.id)
    : s.op === 'publishNow' ? api.publishNow(s.id)
      : s.op === 'publishedByHand' ? api.publishedByHand(s.id)
        : s.op === 'removePublished' ? api.removePublished(s.id)
          : s.op === 'removeVideo' ? api.removeVideo(s.id)
            : s.op === 'hold' ? api.holdPost(s.id, s.targets ?? [])
              : api.deletePost(s.id, s.targets ?? [])

/** Droits du menu : `canEdit` (rôle de la personne) et le rôle de chaque compte (`roleOf`, « viewer » = lecture
 *  seule). Rôle inconnu (compte absent de la session) : admin, le serveur revérifie chaque appel. */
export function rightsOf(canEdit: boolean, roleOf: (platform: string, id: number) => string | null | undefined): ActionRights {
  return { canEdit, canEditAccount: (p, id) => (roleOf(p, id) ?? 'admin') !== 'viewer' }
}

/** Le menu a-t-il autre chose que « Ouvrir » ? Sinon pas de menu (site : pas de bouton « ⋯ » ; app : l'appui long
 *  ouvre la fiche, sans feuille à une ligne). */
export const hasMoreThanOpen = (actions: readonly PlanningAction[]) => actions.some(a => a.id !== 'open')

/** Marque de nature d'une carte (champ `post_kind` du calendrier, sur les cibles comme sur les vidéos relevées d'une
 *  publication Chapote) : clé française du badge (« Image », « Texte », « Carrousel · {n} éléments ») et nombre
 *  d'éléments ; null pour une vidéo ou une nature inconnue : jamais d'icône vidéo sur une image ou un texte. */
export function kindBadge(items: readonly { post_kind?: string | null; item_count?: number | null }[]):
  { kind: 'image' | 'text' | 'carousel'; badge: string; n: number | null } | null {
  const it = items.find(i => i.post_kind)
  const k = it?.post_kind
  if (k !== 'image' && k !== 'text' && k !== 'carousel') return null
  const p = mediaPreview({ kind: k, itemCount: it?.item_count })
  return p.badge ? { kind: k, badge: p.badge, n: it?.item_count ?? null } : null
}

/** Message après l'action (`kind` : 'ok' ou 'err'). */
export function resultMessage(a: PlanningAction, r: StepsResult, t: Translate): { kind: 'ok' | 'err'; text: string } {
  const names = (l: Step[]) => listNames(namesOf(l.filter(s => s.platform).map(s => ({ platform: s.platform!, account_name: s.account_name }))), t)
  const own = r.done.filter(s => s.op !== 'deletePost')
  const online = r.online || []
  const parts: string[] = []
  if (a.id === 'remove' && !online.length && r.done.some(s => s.op === 'deletePost') && r.postDeleted !== false) parts.push(t('Publication supprimée du planning.'))
  else if (own.length) {
    if (a.id === 'publishNow') parts.push(t('Envoi lancé sur {platforms}.', { platforms: names(own) }))
    if (a.id === 'markPublished') parts.push(t('C’est noté : publié sur {platforms}.', { platforms: names(own) }))
    if (a.id === 'hold') parts.push(t('Mise en brouillon : retrouvez-la dans Brouillons.'))
    const cancelled = own.filter(s => s.op === 'cancel')
    if (a.id === 'remove' && cancelled.length) parts.push(t('Plus rien ne partira sur {platforms}.', { platforms: names(cancelled) }))
    if (online.length) parts.push(t('Retirée du planning (toujours en ligne sur {platforms}).', { platforms: listNames(namesOf(online), t) }))
  }
  if (r.skipped.length) parts.push(t('Déjà parti ou en cours d’envoi sur {platforms} : rien n’a changé là.', { platforms: names(r.skipped) }))
  if (r.error) parts.push(t('Action interrompue : {message}', { message: r.error }))
  return { kind: r.error || (!own.length && r.skipped.length) ? 'err' : 'ok', text: parts.join(' ') }
}

// --- affichage par nature et chiffres ---
/** Chiffres d'une publication sur une carte de plateforme (sans `followers`, chiffre du compte), dans cet ordre. */
export const POST_METRICS: readonly Exclude<StatMetric, 'followers'>[] = ['views', 'likes', 'comments', 'shares', 'saves']
/** Libellés courts déjà traduits par les projets (cartes de la fiche de publication). */
export const METRIC_SHORT: Record<Exclude<StatMetric, 'followers'>, string> = {
  views: 'vues', likes: 'j’aime', comments: 'comm.', shares: 'partages', saves: 'enreg.',
}
/** Chiffres à montrer pour une plateforme : ceux que l'API déclare (`declared` : GET /stats → metrics[p], ou
 *  GET /config → stats_metrics[p] s'il existe), sinon ceux du registre. Un chiffre déclaré mais pas encore relevé
 *  reste (valeur null → « — ») ; un chiffre que la plateforme ne fournit pas n'apparaît jamais. Plateforme inconnue
 *  de ce front : seulement les chiffres présents. */
export function cardMetrics(platform: string, values: Partial<Record<StatMetric, number | null | undefined>>,
  declared?: readonly string[] | null): { metric: Exclude<StatMetric, 'followers'>; label: string; value: number | null }[] {
  const list = declared && declared.length ? declared : isPlatform(platform) ? platformDef(platform).metrics : null
  return POST_METRICS
    .filter(m => (list ? list.includes(m) : values[m] != null))
    .map(m => ({ metric: m, label: METRIC_SHORT[m], value: values[m] ?? null }))
}

/** Chiffres MONTRÉS sur une carte de plateforme : ceux de cardMetrics, mais un chiffre pas encore relevé (null) n'est
 *  montré que pour les vues et les j'aime (« — ») ; commentaires, partages et enregistrements absents restent masqués,
 *  comme avant. Un chiffre que la plateforme ne fournit pas n'apparaît jamais. */
export function shownMetrics(platform: string, values: Partial<Record<StatMetric, number | null | undefined>>,
  declared?: readonly string[] | null): ReturnType<typeof cardMetrics> {
  return cardMetrics(platform, values, declared).filter(m => m.value != null || m.metric === 'views' || m.metric === 'likes')
}

/** Nature d'une vidéo relevée hors Chapote (pas de publication) : 'video' si elle a une miniature ou une durée
 *  (Facebook ne relève que des vidéos ; Threads ne donne une miniature qu'aux vidéos), sinon inconnue (null :
 *  mediaPreview décide, texte ou logo). */
export function fetchedKind(v: { thumbnail_url?: string | null; duration_sec?: number | null } | null | undefined): 'video' | null {
  return v && (v.thumbnail_url || v.duration_sec) ? 'video' : null
}

/** Aperçu du média d'une publication (fiche, cartes) :
 *  - 'video' : miniature + bouton lecture (comme aujourd'hui) ;
 *  - 'image' : l'image elle-même (/api/cm/posts/{id}/thumbnail rend l'image, ou la 1re d'un carrousel), sans
 *    bouton lecture ; `badge` « Image » / « Carrousel » ;
 *  - 'text' : pavé avec le début du texte (`excerpt`), jamais d'icône vidéo ;
 *  - 'logo' : rien à montrer (publication relevée sans image ni texte) : logo de la plateforme.
 *  `kind` inconnu : plateforme vidéo seulement (registre `kinds`) → 'video' ; sinon (Threads, Facebook) image si
 *  `thumb` est une vraie image, sinon texte, sinon logo. Vidéo relevée hors Chapote : passer d'abord par fetchedKind
 *  (sa miniature est celle d'une vidéo, pas une image). */
export interface MediaPreview { look: 'video' | 'image' | 'text' | 'logo'; badge: string | null; excerpt: string | null; playable: boolean }
export function mediaPreview(x: { kind?: string | null; platform?: string | null; thumb?: string | null; text?: string | null; itemCount?: number | null }): MediaPreview {
  const excerpt = textExcerpt(x.text)
  const k = x.kind
  if (k === 'image') return { look: 'image', badge: 'Image', excerpt, playable: false }
  if (k === 'carousel') return { look: 'image', badge: x.itemCount ? 'Carrousel · {n} éléments' : 'Carrousel', excerpt, playable: false }
  if (k === 'text') return { look: 'text', badge: 'Texte', excerpt, playable: false }
  if (k === 'video') return { look: 'video', badge: null, excerpt, playable: true }
  const videoOnly = x.platform && isPlatform(x.platform) ? platformDef(x.platform).kinds.every(v => v === 'video') : true
  if (videoOnly) return { look: 'video', badge: null, excerpt, playable: true }
  if (x.thumb) return { look: 'image', badge: null, excerpt, playable: false }
  if (excerpt) return { look: 'text', badge: null, excerpt, playable: false }
  return { look: 'logo', badge: null, excerpt: null, playable: false }
}
/** Début lisible d'un texte (sans hashtags de fin), 140 caractères au plus. */
export function textExcerpt(s: string | null | undefined, max = 140): string | null {
  const clean = (s || '').replace(/(\s#[^\s#]+)+\s*$/, '').replace(/\s+/g, ' ').trim()
  if (!clean) return null
  return clean.length > max ? `${clean.slice(0, max - 1).trimEnd()}…` : clean
}

/** Tous les textes (clés françaises) de ce module : i18n-en.test.ts vérifie qu'ils ont leur anglais commun. */
export const PLANNING_TEXTS: readonly string[] = [
  ...Object.values(LABEL), ...Object.values(WONT_LEAVE), ...Object.values(LEAVES_NOW), ...Object.values(METRIC_SHORT),
  '{list} et {last}', 'Impossible de l’annuler ensuite.', 'Publier maintenant ?', 'Annuler', 'Garder',
  'À faire seulement si vous avez déjà publié vous-même sur {platforms}.',
  'La publication programmée sur {platforms} est retirée : rien ne partira en double.',
  'Vous pourrez ajouter le lien dans la fiche.', 'Marquer comme publiée ?', 'Marquer publiée',
  'Le brouillon reste dans l’app {platforms} : supprimez-le vous-même.',
  'L’envoi déjà commencé sur {platforms} continue.',
  'Rien ne change sur {platforms} : vous ne pouvez pas modifier ces comptes.',
  'Rien n’est encore publié : la publication est supprimée.', 'Supprimer du planning ?',
  'Supprimer du planning', 'Elle disparaît du planning et des statistiques, pour de bon.',
  'Elle reste en ligne sur {platforms} : rien n’y est supprimé.',
  'Retirée du planning (toujours en ligne sur {platforms}).',
  'Publication supprimée du planning.', 'Envoi lancé sur {platforms}.', 'C’est noté : publié sur {platforms}.',
  'Plus rien ne partira sur {platforms}.', 'Déjà parti ou en cours d’envoi sur {platforms} : rien n’a changé là.',
  'Action interrompue : {message}', 'Image', 'Carrousel', 'Carrousel · {n} éléments', 'Texte',
  'Le reste de la publication, sur {platforms}, ne change pas.',
  'Elle vise aussi des comptes que vous ne gérez pas : rien n’y change.',
  'Plus rien ne part sur {platforms} : la publication attend dans Brouillons, à programmer plus tard ou à supprimer.',
  'Mettre en brouillon ?', 'Mise en brouillon : retrouvez-la dans Brouillons.',
]
