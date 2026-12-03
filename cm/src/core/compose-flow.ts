// FICHIER COPIÉ depuis shared/cm-core/compose-flow.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Parcours de la Nouvelle publication, commun au site (cm/src/pages/Composer.tsx, protocut/Schedule.tsx) et à l'app
// (mobile/src/app/new.tsx) : problèmes bloquants rangés par étape (contenu, comptes et heure, réglages), étape des
// réglages obligatoire ou non, espace de la publication, comptes qu'on ne peut pas choisir, corps de POST
// /api/cm/posts, jour à montrer après l'envoi, reprise d'un brouillon de l'assistant et réglages de départ.
// Les règles par réseau sont dans composer.ts, celles du contenu dans compose-kinds.ts.
// Restent propres à chaque projet : l'envoi des fichiers et des versions d'essai Instagram (File côté site, fichiers
// du téléphone côté app), l'heure proposée par défaut, la règle d'heure trop proche (compose-dates.ts : leadIssue sur
// le site, slotIssue dans l'app) et les phrases des problèmes rendus en codes (FlowIssue).
import type { Account } from './api-accounts.ts'
import type { Group } from './api-groups.ts'
import { kindProblem, mediaLimits, mediaProblems, mediaProblemText, type ComposeConfig, type FileLike } from './compose-kinds.ts'
import type { TimeIssue } from './compose-dates.ts'
import { composerRules, optionsFromApi, type ApiOptions, type CommonChoices, type CreatorState, type Kids, type Opts, type TrialText } from './composer.ts'
import { dayKey } from './dates.ts'
import type { Translate } from './i18n.ts'
import { PLATFORM_LABEL, isPlatform, platformOfKey, type PostKind } from './platforms.ts'
import type { Rights } from './types.ts'

/** Ce que ce module lit d'un compte. */
export type ComposeAccount = Pick<Account, 'platform' | 'id'> & Partial<Pick<Account, 'name' | 'org_id' | 'can_direct'>>
const key = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
/** Nom d'un compte dans les phrases : le sien, sinon celui de sa plateforme. */
export const accountLabel = (a: { platform: string; name?: string | null }) => a.name || (isPlatform(a.platform) ? PLATFORM_LABEL[a.platform] : a.platform)

/** La publication en cours. */
export interface ComposeState<V extends TrialText = TrialText> {
  /** Nature de la publication (absent : vidéo). */
  kind?: PostKind
  /** Nature vidéo : la vidéo est choisie (fichier ou bibliothèque). */
  hasVideo: boolean
  /** Nature image : l'image choisie. */
  image?: FileLike | null
  /** Nature carrousel : les éléments choisis. */
  items?: readonly FileLike[]
  /** Légende commune (texte par défaut de Threads et Facebook). */
  caption?: string
  /** Taille de la vidéo envoyée (null : vidéo de la bibliothèque, rien à envoyer). */
  size: number | null
  /** Durée de la vidéo en secondes (null : inconnue). */
  duration: number | null
  title: string
  chosen: ComposeAccount[]
  opts: Record<string, Opts<V>>
  creators: Record<string, CreatorState | undefined>
  when: 'now' | 'at'
  at: Date
  sameTime: boolean
  times: Record<string, Date | undefined>
  /** Une image Instagram est envoyée à part (couverture d'une vidéo). */
  coverImage?: boolean
  /** Limite d'âge de l'étape 1. */
  kids?: Kids
}

type Fmt = (n: number) => string
/** Problème dit avec les mots de chaque projet : heure refusée (de toute la publication, ou d'un compte), limite
 *  d'âge pas encore dite. */
export type FlowIssue = { code: TimeIssue; account?: string } | { code: 'kids_missing' }
export interface FlowDeps {
  t: Translate; fmtSize: Fmt; fmtDuration: Fmt
  /** Règle d'heure du projet (compose-dates.ts : slotIssue, leadIssue). */
  timeIssue: (d: Date) => TimeIssue | null
  /** Phrase d'un problème rendu en code. */
  say: (issue: FlowIssue) => string
  /** Nom d'un compte dans les phrases (par défaut : accountLabel). */
  accountName?: (a: ComposeAccount) => string
}
export interface StepProblems { content: string[]; targets: string[]; options: string[] }

