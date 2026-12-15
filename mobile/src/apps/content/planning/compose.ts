// Nouvelle publication : logique pure (mêmes règles que cm/src/apps/content/composer/ComposerPage.tsx).
// Options par plateforme, problèmes bloquants, corps de POST /api/cm/posts.
// Ce qui est propre à chaque plateforme (réglages de départ, options de l'API, problèmes, récapitulatif) est dans
// son entrée du registre (lib/platforms.ts, composer) ; ici les règles communes et l'aiguillage.
import type { Account, Asset, Config, Group, Platform, PostKind } from '../../../lib/api'
import { APP_PLATFORMS, appPlatform, platformOfKey, platformsWhere, type CommonChoices, type Composer, type CreatorState, type MediaFile, type Opts } from '../../../lib/platforms.ts'
import {
  THREADS_TEXT_KINDS, isThreadsTextKind, threadsKindLimits, threadsKindProblemTexts, threadsKindRecap, threadsKindTargetOptions, withoutOwnText,
  type ThreadsKindState,
} from './threads-kind.ts'
import { postBlockedReason } from '../../../core/socle/networks.ts'
import { POST_KIND_ORDER, POST_KINDS, kindAvailability, type KindAccount, type KindReason } from '../../../core/apps/content/composer/post-kinds.ts'
import { attachmentAccountProblems, attachmentProblem, isAttachmentKind, type AttachedFile } from './compose-files.ts'
import type { PickedVideo } from './compose-pickers'

export {
  FB_FORMAT_LABEL, THREADS_REPLY_CONTROLS, THREADS_REPLY_LABEL, TRIAL_MAX, YT_CATEGORIES, YT_PRIVACY,
  parseCollaborators, threadsLength, threadsText,
} from '../../../lib/platforms.ts'
export type { CreatorState, FacebookOpts, InstaOpts, Opts, ThreadsOpts, TikTokOpts, TrialVersion, YouTubeOpts } from '../../../lib/platforms.ts'

/** Réglages d'un compte d'une plateforme. Plateforme inconnue de l'app (serveur plus récent) : ceux d'Instagram,
 *  comme la dernière branche des anciens `if` (avant le registre). */
const composerOf = (p: string): Composer<Opts> => (appPlatform(p) ?? APP_PLATFORMS.instagram).composer
/** Plateforme d'une clé « tiktok:12 » (null si la clé ne commence pas par une plateforme connue) : registre partagé. */
export { platformOfKey }

// ——— Nature de la publication (vidéo, image, texte, carrousel, son) ———

/** Ce réseau accepte-t-il cette nature de publication ? Sans config.post_kinds (serveur plus ancien) : les natures
 *  du registre partagé (`kinds`). */
export function kindAllows(config: Pick<Config, 'post_kinds'> | null | undefined, kind: PostKind, platform: Platform): boolean {
  return (config?.post_kinds?.[kind] ?? platformsWhere(d => d.kinds.includes(kind))).includes(platform)
}
/** Natures de la grille, dans l'ordre du référentiel : la vidéo toujours, les autres dès qu'une plateforme les reçoit.
 *  Le son, la story, le document, le sondage, le texte long et le fil seulement si le serveur les annonce
 *  (config.post_kinds) : un serveur qui ne les connaît pas refuserait la publication. */
