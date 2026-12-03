// FICHIER COPIÉ depuis shared/cm-core/composer.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Réglages par réseau de la Nouvelle publication, communs au site (cm/src/composer/*.tsx : panneaux) et à l'app
// (mobile/src/features/planning/Panels.tsx, lib/platforms-ui.tsx) : types des réglages, listes d'options, réglages
// de départ, conversion vers et depuis les options de cible de l'API, réglages communs repris de l'étape 1,
// problèmes bloquants et récapitulatif (fenêtre de validation), règles pures des panneaux TikTok.
// Une entrée par plateforme du registre (COMPOSER_RULES : TypeScript refuse un oubli). Les panneaux eux-mêmes
// (JSX, React Native) restent dans chaque projet.
// Les phrases passent par le `t` de l'écran, avec des clés françaises écrites en littéral (dictionnaire commun,
// i18n-en-publication.ts) ; les libellés passés par variable sont listés dans COMPOSER_TEXTS.
// Les essais Instagram (fichiers) sont propres à chaque projet : File côté site, { uri, name, size } côté app. Ce
// module n'en lit que le nombre et le texte (InstaOpts<V>).
import type { CreatorInfo } from './api-accounts.ts'
import { facebookFormat, KIND_LABEL, linkOk, platformLimits, topicOk, type ComposeConfig } from './compose-kinds.ts'
import { frameTime } from './dates.ts'
import { TIKTOK_PRIVACY } from './format.ts'
import type { Translate } from './i18n.ts'
import { isPlatform, platformOfKey, threadsLength, type Platform, type PostKind } from './platforms.ts'

export type { ComposeConfig } from './compose-kinds.ts'

// ——— Types ———

/** Limite d'âge de l'étape 1 : '' = pas encore répondu (YouTube exige une réponse explicite). */
export type Kids = '' | 'yes' | 'no'
/** Réglages communs de l'étape 1, recopiés dans les réseaux qui les connaissent (YouTube, TikTok). */
export interface CommonChoices { kids: Kids; ai: boolean }
/** Options du créateur TikTok, relues à chaque choix du compte. CI : le CreatorInfo du projet. */
export type CreatorState<CI = CreatorInfo> = CI | 'loading' | { error: string }
/** Problème d'un compte dans les parcours d'inscription du site (chaque parcours a ses phrases). */
export type JourneyProblem = 'reading' | 'cannot_post' | 'privacy' | 'kids'
/** Options d'une cible telles que l'API les rend (brouillon de l'assistant, publication planifiée). */
export type ApiOptions = Record<string, unknown>

export interface TikTokOpts { mode: 'direct' | 'draft'; privacy: string; comment: boolean; duet: boolean; stitch: boolean
  commercial: boolean; yourBrand: boolean; branded: boolean; text: string
  /** Miniature : instant de la vidéo (ms) ; absent : TikTok choisit. */
  coverMs?: number | null
  /** Contenu généré par IA (étiquette TikTok). */
  aigc?: boolean }
export interface YouTubeOpts { title: string; description: string; privacy: string; kids: Kids; synthetic: boolean
  category: string; notify: boolean; tags: string }
/** Ce que ce module lit d'une version d'essai Instagram (le reste : fichiers propres à chaque projet). */
export interface TrialText { text: string }
export interface InstaOpts<V extends TrialText = TrialText> { text: string; feed: boolean
  /** Collaborateurs (pseudos séparés par virgules ou espaces) ; pas encore de champ sur le site. */
  collaborators?: string
  /** Couverture : instant de la vidéo (ms), sauf image envoyée à part ; absent : Instagram choisit. */
  coverMs?: number | null
  /** Reel d'essai (montré d'abord aux non-abonnés) : '' = Reel normal ; auto = partagé s'il marche. */
  trial?: '' | 'auto' | 'manual'
  /** Versions d'essai en plus de la principale. */
  versions?: V[] }