/** Octets à envoyer : la vidéo, l'image, ou tous les éléments du carrousel (le serveur les additionne). */
export function uploadSize(s: Pick<ComposeState, 'kind' | 'size' | 'image' | 'items'>): number {
  const kind = s.kind || 'video'
  if (kind === 'carousel') return (s.items || []).reduce((n, f) => n + f.size, 0)
  if (kind === 'image') return s.image?.size || 0
  return kind === 'video' ? s.size || 0 : 0
}

/** Contexte des règles d'un compte (problèmes, récapitulatif). */
function ctxOf(s: ComposeState, k: string, config: ComposeConfig | null | undefined, d: Pick<FlowDeps, 'fmtSize' | 'fmtDuration'>) {
  const kind = s.kind || 'video'
  return { kind, caption: s.caption || '', title: s.title, size: kind === 'image' ? s.image?.size ?? null : kind === 'video' ? s.size : null,
    duration: kind === 'video' ? s.duration : null, creator: s.creators[k], config, fmtDuration: d.fmtDuration, fmtSize: d.fmtSize }
}

/** Problèmes d'un compte (sans son nom) : nature refusée par son réseau, sinon les règles de son réseau. */
export function accountProblems(a: ComposeAccount, s: ComposeState, config: ComposeConfig | null | undefined, d: Pick<FlowDeps, 't' | 'fmtSize' | 'fmtDuration'>): string[] {
  const k = key(a), o = s.opts[k]
  const kp = kindProblem(config?.post_kinds, s.kind || 'video', a.platform, d.t)
  if (kp) return [kp]
  if (!o) return []
  return composerRules(a.platform).problems(o, ctxOf(s, k, config, d), d.t)
}

/** Ce qui partira sur un compte, ligne par ligne (fenêtre de validation). */
export function accountRecap(a: ComposeAccount, s: ComposeState, config: ComposeConfig | null | undefined, t: Translate): [string, string][] {
  const o = s.opts[key(a)]
  const kind = s.kind || 'video'
  return o ? composerRules(a.platform).recap(o, { kind, caption: s.caption || '', title: s.title, duration: kind === 'video' ? s.duration : null,
    config, hasCover: kind === 'video' && !!s.coverImage }, t) : []
}

/** Problèmes bloquants rangés par étape du parcours : 1 contenu, 2 comptes et heure, 3 réglages par réseau (dans
 *  l'ordre du site). */
export function stepProblems(s: ComposeState, config: ComposeConfig | null | undefined, d: FlowDeps): StepProblems {
  const { t } = d, name = d.accountName || accountLabel
  const content: string[] = [], targets: string[] = [], options: string[] = []
  const kind = s.kind || 'video'
  if (kind === 'video' && !s.hasVideo) content.push(t('Choisissez une vidéo.'))
  const limits = mediaLimits(config)
  for (const m of mediaProblems(kind, s.image, s.items || [], limits)) content.push(mediaProblemText(m, limits, t, d.fmtSize))
  if (!s.title.trim()) content.push(t('Donnez un titre à la publication.'))
  // Taille envoyée : la vidéo, l'image ou la somme des éléments du carrousel (routers/cm.py refuse au-delà, 413).
  if (config && uploadSize(s) > config.max_upload_bytes) {
    const max = d.fmtSize(config.max_upload_bytes)
    content.push(kind === 'image' ? t('Image trop volumineuse ({max} au plus).', { max })
      : kind === 'carousel' ? t('Carrousel trop volumineux ({max} au plus).', { max }) : t('Vidéo trop volumineuse ({max} au plus).', { max }))
  }

  if (!s.chosen.length) targets.push(t('Choisissez au moins un compte.'))
  if (postOrg(s.chosen, null).mixed) targets.push(t('Choisissez des comptes d’un même propriétaire (une publication par propriétaire).'))
  const same = s.when === 'at' && s.sameTime ? d.timeIssue(s.at) : null
  if (same) targets.push(d.say({ code: same }))
  for (const a of s.chosen) {
    const k = key(a), n = name(a)
    // Réseau qui n'accepte pas cette nature : à retirer dès l'étape des comptes.
    const kp = kindProblem(config?.post_kinds, kind, a.platform, t)
    if (kp) targets.push(t('{account} : {problem}', { account: n, problem: kp }))
    else for (const p of accountProblems(a, s, config, d)) options.push(t('{account} : {problem}', { account: n, problem: p }))
    const own = s.when === 'at' && !s.sameTime ? s.times[k] : undefined
    const issue = own ? d.timeIssue(own) : null
    if (issue) targets.push(d.say({ code: issue, account: n }))
  }
  // Limite d'âge : seulement pour une vidéo (YouTube ne publie que des vidéos ; pour une autre nature, kindProblem
  // demande déjà de retirer le compte, et l'app ne montre la question qu'aux vidéos).
  if (kind === 'video' && !s.kids && requiresKids(s.chosen)) targets.push(d.say({ code: 'kids_missing' }))
  return { content, targets, options }
}