export function gridKinds(config: Pick<Config, 'post_kinds'> | null | undefined): PostKind[] {
  const announced = (k: PostKind) => !!config?.post_kinds?.[k]
  const needsServer = (k: PostKind) => k === 'audio' || isAttachmentKind(k) || isThreadsTextKind(k)
  const known: readonly PostKind[] = ['video', 'image', 'text', 'carousel', 'audio', 'story', 'document', ...THREADS_TEXT_KINDS]
  const receivers = (k: PostKind) => config?.post_kinds?.[k] ?? platformsWhere(d => d.kinds.includes(k))
  return POST_KIND_ORDER.filter(k => known.includes(k) && (k === 'video' || ((!needsServer(k) || announced(k)) && receivers(k).length > 0)))
}
/** Natures que la personne peut choisir : celles de la grille qu'un compte où elle publie reçoit. */
export function offeredKinds(config: Pick<Config, 'post_kinds'> | null | undefined, accounts: readonly KindAccount[]): PostKind[] {
  return gridKinds(config).filter(k => kindAvailability(k, accounts, config?.post_kinds).available)
}
export interface KindCard { kind: PostKind; off: boolean; reason: KindReason | null }
/** Cartes de la grille : natures de gridKinds, grisées hors de `offered` avec leur motif. `hide` retire les grisées,
 *  sauf la nature choisie : elle reste visible tant qu'elle est choisie. Comptes pas encore chargés (`offered` null) :
 *  aucune carte grisée ni retirée, sinon toutes le seraient le temps du chargement. */
export function kindCards(config: Pick<Config, 'post_kinds'> | null | undefined, accounts: readonly KindAccount[],
  offered: readonly PostKind[] | null, hide: boolean, value: PostKind): KindCard[] {
  return gridKinds(config)
    .map(kind => {
      const off = !!offered && !offered.includes(kind)
      return { kind, off, reason: off ? kindAvailability(kind, accounts, config?.post_kinds).reason : null }
    })
    .filter(c => !hide || !c.off || c.kind === value)
}
export const KIND_LABEL = Object.fromEntries(POST_KINDS.map(e => [e.kind, e.label])) as Record<PostKind, string>
/** Pourquoi ce compte ne peut pas recevoir cette nature de publication (ou null). */
export function kindProblem(config: Pick<Config, 'post_kinds'> | null | undefined, kind: PostKind, platform: Platform): string | null {
  if (kindAllows(config, kind, platform)) return null
  if (kind === 'carousel') return 'Carrousel : Threads seulement'   // texte figé (clé i18n), seul Threads en accepte
  if (kind === 'audio') return 'Son : podcast seulement'            // idem, seul le podcast en accepte
  if (kind === 'poll') return 'Sondage : Threads seulement'
  if (kind === 'long_text') return 'Texte long : Threads seulement'
  if (kind === 'thread') return 'Fil de posts : Threads seulement'
  if (kind === 'story') return 'Story : Instagram et Facebook seulement'
  if (kind === 'document') return 'Document : LinkedIn seulement'
  if (kind !== 'video' && kindAllows(config, 'audio', platform)) return 'Vidéo ou son seulement'
  return kind === 'video' ? 'Vidéo impossible' : 'Vidéo seulement'
}
/** Pourquoi ce compte ne peut pas recevoir cette nature (ou null) : Instagram géré par la routine ne publie que des
 *  Reels (photos, carrousels et stories demandent la connexion officielle), puis les natures de son réseau. */
export function accountKindProblem(config: Pick<Config, 'post_kinds'> | null | undefined, kind: PostKind, a: Pick<Account, 'platform' | 'mode'>): string | null {
  if (a.platform === 'instagram' && a.mode === 'routine' && kind !== 'video') return 'Reel seulement : compte géré par la routine'
  return kindProblem(config, kind, a.platform)
}
/** Nombre d'éléments d'un carrousel : de 2 à threads_carousel_max (20). */
export const carouselRange = (config: Pick<Config, 'threads_carousel_max'> | null | undefined): [number, number] => [2, config?.threads_carousel_max || 20]

/** Options de cible au format de l'API (brouillon préparé par l'assistant) → réglages de l'écran. */
export function fromApiOptions(k: string, v: Record<string, unknown>, base: Opts): Opts {
  return composerOf(platformOfKey(k) ?? '').fromApi(v, base)
}

export const accKey = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
export const CAPTION_MAX = 2200