export type ReplyControl = 'everyone' | 'followers_only' | 'accounts_you_follow' | 'mentioned_only' | 'parent_post_author_only'
/** Threads : texte (500 caractères au plus), qui peut répondre, sujet, lien (texte seul), texte alternatif (image,
 *  carrousel), partage en story Instagram. */
export interface ThreadsOpts { text: string; reply: ReplyControl; topic: string; link: string; alt: string; igStory?: boolean }
/** Page Facebook : texte, titre et format d'une vidéo (auto = Reel de 3 à 90 s, sinon vidéo), lien d'un texte seul. */
export interface FacebookOpts { description: string; title: string; format: 'auto' | 'reel' | 'video'; link: string }
/** Réglages d'un compte, toutes plateformes. V : version d'essai Instagram du projet. */
export type Opts<V extends TrialText = TrialText> = TikTokOpts | YouTubeOpts | InstaOpts<V> | ThreadsOpts | FacebookOpts

// ——— Listes d'options (clés françaises, traduites par l'écran) ———

export const YT_CATEGORIES: [string, string][] = [['10', 'Musique'], ['22', 'Personnes et blogs'], ['24', 'Divertissement'], ['27', 'Éducation'], ['26', 'Vie pratique et style']]
export const YT_PRIVACY: [string, string][] = [['public', 'Publique'], ['unlisted', 'Non répertoriée'], ['private', 'Privée']]
/** Qui peut répondre sur Threads, dans l'ordre proposé. */
export const THREADS_REPLY_CONTROLS: readonly ReplyControl[] = ['everyone', 'followers_only', 'accounts_you_follow', 'mentioned_only', 'parent_post_author_only']
/** Libellés de « qui peut répondre » (aussi pour une publication déjà planifiée : indexé par la valeur de l'API). */
export const THREADS_REPLY_LABEL: Record<string, string> = {
  everyone: 'Tout le monde', followers_only: 'Vos abonnés', accounts_you_follow: 'Les profils que vous suivez',
  mentioned_only: 'Les profils mentionnés', parent_post_author_only: 'Personne (vous seul)',
}
/** Format d'une vidéo Facebook : choix du panneau de l'app et récapitulatif. */
export const FB_FORMAT_LABEL: Record<FacebookOpts['format'], string> = { auto: 'Reel de 3 à 90 s, sinon vidéo', reel: 'Reel', video: 'Vidéo classique' }
/** Valeurs du récapitulatif qui demandent encore un choix (la fenêtre de validation les marque). */
export const RECAP_TODO = ['à choisir', 'à indiquer', 'à préciser'] as const
/** Interactions TikTok, dans l'ordre des panneaux : [libellé, réglage, champ « coupé » du créateur]. */
export const TIKTOK_INTERACTIONS = [['Commentaires', 'comment', 'comment_disabled'], ['Duos', 'duet', 'duet_disabled'],
  ['Collages', 'stitch', 'stitch_disabled']] as const

/** Versions d'un Reel d'essai, la principale comprise (CM_IG_TRIAL_MAX côté serveur). */
export const TRIAL_MAX = 3
/** « Essais Instagram sans limite » (Administration → Utilisateurs) : le serveur n'a plus de plafond ; on en garde un
 *  raisonnable à l'écran (Instagram limite de toute façon le nombre de publications par jour). */
export const TRIAL_MAX_UNLIMITED = 10
export const trialMax = (config: Pick<ComposeConfig, 'features'> | null | undefined) =>
  (config?.features?.ig_trials_unlimited === true ? TRIAL_MAX_UNLIMITED : TRIAL_MAX)
/** Collaborateurs Instagram au plus. */
export const COLLABORATORS_MAX = 3
/** Liens au plus dans une publication Threads (texte et lien joint, comme l'API : threads.py LINKS_MAX). */
export const THREADS_LINKS_MAX = 5

// ——— Lecteurs tolérants des options de l'API ———