/** Un des comptes choisis exige la limite d'âge (question de l'étape 1 : YouTube). */
export const requiresKids = (chosen: readonly { platform: string }[]) => chosen.some(a => !!composerRules(a.platform).requiresKids)

/** Faut-il passer par l'étape des réglages ? Oui si un réseau a un choix à faire à la main (TikTok en publication
 *  directe : la visibilité ; YouTube : la limite d'âge pas encore dite) ou si un compte a un problème à régler. */
export function needSettings<A extends ComposeAccount, V extends TrialText>(chosen: readonly A[], opts: Record<string, Opts<V>>,
  problemsOf: (a: A) => readonly string[]): boolean {
  return chosen.some(a => !!composerRules<V>(a.platform).needsSettings?.(opts[key(a)])) || chosen.some(a => problemsOf(a).length > 0)
}

/** Espace (propriétaire) où créer la publication : celui des comptes choisis ; `mixed` s'ils sont chez plusieurs
 *  propriétaires (une publication par propriétaire). `org_id` absent : l'espace par défaut. */
export function postOrg(chosen: readonly Pick<ComposeAccount, 'org_id'>[], fallback: number | null): { org: number | null; mixed: boolean } {
  const orgs = new Set(chosen.map(a => (a.org_id === undefined ? fallback : a.org_id)))
  if (orgs.size > 1) return { org: fallback, mixed: true }
  return { org: orgs.size ? [...orgs][0] : fallback, mixed: false }
}

/** Raison pour laquelle un compte ne peut pas être choisi (clé française, traduite par l'écran), ou null. */
export const unavailable = (a: Pick<Account, 'can_publish' | 'needs_reconnect'> & Partial<Pick<Account, 'role'>>): string | null =>
  (!a.can_publish ? (a.needs_reconnect ? 'Indisponible : à reconnecter' : 'Indisponible') : a.role === 'viewer' ? 'Lecture seule' : null)

// ——— Corps de POST /api/cm/posts ———

export interface CreateTarget { platform: string; account_id: number; scheduled_at: string | null; options: Record<string, unknown> }
/** Corps de POST /api/cm/posts (variant_of : version d'essai ; ref : publication repérée par une routine). */
export interface CreatePostBody {
  org_id: number | null; title: string; caption: string; kind?: Exclude<PostKind, 'video'>
  rights?: Rights; rights_note?: string; draft?: true; targets: CreateTarget[]
  asset_id?: number; file_name?: string; video_size?: number; items?: { file_name: string; size: number }[]
  variant_of?: number; ref?: string
}
/** Contenu de la publication : un fichier envoyé ensuite par morceaux, une vidéo de la bibliothèque, rien (texte
 *  seul) ou les éléments d'un carrousel. */
export type BodyMedia = { kind: 'file'; name: string; size: number } | { kind: 'asset'; id: number } | { kind: 'none' }
  | { kind: 'items'; items: readonly { name: string; size: number }[] }