export function defaults(a: Pick<Account, 'platform' | 'can_direct'>): Opts {
  return composerOf(a.platform).defaults(a)
}
/** Réglages communs de l'étape 1 (enfants, IA) recopiés dans ceux d'un compte, si son réseau les connaît. */
export function withCommon(platform: string, o: Opts, c: CommonChoices): Opts {
  const apply = appPlatform(platform)?.composer.applyCommon
  return apply ? apply(o, c) : o
}

/** Heure proposée : l'heure pile suivante. */
export function nextHour(now = new Date()): Date {
  const d = new Date(now.getTime() + 3600e3)
  d.setMinutes(0, 0, 0)
  return d
}

/** Créneaux de publication : tous les quarts d'heure (00, 15, 30, 45). */
export const SLOT_MIN = 15
/** Premier créneau possible : au moins 15 minutes après maintenant, arrondi au quart d'heure suivant. */
export function earliestSlot(now = new Date()): Date {
  const d = new Date(now.getTime() + SLOT_MIN * 60e3)
  const m = d.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  if (extra || d.getSeconds() || d.getMilliseconds()) d.setMinutes(m + (extra || (d.getSeconds() || d.getMilliseconds() ? SLOT_MIN : 0)), 0, 0)
  return d
}
/** Créneaux d'un jour, à partir du premier possible si c'est aujourd'hui. */
export function daySlots(day: Date, now = new Date()): Date[] {
  const start = new Date(day); start.setHours(0, 0, 0, 0)
  const min = earliestSlot(now).getTime(), out: Date[] = []
  for (let i = 0; i < (24 * 60) / SLOT_MIN; i++) {
    const d = new Date(start); d.setMinutes(i * SLOT_MIN)
    if (d.getDate() !== start.getDate()) break        // changement d'heure : pas de créneau du lendemain
    if (d.getTime() >= min) out.push(d)
  }
  return out
}
/** Ramène une heure sur un créneau valable : quart d'heure, et pas avant le premier créneau possible. */
export function toSlot(d: Date, now = new Date()): Date {
  const x = new Date(d)
  const m = x.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  x.setMinutes(m + extra, 0, 0)
  const min = earliestSlot(now)
  return x.getTime() < min.getTime() ? min : x
}