export const str = (x: unknown) => (typeof x === 'string' ? x : undefined)
export const bool = (x: unknown) => (typeof x === 'boolean' ? x : undefined)
export const num = (x: unknown) => (typeof x === 'number' ? x : undefined)
/** Pseudos des collaborateurs Instagram (séparés par virgules, points-virgules ou espaces, sans @, sans doublon). */
export const parseCollaborators = (s: string | null | undefined) => [...new Set((s || '').split(/[\s,;]+/).map(x => x.trim().replace(/^@/, '')).filter(Boolean))]
/** Texte qui partira sur Threads : le sien, sinon la légende commune, sinon le titre. */
export const threadsText = (o: Pick<ThreadsOpts, 'text'>, caption: string, title: string) => (o.text || caption || title).trim()
const topicOf = (s: string) => s.trim().replace(/^#/, '')

// ——— Règles TikTok des panneaux (Content Sharing Guidelines) ———

const brandedOn = (o: TikTokOpts | undefined) => !!(o?.mode === 'direct' && o.commercial && o.branded)
/** Changement demandé dans le panneau TikTok → changement à appliquer : décocher « contenu commercial » décoche
 *  votre marque et contenu de marque ; un contenu de marque ne peut pas rester en visibilité privée. */
export function tiktokPatch(o: TikTokOpts, change: Partial<TikTokOpts>): Partial<TikTokOpts> {
  if (change.commercial === false) return { ...change, commercial: false, yourBrand: false, branded: false }
  if (change.branded === true && o.privacy === 'SELF_ONLY') return { ...change, privacy: '' }
  return change
}
/** Cette visibilité est-elle permise ? Pas de « moi seulement » pour un contenu de marque. */
export const tiktokPrivacyAllowed = (o: TikTokOpts, level: string) => !(level === 'SELF_ONLY' && brandedOn(o))
/** Contenu de marque choisi en publication directe : la mention légale cite aussi la Branded Content Policy. */
export const tiktokBranded = (o: TikTokOpts | undefined) => brandedOn(o)
/** Étiquette que TikTok posera (clé française), ou null tant que la nature de la promotion n'est pas dite. */
export const tiktokBadge = (o: TikTokOpts): string | null =>
  (o.branded ? 'Votre vidéo sera étiquetée « Partenariat rémunéré ».' : o.yourBrand ? 'Votre vidéo sera étiquetée « Contenu promotionnel ».' : null)

// ——— Forme d'une entrée ———

type Fmt = (n: number) => string
type Row = [string, string]
/** Ce que les règles d'un compte lisent de la publication en cours. */
export interface ComposerCtx {
  kind: PostKind; caption: string; title: string
  /** Taille du fichier envoyé (image : limite du réseau) ; null : inconnue ou rien à envoyer. */
  size?: number | null
  /** Durée en secondes (null : inconnue). */
  duration: number | null
  /** Options du compte lues chez la plateforme (TikTok : creator info). */
  creator?: CreatorState
  config: ComposeConfig | null | undefined
  fmtDuration: Fmt; fmtSize: Fmt
  /** Une image de couverture est envoyée à part (Instagram, vidéo seulement). */
  hasCover?: boolean
}
export type ProblemCtx = Omit<ComposerCtx, 'hasCover'>
export type RecapCtx = Pick<ComposerCtx, 'kind' | 'caption' | 'title' | 'duration' | 'config' | 'hasCover'>

/** Règles d'un réseau. Méthodes : une entrée ComposerRules<TikTokOpts> vaut pour ComposerRules<Opts>. */
export interface ComposerRules<O> {
  /** Réglages de départ d'un compte choisi. */
  defaults(a: { can_direct?: boolean | null }): O
  /** Options de cible au format de l'API (brouillon de l'assistant) → réglages de l'écran. */
  fromApi(v: ApiOptions, base: O): O
  /** Réglages → options de la cible de POST /api/cm/posts (`coverImage` : image envoyée à part, vidéo seulement). */
  toApi(o: O, s: { kind: PostKind; coverImage?: boolean }): Record<string, unknown>
  /** Recopie les réglages communs de l'étape 1 (limite d'âge, contenu IA). */
  applyCommon?(o: O, c: CommonChoices): O
  /** Limite d'âge lue dans des options de l'API (brouillon de l'assistant). */
  kidsFromApi?(v: ApiOptions): 'yes' | 'no' | undefined
  /** Le réseau exige la limite d'âge (question de l'étape 1). */
  requiresKids?: boolean
  /** Options du créateur à lire à chaque choix du compte (creatorInfo). */
  needsCreatorInfo?: boolean
  /** L'étape des réglages est obligatoire (un choix à faire à la main). */
  needsSettings?(o: O | undefined): boolean
  /** Contenu de marque choisi (conditions du réseau à accepter). */
  branded?(o: O | undefined): boolean
  /** Problème du compte dans les parcours d'inscription du site. */
  journeyProblem?(o: O, ci: CreatorState | undefined): JourneyProblem | null
  /** Problèmes bloquants de ce compte (phrases traduites, sans le nom du compte). */
  problems(o: O, ctx: ProblemCtx, t: Translate): string[]
  /** Ce qui partira, ligne par ligne : [libellé, valeur], traduits. La nature d'abord. */
  recap(o: O, ctx: RecapCtx, t: Translate): Row[]
}

const yesNo = (b: boolean, t: Translate) => (b ? t('oui') : t('non'))
/** Miniature au récapitulatif : choisie par le réseau, ou l'image de la vidéo à l'instant choisi. */
const frameAt = (v: number | null | undefined, t: Translate) => (v == null ? t('choisie par le réseau') : t('image à {time}', { time: frameTime(v / 1000) }))
const nature = (kind: PostKind, t: Translate): Row => [t('Nature'), t(KIND_LABEL[kind])]
const privacyLabel = (v: string, t: Translate) => (TIKTOK_PRIVACY[v] ? t(TIKTOK_PRIVACY[v]) : v)

// ——— Les règles par réseau ———

const TIKTOK: ComposerRules<TikTokOpts> = {
  defaults: a => ({ mode: a.can_direct === false ? 'draft' : 'direct', privacy: '', comment: false, duet: false, stitch: false, commercial: false, yourBrand: false, branded: false, text: '' }),
  fromApi: (v, b) => ({ ...b, mode: v.mode === 'draft' ? 'draft' : b.mode, privacy: str(v.privacy_level) ?? b.privacy,
    comment: bool(v.allow_comment) ?? b.comment, duet: bool(v.allow_duet) ?? b.duet, stitch: bool(v.allow_stitch) ?? b.stitch,
    text: str(v.caption) ?? str(v.title) ?? b.text, coverMs: num(v.cover_timestamp_ms) ?? b.coverMs, aigc: bool(v.is_aigc) ?? b.aigc }),
  // Miniature arrondie : l'API attend des millisecondes entières (fromApi ou le curseur peuvent rendre un flottant).
  toApi: tk => ({
    mode: tk.mode, privacy_level: tk.mode === 'direct' ? tk.privacy : null, allow_comment: tk.comment, allow_duet: tk.duet,
    allow_stitch: tk.stitch, brand_organic: tk.commercial && tk.yourBrand, brand_content: tk.commercial && tk.branded,
    ...(tk.mode === 'direct' && tk.coverMs != null ? { cover_timestamp_ms: Math.round(tk.coverMs) } : {}),
    ...(tk.mode === 'direct' && tk.aigc ? { is_aigc: true } : {}),
    ...(tk.text.trim() ? { title: tk.text } : {}) }),
  applyCommon: (o, { ai }) => ({ ...o, aigc: ai }),
  needsCreatorInfo: true,
  // Publication directe : la visibilité se choisit toujours à la main (règles TikTok).
  needsSettings: o => o?.mode === 'direct',
  branded: tiktokBranded,
  journeyProblem: (o, ci) => {
    if (!ci || ci === 'loading') return 'reading'
    if ('error' in ci || !ci.can_post) return 'cannot_post'
    if (o.mode === 'direct' && !o.privacy) return 'privacy'
    return null
  },
  problems: (tk, { creator: ci, duration, fmtDuration }, t) => {
    const out: string[] = []
    if (ci === 'loading') out.push(t('options du compte en cours de lecture…'))
    else if (!ci || 'error' in ci) out.push(t('options du compte TikTok illisibles.'))
    else if (!ci.can_post) out.push(ci.message ? t(ci.message) : t('publication impossible sur ce compte.'))
    else {
      const max = Math.min(ci.creator?.max_video_post_duration_sec || 600, 600)
      if (duration != null && duration > max) out.push(t('vidéo trop longue ({max} au plus sur ce compte).', { max: fmtDuration(max) }))
      if (tk.mode === 'direct' && !tk.privacy) out.push(t('choisissez qui peut voir la vidéo.'))
      if (tk.mode === 'direct' && tk.commercial && !tk.yourBrand && !tk.branded) out.push(t("indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux."))
    }
    return out
  },
  recap: (tk, { kind, caption, title }, t) => {
    if (tk.mode === 'draft') return [nature(kind, t), [t('Mode'), t('brouillon dans l’app TikTok')], [t('Légende'), t('à écrire dans l’app')]]
    return [nature(kind, t), [t('Légende'), (tk.text || caption || title).trim() || '—'],
      [t('Visibilité'), tk.privacy ? privacyLabel(tk.privacy, t) : t('à choisir')],
      [t('Autorisés'), [tk.comment && t('commentaires'), tk.duet && t('duos'), tk.stitch && t('collages')].filter(Boolean).join(', ') || t('rien')],
      [t('Miniature'), frameAt(tk.coverMs, t)], [t('Contenu IA'), yesNo(!!tk.aigc, t)],
      ...(tk.commercial ? [[t('Contenu commercial'), [tk.yourBrand && t('votre marque'), tk.branded && t('contenu de marque')].filter(Boolean).join(' + ') || t('à préciser')] as Row] : [])]
  },
}

const kidsOf = (v: ApiOptions): 'yes' | 'no' | undefined => (typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : undefined)

const YOUTUBE: ComposerRules<YouTubeOpts> = {
  defaults: () => ({ title: '', description: '', privacy: 'public', kids: '', synthetic: false, category: '10', notify: true, tags: '' }),
  fromApi: (v, b) => ({ ...b, title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
    tags: Array.isArray(v.tags) ? (v.tags as unknown[]).map(String).join(', ') : b.tags, privacy: str(v.privacy_status) ?? b.privacy,
    kids: kidsOf(v) ?? b.kids, synthetic: bool(v.synthetic_media) ?? b.synthetic, category: str(v.category_id) ?? b.category }),
  toApi: y => ({
    ...(y.title.trim() ? { title: y.title.trim() } : {}), ...(y.description.trim() ? { description: y.description } : {}),
    tags: y.tags.split(',').map(s => s.trim()).filter(Boolean), privacy_status: y.privacy, made_for_kids: y.kids === 'yes',
    synthetic_media: y.synthetic, category_id: y.category, notify_subscribers: y.notify }),
  // Limite d'âge et contenu synthétique : ceux de l'étape 1.
  applyCommon: (o, { kids, ai }) => ({ ...o, kids, synthetic: ai }),
  kidsFromApi: kidsOf,
  requiresKids: true,
  // Limite d'âge pas encore dite : elle se choisit dans les réglages.
  needsSettings: o => !o?.kids,
  journeyProblem: o => (o.kids ? null : 'kids'),
  problems: (y, { duration, config }, t) => {
    const out: string[] = []
    if (!y.kids) out.push(t('indiquez si la vidéo est conçue pour les enfants.'))
    if (duration != null && duration > (config?.youtube_max_duration_sec || 180)) out.push(t('vidéo trop longue pour un Short (3 min au plus).'))
    return out
  },
  recap: (y, { kind, title, caption }, t) => {
    const yv = YT_PRIVACY.find(([v]) => v === y.privacy)?.[1]
    const yc = YT_CATEGORIES.find(([v]) => v === y.category)?.[1]
    return [nature(kind, t), [t('Titre'), (y.title || title).trim() || '—'], [t('Description'), (y.description || caption).trim() || '—'],
      [t('Visibilité'), yv ? t(yv) : y.privacy], [t('Catégorie'), yc ? t(yc) : y.category],
      [t('Pour les enfants'), y.kids ? yesNo(y.kids === 'yes', t) : t('à indiquer')], [t('Contenu IA'), yesNo(y.synthetic, t)],
      [t('Miniature'), t('choisie par YouTube')]]
  },
}

const INSTAGRAM: ComposerRules<InstaOpts> = {
  defaults: () => ({ text: '', feed: true, collaborators: '' }),
  fromApi: (v, b) => ({ ...b, text: str(v.caption) ?? b.text, feed: bool(v.share_to_feed) ?? b.feed, coverMs: num(v.thumb_offset_ms) ?? b.coverMs,
    trial: v.trial === 'auto' || v.trial === 'manual' ? v.trial : b.trial }),
  toApi: (i, s) => {
    const collaborators = parseCollaborators(i.collaborators)
    return { share_to_feed: i.feed,
      // Image envoyée à part : c'est elle la couverture, pas un instant de la vidéo (ms entières pour l'API).
      ...(i.coverMs != null && !s.coverImage ? { thumb_offset_ms: Math.round(i.coverMs) } : {}),
      ...(i.text.trim() ? { caption: i.text } : {}), ...(collaborators.length ? { collaborators } : {}),
      ...(i.trial ? { trial: i.trial } : {}) }
  },
  problems: (i, { duration, config }, t) => {
    const out: string[] = []
    if (duration != null && (duration < 3 || duration > (config?.instagram_max_duration_sec || 900))) out.push(t('un Reel dure de 3 s à 15 min.'))
    if (parseCollaborators(i.collaborators).length > COLLABORATORS_MAX) out.push(t('{max} collaborateurs au plus.', { max: COLLABORATORS_MAX }))
    return out
  },
  recap: (i, { kind, caption, hasCover }, t) => {
    const collab = parseCollaborators(i.collaborators)
    return [nature(kind, t), [t('Légende'), (i.text || caption).trim() || '—'], [t('Fil'), i.feed ? t('Reel + fil') : t('Reel seulement')],
      ...(collab.length ? [[t('Collaborateurs'), collab.map(x => `@${x}`).join(', ')] as Row] : []),
      [t('Couverture'), hasCover ? t('image envoyée à part') : frameAt(i.coverMs, t)],
      ...(i.trial ? [[t('Reel d’essai'), `${t('{n} version(s), montrées d’abord aux non-abonnés', { n: 1 + (i.versions || []).length })} · ${i.trial === 'auto' ? t('partage automatique s’il marche') : t('partage depuis Instagram')}`] as Row] : [])]
  },
}

const THREADS: ComposerRules<ThreadsOpts> = {
  defaults: () => ({ text: '', reply: 'everyone', topic: '', link: '', alt: '', igStory: false }),
  // Texte : le sien, sinon la légende de l'assistant ; « qui peut répondre » vérifié contre la liste.
  fromApi: (v, b) => {
    const rc = str(v.reply_control)
    return { ...b, text: str(v.text) ?? str(v.caption) ?? b.text, topic: str(v.topic_tag) ?? b.topic, link: str(v.link) ?? b.link,
      alt: str(v.alt_text) ?? b.alt, reply: rc && (THREADS_REPLY_CONTROLS as readonly string[]).includes(rc) ? rc as ReplyControl : b.reply,
      igStory: bool(v.crossreshare_to_ig) ?? b.igStory }
  },
  // « everyone » n'est pas envoyé : c'est la valeur par défaut de l'API (threads.py normalize_options).
  toApi: (th, { kind }) => ({ ...(th.text.trim() ? { text: th.text } : {}),
    ...(th.reply !== 'everyone' ? { reply_control: th.reply } : {}),
    ...(topicOf(th.topic) ? { topic_tag: topicOf(th.topic) } : {}),
    ...(kind === 'text' && th.link.trim() ? { link: th.link.trim() } : {}),
    ...((kind === 'image' || kind === 'carousel') && th.alt.trim() ? { alt_text: th.alt.trim() } : {}),
    ...(th.igStory ? { crossreshare_to_ig: true } : {}) }),
  problems: (th, { kind, size, duration, config, caption, title, fmtDuration, fmtSize }, t) => {
    const out: string[] = [], max = config?.threads_text_max || 500
    const text = threadsText(th, caption, title)
    if (threadsLength(text) > max) out.push(t('texte trop long ({max} caractères au plus, un emoji compte pour plusieurs).', { max }))
    // Liens comptés comme l'API : adresses différentes du texte, plus le lien joint.
    const links = new Set(text.match(/https?:\/\/\S+/g) || [])
    if (kind === 'text' && th.link.trim()) links.add(th.link.trim())
    if (links.size > THREADS_LINKS_MAX) out.push(t('{max} liens au plus par publication.', { max: THREADS_LINKS_MAX }))
    if (!topicOk(th.topic)) out.push(t('sujet invalide (50 caractères au plus, sans point ni « & »).'))
    if (kind === 'text' && !linkOk(th.link)) out.push(t('lien invalide (adresse complète, commençant par https://).'))
    const maxSec = config?.threads_max_duration_sec || 300
    if (kind === 'video' && duration != null && duration > maxSec) out.push(t('vidéo trop longue ({max} au plus sur Threads).', { max: fmtDuration(maxSec) }))
    const maxImg = platformLimits('threads', config).imageMax!
    if (kind === 'image' && size != null && size > maxImg) out.push(t('image trop lourde ({max} au plus sur Threads).', { max: fmtSize(maxImg) }))
    return out
  },
  recap: (th, { kind, caption, title }, t) => [nature(kind, t), [t('Texte'), threadsText(th, caption, title) || '—'],
    [t('Qui peut répondre'), t(THREADS_REPLY_LABEL[th.reply] || THREADS_REPLY_LABEL.everyone)],
    ...(topicOf(th.topic) ? [[t('Sujet'), topicOf(th.topic)] as Row] : []),
    ...(kind === 'text' && th.link.trim() ? [[t('Lien'), th.link.trim()] as Row] : []),
    ...((kind === 'image' || kind === 'carousel') && th.alt.trim() ? [[t('Texte alternatif'), th.alt.trim()] as Row] : []),
    ...(th.igStory ? [[t('Story Instagram'), yesNo(true, t)] as Row] : [])],
}

const FACEBOOK: ComposerRules<FacebookOpts> = {
  defaults: () => ({ description: '', title: '', format: 'auto', link: '' }),
  // Texte : le sien, sinon la légende de l'assistant.
  fromApi: (v, b) => ({ ...b, description: str(v.description) ?? str(v.caption) ?? b.description, title: str(v.title) ?? b.title,
    link: str(v.link) ?? b.link, format: v.format === 'reel' || v.format === 'video' || v.format === 'auto' ? v.format : b.format }),
  // « auto » n'est pas envoyé : c'est la valeur par défaut de l'API (facebook.py normalize_options).
  toApi: (fb, { kind }) => ({ ...(fb.description.trim() ? { description: fb.description } : {}),
    ...(kind === 'video' && fb.format !== 'auto' ? { format: fb.format } : {}),
    ...(kind === 'video' && fb.title.trim() ? { title: fb.title.trim() } : {}),
    ...(kind === 'text' && fb.link.trim() ? { link: fb.link.trim() } : {}) }),
  problems: (fb, { kind, size, duration, config, caption, fmtDuration, fmtSize }, t) => {
    const out: string[] = [], max = config?.facebook_description_max || 5000
    const text = fb.description || caption
    // Longueur mesurée comme l'API : texte tel quel (sans retirer les espaces), en caractères Unicode (len de Python).
    if (Array.from(text).length > max) out.push(t('texte trop long ({max} caractères au plus).', { max }))
    if (kind === 'text' && !text.trim() && !fb.link.trim()) out.push(t('écrivez un texte ou donnez un lien.'))
    if (kind === 'text' && !linkOk(fb.link)) out.push(t('lien invalide (adresse complète, commençant par https://).'))
    const reelMax = config?.facebook_reel_max_sec || 90
    if (kind === 'video' && fb.format === 'reel' && duration != null && (duration < 3 || duration > reelMax))
      out.push(t('un Reel Facebook dure de 3 s à {max}.', { max: fmtDuration(reelMax) }))
    const maxImg = platformLimits('facebook', config).imageMax!
    if (kind === 'image' && size != null && size > maxImg) out.push(t('image trop lourde ({max} au plus sur Facebook).', { max: fmtSize(maxImg) }))
    return out
  },
  // Format : celui qui partira vraiment (automatique : Reel ou vidéo classique selon la durée).
  recap: (fb, { kind, duration, config, caption }, t) => {
    const f = facebookFormat(fb.format, duration, config?.facebook_reel_max_sec || 90)
    return [nature(kind, t), [t('Texte'), (fb.description || caption).trim() || '—'],
      ...(kind === 'video' ? [[t('Format'), t(f ? FB_FORMAT_LABEL[f] : FB_FORMAT_LABEL.auto)] as Row] : []),
      ...(kind === 'video' && fb.title.trim() ? [[t('Titre'), fb.title.trim()] as Row] : []),
      ...(kind === 'text' && fb.link.trim() ? [[t('Lien'), fb.link.trim()] as Row] : [])]
  },
}

/** Les règles de chaque réseau. */
export const COMPOSER_RULES: Record<Platform, ComposerRules<Opts>> = {
  tiktok: TIKTOK, youtube: YOUTUBE, instagram: INSTAGRAM, threads: THREADS, facebook: FACEBOOK,
}

/** Règles d'une plateforme reçue du serveur. Plateforme inconnue (serveur plus récent) : celles d'Instagram, comme la
 *  dernière branche des anciens `if` de l'app. V : version d'essai Instagram du projet (les règles ne créent jamais
 *  de version et n'en lisent que le texte : la conversion de type est sûre). */
export function composerRules<V extends TrialText = TrialText>(p: string): ComposerRules<Opts<V>> {
  return (isPlatform(p) ? COMPOSER_RULES[p] : COMPOSER_RULES.instagram) as ComposerRules<Opts<V>>
}

/** Réglages d'un compte → options de la cible de POST /api/cm/posts (aussi les parcours du site). */
export function optionsToApi(a: { platform: string }, o: Opts, s: { kind: PostKind; coverImage?: boolean } = { kind: 'video' }): Record<string, unknown> {
  return composerRules(a.platform).toApi(o, s)
}

/** Options de cible au format de l'API (clé « plateforme:id » du brouillon) → réglages de l'écran. */
export function optionsFromApi<V extends TrialText>(key: string, v: ApiOptions, base: Opts<V>): Opts<V> {
  return composerRules<V>(platformOfKey(key) ?? '').fromApi(v, base)
}

/** Libellés passés par variable (listes, valeurs à choisir) : le test du dictionnaire commun les vérifie. */
export const COMPOSER_TEXTS: readonly string[] = [
  ...Object.values(KIND_LABEL), ...YT_CATEGORIES.map(c => c[1]), ...YT_PRIVACY.map(p => p[1]), ...Object.values(THREADS_REPLY_LABEL),
  ...Object.values(FB_FORMAT_LABEL), ...RECAP_TODO, ...TIKTOK_INTERACTIONS.map(i => i[0]),
  'Votre vidéo sera étiquetée « Partenariat rémunéré ».', 'Votre vidéo sera étiquetée « Contenu promotionnel ».',
]