/** Heure d'envoi d'un compte : maintenant (null), l'heure commune, ou la sienne. */
const sendAt = (k: string, s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times'>) =>
  (s.when === 'now' ? null : (s.sameTime ? s.at : (s.times[k] || s.at)).toISOString())

/** Une cible de POST /posts. Image de couverture à part : seulement pour une vidéo. */
export function buildTarget(a: ComposeAccount, o: Opts, s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'coverImage' | 'kind'>): CreateTarget {
  const k = key(a), kind = s.kind || 'video'
  return { platform: a.platform, account_id: a.id, scheduled_at: sendAt(k, s),
    options: composerRules(a.platform).toApi(o, { kind, coverImage: kind === 'video' && !!s.coverImage }) }
}

/** Corps de POST /api/cm/posts. `kind` envoyé hors vidéo ; droits seulement s'ils sont précisés (note sans espaces
 *  autour, seulement si elle n'est pas vide) ; `draft` : rien ne part, la publication attend dans Brouillons. */
export function buildBody(org: number | null, s: ComposeState & { caption: string; rights?: Rights | '' | null; rightsNote?: string },
  media: BodyMedia, extra: { draft?: boolean } = {}): CreatePostBody {
  const targets = s.chosen.map(a => buildTarget(a, s.opts[key(a)] || composerRules(a.platform).defaults(a), s))
  const note = s.rightsNote?.trim()
  const kind = s.kind || 'video'
  const base: CreatePostBody = { org_id: org, title: s.title.trim(), caption: s.caption,
    ...(s.rights ? { rights: s.rights, ...(note ? { rights_note: note } : {}) } : {}),
    ...(kind !== 'video' ? { kind } : {}), ...(extra.draft ? { draft: true as const } : {}), targets }
  if (media.kind === 'asset') return { ...base, asset_id: media.id }
  if (media.kind === 'none') return { ...base, video_size: 0 }
  if (media.kind === 'items') return { ...base, items: media.items.map(i => ({ file_name: i.name, size: i.size })) }
  return { ...base, file_name: media.name, video_size: media.size }
}

/** Jour (AAAA-MM-JJ) à montrer dans le planning après l'envoi : le plus tôt des comptes. */
export function landingDay(s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'chosen'>, now = new Date()): string {
  if (s.when !== 'at') return dayKey(now)
  const all = s.sameTime ? [s.at] : s.chosen.map(a => s.times[key(a)] || s.at)
  return dayKey(all.reduce((m, x) => (x < m ? x : m), all[0] || s.at))
}

// ——— Réglages de départ, brouillon de l'assistant ———

/** Réglages de départ d'un compte choisi, avec les réglages communs de l'étape 1. */
export function initialOpts<V extends TrialText = TrialText>(a: ComposeAccount, common: CommonChoices): Opts<V> {
  const r = composerRules<V>(a.platform), d = r.defaults(a)
  return r.applyCommon ? r.applyCommon(d, common) : d
}

/** Réglages communs de l'étape 1 recopiés dans les réglages de chaque compte qui les connaît. */
export function applyCommonAll<V extends TrialText>(opts: Record<string, Opts<V>>, common: CommonChoices): Record<string, Opts<V>> {
  return Object.fromEntries(Object.entries(opts).map(([k, v]) => {
    const apply = composerRules<V>(platformOfKey(k) ?? '').applyCommon
    return [k, apply ? apply(v, common) : v]
  }))
}

/** Autre vidéo : les miniatures choisies (instants de l'ancienne vidéo) sont oubliées. */
export function forgetCovers<V extends TrialText>(opts: Record<string, Opts<V>>): Record<string, Opts<V>> {
  return Object.fromEntries(Object.entries(opts).map(([k, v]) => [k, 'coverMs' in v ? { ...v, coverMs: null } : v]))
}

/** Le compte a des options à lire chez sa plateforme dès qu'il est choisi (TikTok : creator info). */
export const creatorInfoNeeded = (a: { platform: string }) => !!composerRules(a.platform).needsCreatorInfo

/** Réglages communs d'un brouillon de l'assistant : limite d'âge lue chez le premier réseau qui la demande ; contenu IA
 *  seulement si une des options le dit. */
export function commonFromProposal(options: Record<string, ApiOptions> | null | undefined): { kids?: 'yes' | 'no'; ai?: true } {
  const out: { kids?: 'yes' | 'no'; ai?: true } = {}
  for (const [k, v] of Object.entries(options || {})) {
    const kids = composerRules(platformOfKey(k) ?? '').kidsFromApi?.(v)
    if (kids && !out.kids) out.kids = kids
    if (v.is_aigc === true || v.synthetic_media === true) out.ai = true
  }
  return out
}

/** Réglages préparés par l'assistant, posés sur ceux des comptes déjà choisis. */
export function applyProposalOptions<V extends TrialText>(cur: Record<string, Opts<V>>, options: Record<string, ApiOptions> | null | undefined): Record<string, Opts<V>> {
  const next = { ...cur }
  for (const [k, v] of Object.entries(options || {})) if (next[k]) next[k] = optionsFromApi(k, v, next[k])
  return next
}

/** Comptes d'un groupe parmi ceux qu'on connaît. */
export function groupAccounts<A extends { platform: string; id: number }>(g: Pick<Group, 'accounts'>, all: readonly A[]): A[] {
  return all.filter(a => g.accounts.some(x => x.platform === a.platform && x.id === a.id))
}