/** Compteurs de la légende. */
export const captionCount = (s: string) => ({ chars: s.length, tags: (s.match(/#/g) || []).length })

/** Comptes d'un groupe parmi ceux qu'on connaît. */
export function groupAccounts(g: Group, all: Account[]): Account[] {
  return all.filter(a => g.accounts.some(x => x.platform === a.platform && x.id === a.id))
}

/** Raison pour laquelle un compte ne peut pas être choisi (ou null). */
export const unavailable = (a: Pick<Account, 'can_publish' | 'needs_reconnect' | 'role' | 'can_post' | 'blocked_reason'>) =>
  a.role === 'viewer' ? 'Lecture seule'
    : postBlockedReason(a) ?? (!a.can_publish ? `Indisponible${a.needs_reconnect ? ' : à reconnecter' : ''}` : null)

/** Espace (propriétaire) où créer la publication : celui des comptes choisis ; `mixed` s'ils sont chez plusieurs propriétaires. */
export function postOrg(chosen: Pick<Account, 'org_id'>[], fallback: number | null): { org: number | null; mixed: boolean } {
  const orgs = new Set(chosen.map(a => (a.org_id === undefined ? fallback : a.org_id)))
  if (orgs.size > 1) return { org: fallback, mixed: true }
  return { org: orgs.size ? [...orgs][0] : fallback, mixed: false }
}

export interface ComposeState {
  /** Nature de la publication (absent : vidéo). */
  kind?: PostKind
  /** Le média est choisi : vidéo, image, ou les éléments du carrousel (toujours vrai pour un texte). */
  hasVideo: boolean
  /** Carrousel : nombre d'éléments choisis. */
  items?: number
  /** Légende commune (texte par défaut de Threads et Facebook). */
  caption?: string
  /** Taille du fichier envoyé depuis le téléphone (null : vidéo de la bibliothèque). */
  size: number | null
  /** Durée en secondes (null : inconnue). */
  duration: number | null
  /** Fichiers choisis sur le téléphone (vidéo, image ou éléments du carrousel), pour les formats refusés par un réseau. */
  files?: MediaFile[]
  title: string
  chosen: Account[]
  opts: Record<string, Opts>
  creators: Record<string, CreatorState | undefined>
  when: 'now' | 'at'
  at: Date
  sameTime: boolean
  times: Record<string, Date | undefined>
  /** Une image Instagram est envoyée à part (prioritaire sur l'instant choisi pour Instagram). */
  coverImage?: boolean
  /** Sondage, texte long ou fil : choix, texte long et suites, communs aux comptes Threads. */
  threads?: ThreadsKindState
}

/** Médias choisis à l'étape 1, un emplacement par nature ; `attachment` : fichier d'une story ou d'un document. */
export interface PickedMedia {
  video: PickedVideo | null; asset: Pick<Asset, 'duration_sec'> | null; image: PickedVideo | null; sound: PickedVideo | null
  items: PickedVideo[]; attachment: PickedVideo | null
}

/** Ce que l'état retient du média de la nature choisie : choisi ou non (toujours vrai pour un texte), taille du
 *  fichier du téléphone, durée, fichiers dont le format est contrôlé par réseau. */
export function mediaFacts(kind: PostKind, m: PickedMedia): Pick<ComposeState, 'hasVideo' | 'size' | 'duration' | 'files'> {
  if (kind === 'video') {
    return { hasVideo: !!m.video || !!m.asset, size: m.video ? m.video.size : null,
      duration: m.video ? m.video.duration : m.asset ? m.asset.duration_sec : null, files: m.video ? [m.video] : [] }
  }
  if (kind === 'carousel') return { hasVideo: m.items.length > 0, size: null, duration: null, files: m.items }
  if (kind === 'audio') return { hasVideo: !!m.sound, size: m.sound ? m.sound.size : null, duration: null, files: [] }
  const one = kind === 'image' ? m.image : isAttachmentKind(kind) ? m.attachment : null
  if (!one) return { hasVideo: kind !== 'image' && !isAttachmentKind(kind), size: null, duration: null, files: [] }
  return { hasVideo: true, size: one.size, duration: kind === 'image' ? null : one.duration, files: [one] }
}

type Fmt = (n: number) => string

/** Problèmes bloquants, en général puis par compte. */
export function problems(s: ComposeState, config: Config | null, now = Date.now(), fmtSize: Fmt = b => `${b} o`,
  fmtDuration: Fmt = sec => `${sec} s`, fmtNumber: Fmt = String): string[] {
  const p = stepProblems(s, config, now, fmtSize, fmtDuration, fmtNumber)
  return [...p.content.slice(0, 2), ...p.targets.slice(0, 2), ...p.content.slice(2), ...p.targets.slice(2), ...p.options]
}

/** Problèmes d'un compte (sans son nom), pour la fenêtre de validation et l'étape des réglages. */
export function accountProblems(a: Account, s: Pick<ComposeState, 'opts' | 'creators' | 'duration'> & Partial<Pick<ComposeState, 'kind' | 'caption' | 'title' | 'size' | 'files'>>,
  config: Config | null, fmtDuration: Fmt = sec => `${sec} s`, fmtSize: Fmt = b => `${b} o`): string[] {
  const k = accKey(a), o = s.opts[k]
  if (!o) return []
  const kind = s.kind || 'video'
  const kp = accountKindProblem(config, kind, a)
  if (kp) return [`${kp.charAt(0).toLowerCase()}${kp.slice(1)}.`]
  const file = attachedFile(s)
  // Une story part sans texte ni réglage : seul son fichier compte.
  const own = kind === 'story' ? [] : composerOf(a.platform).problems(withoutOwnText(a.platform, o, kind), { kind, caption: s.caption || '', title: s.title || '',
    size: s.size, duration: s.duration, files: s.files, creator: s.creators[k], longUploads: a.long_uploads, config, fmtDuration, fmtSize })
  return isAttachmentKind(kind) ? [...own, ...attachmentAccountProblems(kind, a.platform, file, fmtDuration, fmtSize)] : own
}

/** Fichier d'une story ou d'un document, tel que l'état le décrit (null : pas encore choisi). */
const attachedFile = (s: Partial<Pick<ComposeState, 'files' | 'size' | 'duration'>>): AttachedFile | null =>
  (s.files?.[0] ? { ...s.files[0], size: s.size ?? 0, duration: s.duration ?? null } : null)

/** Problèmes rangés par étape du parcours : 1 contenu, 2 comptes et heure, 3 réglages par réseau. */
export function stepProblems(s: ComposeState, config: Config | null, now = Date.now(), fmtSize: Fmt = b => `${b} o`,
  fmtDuration: Fmt = sec => `${sec} s`, fmtNumber: Fmt = String): { content: string[]; targets: string[]; options: string[] } {
  const content: string[] = [], targets: string[] = [], out: string[] = []
  const kind = s.kind || 'video'
  if (kind === 'carousel') {
    const [min, max] = carouselRange(config), n = s.items || 0
    if (n < min || n > max) content.push(`Choisissez de ${min} à ${max} images ou vidéos.`)
  } else if (isThreadsTextKind(kind)) {
    if (s.threads) content.push(...threadsKindProblemTexts(kind, s.caption || '', s.threads, threadsKindLimits(config), fmtNumber))
  } else if (isAttachmentKind(kind)) {
    const p = attachmentProblem(kind, attachedFile(s))
    if (p) content.push(p)
  } else if (!s.hasVideo && kind !== 'text') {
    content.push(kind === 'image' ? 'Choisissez une image.' : kind === 'audio' ? 'Choisissez un son (MP3 ou M4A).' : 'Choisissez une vidéo.')
  }
  if (!s.title.trim()) content.push('Donnez un titre à la publication.')
  if (!s.chosen.length) targets.push('Choisissez au moins un compte.')
  if (postOrg(s.chosen, null).mixed) targets.push('Choisissez des comptes d’un même propriétaire (une publication par propriétaire).')
  if ((kind === 'video' || kind === 'audio') && s.size != null && config && s.size > config.max_upload_bytes) {
    content.push(`${kind === 'audio' ? 'Son trop volumineux' : 'Vidéo trop volumineuse'} (${fmtSize(config.max_upload_bytes)} au plus).`)
  }
  const soon = (d: Date) => (d.getTime() < now - 60000 ? 'déjà passée' : d.getTime() < earliestSlot(new Date(now)).getTime() - 60000 ? 'trop proche (15 minutes d’avance au minimum)' : null)
  if (s.when === 'at' && s.sameTime && soon(s.at)) targets.push(soon(s.at) === 'déjà passée' ? "L'heure choisie est déjà passée." : `L'heure choisie est ${soon(s.at)}.`)
  for (const a of s.chosen) {
    const k = accKey(a), n = a.name || a.platform
    // Réseau qui n'accepte pas cette nature : à retirer dès l'étape des comptes.
    const kp = accountKindProblem(config, kind, a)
    if (kp) targets.push(`${n} : ${kp.charAt(0).toLowerCase()}${kp.slice(1)}.`)
    else for (const p of accountProblems(a, s, config, fmtDuration, fmtSize)) out.push(`${n} : ${p}`)
    const own = s.times[k]
    if (s.when === 'at' && !s.sameTime && own && soon(own)) targets.push(`${n} : l'heure choisie est ${soon(own)}.`)
  }
  return { content, targets, options: out }
}

/** Faut-il passer par l'étape des réglages ? Oui pour TikTok en publication directe (la visibilité se choisit
 *  toujours à la main, règles TikTok) ou si un compte a un réglage obligatoire à remplir ; sinon « Planifier » direct. */
export function needsOptions(chosen: Account[], opts: Record<string, Opts>): boolean {
  return chosen.some(a => {
    const o = opts[accKey(a)]
    return o ? composerOf(a.platform).needsOptions(o) : false
  })
}

/** Ordre des champs de date dans la langue (jour/mois/année) : ex. fr → d m y, en-US → m d y, ja → y m d. */
export function dateOrder(locale?: string): ('day' | 'month' | 'year')[] {
  try {
    const parts = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(new Date(2026, 10, 25))
    const order = parts.map(p => p.type).filter((t): t is 'day' | 'month' | 'year' => t === 'day' || t === 'month' || t === 'year')
    if (order.length === 3) return order
  } catch { /* Intl incomplet */ }
  return ['day', 'month', 'year']
}

/** Date complète en toutes lettres, dans la langue : « lundi 30 novembre 2026 à 19:10 ». */
export function longDate(d: Date, locale?: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d)
  } catch { return d.toString() }
}

/** Date construite depuis les 5 champs (null si invalide : 31 février, 25 h…). */
export function fromParts(p: { day: number; month: number; year: number; hour: number; minute: number }): Date | null {
  const d = new Date(p.year, p.month - 1, p.day, p.hour, p.minute, 0, 0)
  if ([p.day, p.month, p.year, p.hour, p.minute].some(x => !Number.isFinite(x))) return null
  if (d.getFullYear() !== p.year || d.getMonth() !== p.month - 1 || d.getDate() !== p.day || d.getHours() !== p.hour || d.getMinutes() !== p.minute) return null
  return d
}

/** Publication déjà prévue (ou publiée) sur un compte, vue depuis le calendrier. */
export interface Nearby { at: Date; title: string; minutes: number }

/** Pour chaque compte choisi : ses autres publications le même jour, et l'écart en minutes avec l'heure choisie. */
export function nearbyPosts(items: { kind: string; platform: string; account_id: number; at: string; title?: string | null; status?: string }[],
  chosen: Pick<Account, 'platform' | 'id'>[], timeOf: (k: string) => Date): Record<string, Nearby[]> {
  const out: Record<string, Nearby[]> = {}
  for (const a of chosen) {
    const k = accKey(a), t = timeOf(k)
    out[k] = items
      .filter(i => i.platform === a.platform && i.account_id === a.id && i.status !== 'failed' && i.status !== 'cancelled')
      .map(i => ({ at: new Date(i.at), title: i.title || 'Sans titre', minutes: Math.round(Math.abs(new Date(i.at).getTime() - t.getTime()) / 60000) }))
      .filter(x => x.at.toDateString() === t.toDateString())
      .sort((x, y) => x.at.getTime() - y.at.getTime())
  }
  return out
}

/** Comptes qui auront une autre publication à moins d'une heure de celle-ci. */
export const tooClose = (near: Record<string, Nearby[]>) => Object.keys(near).filter(k => near[k].some(x => x.minutes < 60))

/** Une cible de POST /posts. */
export function buildTarget(a: Account, o: Opts, s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'coverImage' | 'kind' | 'threads'>) {
  const k = accKey(a), kind = s.kind || 'video'
  const scheduled_at = s.when === 'now' ? null : (s.sameTime ? s.at : (s.times[k] || s.at)).toISOString()
  // Story : ni texte ni réglage, les réseaux n'en acceptent pas par leur API.
  const options = kind === 'story' ? {} : { ...composerOf(a.platform).toApi(withoutOwnText(a.platform, o, kind), { kind, coverImage: s.coverImage }),
    ...threadsKindTargetOptions(a.platform, kind, s.threads) }
  return { platform: a.platform, account_id: a.id, scheduled_at, options }
}

/** Corps de POST /api/cm/posts : vidéo, image ou son du téléphone (file_name + video_size), vidéo de la bibliothèque
 *  (asset_id), texte seul, sondage, texte long ou fil (video_size 0), ou éléments d'un carrousel (items). `kind` envoyé hors vidéo. */
export function buildBody(org: number | null, s: ComposeState & { caption: string; rights?: string; rightsNote?: string },
  media: { kind: 'file'; name: string; size: number } | { kind: 'asset'; id: number } | { kind: 'none' } | { kind: 'items'; items: { name: string; size: number }[] }) {
  const targets = s.chosen.map(a => buildTarget(a, s.opts[accKey(a)] || defaults(a), s))
  const rights = s.rights ? { rights: s.rights, ...(s.rightsNote?.trim() ? { rights_note: s.rightsNote.trim() } : {}) } : {}
  const kind = s.kind || 'video'
  const base = { org_id: org, title: s.title.trim(), caption: s.caption, ...rights, ...(kind !== 'video' ? { kind } : {}), targets }
  if (media.kind === 'asset') return { ...base, asset_id: media.id }
  if (media.kind === 'none') return { ...base, video_size: 0 }
  if (media.kind === 'items') return { ...base, items: media.items.map(i => ({ file_name: i.name, size: i.size })) }
  return { ...base, file_name: media.name, video_size: media.size }
}

/** Jour (AAAA-MM-JJ) à montrer dans le planning après l'envoi. */
export function landingDay(s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'chosen'>, now = new Date()): string {
  let d = now
  if (s.when === 'at') {
    const all = s.sameTime ? [s.at] : s.chosen.map(a => s.times[accKey(a)] || s.at)
    d = all.reduce((m, x) => (x < m ? x : m), all[0] || s.at)
  }
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** Nom de fichier : celui de la galerie, sinon tiré de l'adresse (avec une extension vidéo). */
export function fileNameOf(uri: string, fileName?: string | null, mime?: string | null): string {
  const raw = fileName || decodeURIComponent(uri.split('/').pop() || '') || 'video'
  if (/\.(mp4|mov|webm|m4v)$/i.test(raw)) return raw
  return `${raw.replace(/\.[^.]+$/, '')}.${mime === 'video/quicktime' ? 'mov' : mime === 'video/webm' ? 'webm' : 'mp4'}`
}

/** Nom d'une image : celui de la galerie, sinon tiré de l'adresse (extension .jpg ou .png). */
export function imageNameOf(uri: string, fileName?: string | null, mime?: string | null): string {
  const raw = fileName || decodeURIComponent(uri.split('/').pop() || '') || 'image'
  if (/\.(jpe?g|png)$/i.test(raw)) return raw
  return `${raw.replace(/\.[^.]+$/, '')}.${mime === 'image/png' ? 'png' : 'jpg'}`
}

/** Titre proposé à partir du nom de fichier. */
export const titleFromFile = (name: string) => name.replace(/\.[^.]+$/, '').slice(0, 100)

/** Ce qui partira sur un compte, ligne par ligne (fenêtre de validation avant de planifier). */
export function recapOf(a: Pick<Account, 'platform'>, o: Opts, common: { title: string; caption: string },
  extra: { privacyLabel?: (v: string) => string; coverImage?: boolean; fmtMs?: (ms: number) => string; kind?: PostKind
    threads?: ThreadsKindState; config?: Config | null; fmtNumber?: (n: number) => string; duration?: number | null } = {}): [string, string][] {
  const kind = extra.kind || 'video'
  if (kind === 'story') return [['Nature', 'Story (24 h, sans légende)']]
  const rows = composerOf(a.platform).recap(withoutOwnText(a.platform, o, kind), common, { ...extra, kind })
  if (kind === 'document') return [...rows, ['Titre du document', common.title.trim() || '—']]
  return a.platform === 'threads' && isThreadsTextKind(kind) && extra.threads
    ? threadsKindRecap(kind, rows, extra.threads, threadsKindLimits(extra.config), extra.fmtNumber) : rows
}
