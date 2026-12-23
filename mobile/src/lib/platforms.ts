// Registre des plateformes de l'app : ce qui est propre à l'app pour chaque plateforme (couleurs du thème, logo,
// textes de connexion et de mise à niveau, messages privés, réglages du Composer, fiche de publication…).
// Ce qui est commun avec le site (ordre, nom, routes, capacités, liens de profil) vient du registre partagé
// (src/core/socle/platforms.ts, copie de shared/cm-core/socle/platforms.ts), ré-exporté ici.
//
// Ajouter une plateforme dans l'app : une entrée dans le registre partagé (shared/cm-core/socle/platforms.ts), une entrée
// dans APP_PLATFORMS ci-dessous (TypeScript refuse une plateforme oubliée) et une entrée dans PLATFORM_UI
// (lib/platforms-ui.tsx : panneau d'options du Composer, mentions, carte de la fiche du compte).
// L'ordre d'affichage est toujours celui du registre partagé (PLATFORM_IDS), jamais celui des clés ci-dessous.
//
// Même forme que le registre du site (cm/src/platforms.ts, CM_PLATFORMS) : color, logo, publishedLink (variante du
// projet seulement), connectHint / unavailable / reconnectHint / hideHintWhenFirst, kindLabel, upgrade { title, short,
// line, text }, statsPending, replyInApp, drafts, dm, sheet { ownLabel, diffs, edit, manualTexts } ; mêmes accès :
// appPlatform(p) (≈ cmPlatform), publishedLinkOf, et du registre partagé can, isPlatformWith, platformOfKey.
// Différences propres à l'app : textes en clés (traduits à l'écran ; ceux du site sont des fonctions qui appellent t()),
// logo en données et réglages du Composer ici, composants dans lib/platforms-ui.tsx (ce fichier tourne sous Node).
//
// Fichier PUR (testé avec Node, importé par apps/*/*/logic.ts, apps/content/planning/compose.ts et sheet.ts) :
// pas de React Native ni de traduction ici. Les textes sont des clés françaises, traduites par l'écran (t()).
import type { Account, Config, CreatorInfo } from './api'
import { PLATFORM_IDS, isPlatform, platformDef, platformsWhere, threadsLength, type Platform, type PostKind } from '../core/socle/platforms.ts'
import { EPISODE_PROBLEM_TEXT, EPISODE_TYPE_LABEL, EPISODE_TYPES, TITLE_MAX, episodeProblems, type EpisodeType } from '../core/apps/content/composer/podcast.ts'
import { threadsKindDetails } from '../core/apps/content/composer/threads-kinds.ts'
import {
  YT_TITLE_MAX, categoryLabel, defaults as youtubeDefaults, fromApi as youtubeFromApi, isLongVideo, toApi as youtubeToApi, visibilityChoices,
  visibilityLabel, youtubeProblems, type LongUploads, type YouTubeFormat, type YouTubeOpts,
} from '../core/socle/youtube.ts'

export * from '../core/socle/platforms.ts'
export { YT_CATEGORIES } from '../core/socle/youtube.ts'
export type { YouTubeOpts }

// ——— Réglages du Composer : types et listes d'options (repris par compose.ts et Panels.tsx) ———

export interface TikTokOpts { mode: 'direct' | 'draft'; privacy: string; comment: boolean; duet: boolean; stitch: boolean
  commercial: boolean; yourBrand: boolean; branded: boolean; text: string
  /** Miniature : instant de la vidéo (ms) ; absent : TikTok choisit. */
  coverMs?: number | null
  /** Contenu généré par IA (étiquette TikTok). */
  aigc?: boolean
  /** Photo ou carrousel : musique ajoutée par TikTok. */
  music?: boolean }
/** Photo seule ou carrousel : publication de photos sur TikTok (ni duo, ni collage, ni miniature). */
export const isTikTokPhoto = (kind: PostKind | undefined) => kind === 'image' || kind === 'carousel'
export const TIKTOK_PHOTO_MAX = 35
/** Version d'essai Instagram en plus de la principale : vidéo (vide = celle de l'étape 1), couverture, légende. */
export interface TrialVersion { video: { uri: string; name: string; size: number } | null; cover: { uri: string; mime: string } | null; text: string }
export interface InstaOpts { text: string; feed: boolean; collaborators: string
  /** Couverture : instant de la vidéo (ms), sauf image envoyée à part ; absent : Instagram choisit. */
  coverMs?: number | null
  /** Reel d'essai (montré d'abord aux non-abonnés) : '' = Reel normal ; auto = partagé s'il marche. */
  trial?: '' | 'auto' | 'manual'; versions?: TrialVersion[] }
/** Versions d'un Reel d'essai, la principale comprise (CM_IG_TRIAL_MAX côté serveur). */
export const TRIAL_MAX = 3
/** Threads : texte (500 caractères au plus), qui peut répondre, sujet, lien (publication texte). */
export interface ThreadsOpts { text: string; replyControl: string; topicTag: string; link: string; igStory?: boolean }
/** Page Facebook : description, titre (vidéo), format (auto = Reel de 3 à 90 s, sinon vidéo), lien (publication texte). */
export interface FacebookOpts { description: string; title: string; format: 'auto' | 'reel' | 'video'; link: string }
/** Podcast : épisode de l'émission. Numéros gardés en texte tels que saisis ; `explicit` vide : le réglage de
 *  l'émission. */
export interface PodcastOpts { title: string; description: string; episode: string; season: string; type: EpisodeType; explicit: '' | 'yes' | 'no' }
/** Profil LinkedIn : texte (3 000 caractères au plus), qui peut voir la publication, texte alternatif (image), lien avec
 *  aperçu (texte), durée du sondage. */
export interface LinkedInOpts { text: string; visibility: LinkedInVisibility; alt: string; link?: string; linkTitle?: string; linkDescription?: string
  pollDuration?: LinkedInPollDuration }
export type LinkedInPollDuration = 'ONE_DAY' | 'THREE_DAYS' | 'SEVEN_DAYS' | 'FOURTEEN_DAYS'
export const LINKEDIN_POLL_DURATIONS: [LinkedInPollDuration, string][] = [['ONE_DAY', '1 jour'], ['THREE_DAYS', '3 jours'], ['SEVEN_DAYS', '1 semaine'], ['FOURTEEN_DAYS', '2 semaines']]
export const LINKEDIN_POLL_QUESTION_MAX = 140
export type LinkedInVisibility = 'PUBLIC' | 'CONNECTIONS'
export type Opts = TikTokOpts | YouTubeOpts | InstaOpts | ThreadsOpts | FacebookOpts | PodcastOpts | LinkedInOpts
type OptsOf = { tiktok: TikTokOpts; youtube: YouTubeOpts; instagram: InstaOpts; threads: ThreadsOpts; facebook: FacebookOpts; podcast: PodcastOpts
  linkedin: LinkedInOpts }
export type CreatorState = CreatorInfo | 'loading' | { error: string }

export const THREADS_REPLY_CONTROLS = ['everyone', 'accounts_you_follow', 'mentioned_only', 'parent_post_author_only', 'followers_only'] as const
export const THREADS_REPLY_LABEL: Record<string, string> = {
  everyone: 'Tout le monde', accounts_you_follow: 'Les profils que vous suivez', mentioned_only: 'Les profils mentionnés',
  parent_post_author_only: 'Vous seulement', followers_only: 'Vos abonnés',
}
export const FB_FORMAT_LABEL: Record<FacebookOpts['format'], string> = { auto: 'Reel si 3 à 90 s, sinon vidéo', reel: 'Reel', video: 'Vidéo classique' }
export const LINKEDIN_VISIBILITY_LABEL: Record<LinkedInVisibility, string> = { PUBLIC: 'Tout le monde', CONNECTIONS: 'Vos relations' }
const extOf = (name: string) => (/\.([a-z0-9]+)$/i.exec(name)?.[1] || '').toLowerCase()
// Le type MIME du sélecteur prime ; sans lui, l'extension du nom.
const isWebp = (f: MediaFile) => (f.mime ? f.mime === 'image/webp' : extOf(f.name) === 'webp')
const isVideoMedia = (f: MediaFile) => (f.mime ? f.mime.startsWith('video/') : ['mp4', 'mov', 'm4v', 'webm', '3gp', 'mkv'].includes(extOf(f.name)))
const isMp4 = (f: MediaFile) => (f.mime ? f.mime === 'video/mp4' : extOf(f.name) === 'mp4')
/** Format des fichiers refusé par LinkedIn : WebP, vidéo dans un carrousel, vidéo autre que MP4. */
export function linkedinFileProblems(kind: PostKind, files: readonly MediaFile[] | undefined): string[] {
  const out: string[] = [], list = files || []
  if (kind === 'video' && list.some(f => isVideoMedia(f) && !isMp4(f))) out.push(`vidéo MP4 seulement sur LinkedIn.`)
  if (kind === 'carousel' && list.some(isVideoMedia)) out.push(`images seulement dans un carrousel LinkedIn (pas de vidéo).`)
  if ((kind === 'image' || kind === 'carousel') && list.some(isWebp)) out.push(`image JPEG, PNG ou GIF seulement sur LinkedIn (pas de WebP).`)
  return out
}
/** Texte qui partira sur LinkedIn : le sien, sinon la légende commune, sinon le titre. */
export const linkedinText = (o: Pick<LinkedInOpts, 'text'>, caption: string, title: string) => (o.text || caption || title).trim()
/** Facebook : format d'une vidéo déjà planifiée (fiche de publication ; libellés plus courts que FB_FORMAT_LABEL). */
export const FACEBOOK_FORMAT: Record<string, string> = { auto: 'Automatique', reel: 'Reel', video: 'Vidéo classique' }
/** Visibilités YouTube du Composer : la sortie est l'heure de la cible, pas une visibilité « planifiée ». */
export const YT_PRIVACY = visibilityChoices(true)
/** Format d'une vidéo YouTube (clé i18n) : celui choisi, sinon vidéo longue au-delà de la limite des Shorts. */
export const youtubeFormat = (duration: number | null | undefined, config?: Config | null, format?: YouTubeFormat) =>
  (isLongVideo(duration, config, format) ? 'Vidéo' : 'Short')

/** Pseudos des collaborateurs Instagram (séparés par virgules ou espaces, sans @). */
export const parseCollaborators = (s: string) => [...new Set(s.split(/[\s,;]+/).map(x => x.trim().replace(/^@/, '')).filter(Boolean))]
/** Texte qui partira sur Threads : le sien, sinon la légende commune, sinon le titre. */
export const threadsText = (o: Pick<ThreadsOpts, 'text'>, caption: string, title: string) => (o.text || caption || title).trim()
const httpsOk = (v: string) => !v.trim() || /^https:\/\/\S+\.\S+$/i.test(v.trim())
/** Numéro d'épisode ou de saison saisi : null s'il est vide (NaN s'il n'est pas un nombre : refusé par episodeProblems). */
export const episodeNumber = (s: string): number | null => (s.trim() ? Number(s.trim()) : null)
/** Options d'épisode telles que l'API les reprend (titre et description : sinon ceux de la publication). */
const podcastDraft = (o: PodcastOpts, title: string, caption: string) => ({
  title: o.title || title, description: o.description || caption || title,
  episode_number: episodeNumber(o.episode), season_number: episodeNumber(o.season), episode_type: o.type,
})

// Valeur brute de la fiche, sans traduction : groupée à la française, comme le reste des textes de ce fichier.
const frNumber = new Intl.NumberFormat('fr-FR')

/** Sondage, texte long ou fil de posts Threads : choix, extrait et longueur, nombre de suites. */
function threadsKindRows(o: Record<string, unknown>): [string, string][] {
  const d = threadsKindDetails(o)
  const out: [string, string][] = []
  if (d.choices) out.push(['Choix du sondage', d.choices.map((c, i) => `${i + 1}. ${c}`).join(' · ')])
  if (d.longText) {
    if (d.longText.excerpt) out.push(['Texte long', d.longText.excerpt])
    out.push(['Longueur du texte long', `${frNumber.format(d.longText.length)} / ${frNumber.format(d.longText.max)}`])
  }
  if (d.suites !== undefined) out.push(['Suites du fil', String(d.suites)])
  return out
}

// ——— Forme d'une entrée ———

type Fmt = (n: number) => string
type Row = [string, string]
/** Options d'une cible telles que l'API les rend (brouillon de l'assistant, publication planifiée). */
type ApiOptions = Record<string, unknown>

/** Ce que les règles d'un compte lisent de la publication en cours (problèmes bloquants). */
export interface ProblemContext {
  kind: PostKind; caption: string; title: string; size: number | null | undefined; duration: number | null
  /** Options du compte lues chez la plateforme (TikTok : creator info ; YouTube : vidéos de plus de 15 min permises). */
  creator: CreatorState | undefined; longUploads?: LongUploads
  config: Config | null; fmtDuration: Fmt; fmtSize: Fmt
  /** Fichiers choisis (la vidéo, l'image ou les éléments du carrousel) : nom et type MIME quand le sélecteur le donne ;
   *  absent : rien à contrôler sur le format. */
  files?: readonly MediaFile[]
}
/** Fichier choisi sur le téléphone, tel que le sélecteur le décrit. */
export interface MediaFile { name: string; mime?: string | null }
/** Réglages communs de l'étape 1, recopiés dans les réseaux qui les connaissent. */
export interface CommonChoices { kids: '' | 'yes' | 'no'; ai: boolean }
export interface RecapExtra { privacyLabel?: (v: string) => string; coverImage?: boolean; fmtMs?: (ms: number) => string; kind: PostKind
  duration?: number | null; config?: Config | null }

/** Réglages d'un compte dans le Composer (logique pure ; le panneau est dans lib/platforms-ui.tsx). Méthodes : un
 *  Composer<TikTokOpts> vaut pour un Composer<Opts>. */
export interface Composer<O> {
  /** Réglages de départ. */
  defaults(a: Pick<Account, 'platform' | 'can_direct'>): O
  /** Options au format de l'API (brouillon préparé par l'assistant) → réglages de l'écran. */
  fromApi(v: ApiOptions, base: O): O
  /** Options de la cible de POST /api/cm/posts. */
  toApi(o: O, s: { kind: PostKind; coverImage?: boolean }): Record<string, unknown>
  /** Problèmes bloquants de ce compte (sans son nom). */
  problems(o: O, s: ProblemContext): string[]
  /** Faut-il passer par l'étape des réglages ? (un réglage obligatoire à remplir à la main) */
  needsOptions(o: O): boolean
  /** Ce qui partira, ligne par ligne (fenêtre de validation). */
  recap(o: O, common: { title: string; caption: string }, extra: RecapExtra): Row[]
  /** Recopie les réglages communs de l'étape 1 (enfants, IA) dans ceux du compte. */
  applyCommon?(o: O, c: CommonChoices): O
  /** Le réseau exige de dire si la vidéo est conçue pour les enfants (question de l'étape 1, relue d'un brouillon). */
  asksKids?: boolean
  /** Lire les options du compte chez la plateforme (creatorInfo) dès qu'il est choisi. */
  needsCreatorInfo?: boolean
}

/** Logo 24×24 décrit en données (rendu par ui/PlatformLogo.tsx avec react-native-svg), dans l'ordre de dessin. */
export interface LogoArt {
  gradient?: { id: string; cx: string; cy: string; r: string; stops: [string, string][] }
  parts: ['rect' | 'circle' | 'path', Record<string, string>][]
}

export interface AppPlatform<O = Opts> {
  /** Couleur de la plateforme dans le thème (c.tiktok…), clair et sombre (≠ teintes du site). */
  color: { light: string; dark: string }
  logo: LogoArt
  /** Lien d'une publication faite à la main, quand celui du registre partagé ne convient pas à l'app (Facebook). */
  publishedLink?: { pattern: RegExp; example: string }

  // Connexion (clés i18n)
  /** Astuce sous la plateforme dans le choix « Connecter un compte ». */
  connectHint: string
  /** Astuce masquée à la toute première connexion (écran vide). */
  hideHintWhenFirst: boolean
  /** Astuce aussi montrée pendant la reconnexion en lot. */
  reconnectHint: boolean
  /** Module éteint par le serveur. */
  unavailable: string
  /** Le retour OAuth s'ouvre dans l'app (lien Android /<plateforme>/callback). Garder cohérent avec les intent
   *  filters de mobile/app.json, qui ne sont pas générés. */
  appCallback: boolean
  /** Ce qu'est le compte quand le nom de la plateforme ne suffit pas (« Page Facebook »). */
  kindLabel: string | null
  /** Nouvelles permissions à accepter (missing_scopes) : titre de la carte d'activité (avec {platform}), son texte
   *  court, la ligne « À traiter » de l'écran Comptes et le texte de la fiche du compte. */
  upgrade: { title: string; short: string; line: string; text: string }
  /** Note sous l'état du compte (fiche) d'après /config (TikTok : chiffres pas encore ouverts). */
  statsPending?: (config: Config) => string | null
  /** Action principale d'un commentaire quand l'API ne permet pas d'y répondre : ouvrir la vidéo dans l'app. */
  replyInApp?: string
  /** Brouillons à terminer dans l'app de la plateforme (capacité `inboxDrafts` du registre partagé) : libellé du
   *  filtre et des événements de l'écran Activité. */
  drafts?: { label: string }

  /** Messages privés (plateformes `dm` du registre partagé). */
  dm?: {
    /** Interlocuteur : nom affiché ('name', Messenger) ou @pseudo ('at'). */
    handle: 'name' | 'at'
    /** Fenêtre de réponse de 24 h dépassée. */
    windowText: string
    /** Écrire depuis l'app de la plateforme. */
    app?: { label: string; url: (who: string) => string }
    /** Libellé du choix de compte quand tous les comptes de messages sont de cette plateforme. */
    accountsLabel?: string
  }
  /** Vignette paysage (fiche vidéo). */
  landscape?: (v: { duration_sec?: number | null }) => boolean

  /** Fiche d'une publication planifiée. */
  sheet: {
    /** Libellé du texte propre (textKey du registre partagé) quand il diffère du texte commun. */
    ownLabel: string
    /** Lignes propres à la plateforme, après le texte propre. */
    diffs: (o: ApiOptions, item: { status?: string }) => Row[]
    /** Texte modifiable (editKey du registre partagé) ; `locked` : il ne se modifie pas (brouillon TikTok). */
    edit: { label: string; max: number; multiline: boolean; locked?: (o: ApiOptions) => boolean }
    /** Textes à copier pour publier soi-même. */
    manualTexts: (o: ApiOptions, common: string, withTags: (s: string) => string) => Row[]
  }
  composer: Composer<O>
}

// ——— Textes partagés par plusieurs entrées ———

const META_UNAVAILABLE = 'Connexion officielle bientôt (validation Meta)'
const MODULE_UNAVAILABLE = 'Module indisponible'
const UPGRADE = {
  title: '{platform} : nouvelles permissions', short: 'commentaires et messages depuis Chapote',
  line: 'Nouvelles permissions : lire et répondre aux commentaires et messages depuis Chapote.',
}
/** Fiche du compte, réseau sans texte propre (Threads ; TikTok n'a jamais de permission à ajouter, même repli). */
const THREADS_UPGRADE_TEXT = 'Threads demande de nouvelles permissions pour ce profil (publications ou réponses). Reconnectez-le et acceptez-les : rien d’autre ne change.'

const str = (x: unknown) => (typeof x === 'string' ? x : undefined)
const bool = (x: unknown) => (typeof x === 'boolean' ? x : undefined)
const num = (x: unknown) => (typeof x === 'number' ? x : undefined)
const yes = (b: boolean) => (b ? 'oui' : 'non')
const coverText = (v: number | null | undefined, extra: RecapExtra) =>
  (v == null ? 'choisie par le réseau' : `image à ${extra.fmtMs ? extra.fmtMs(v) : `${(v / 1000).toFixed(2)} s`}`)
/** Threads et Facebook : texte propre (ou commun) puis lien, à copier. */
const textAndLink = (label: string, key: 'text' | 'description') => (o: ApiOptions, common: string, withTags: (s: string) => string): Row[] => {
  const own = String(o[key] || common || '').trim()
  const out: Row[] = own ? [[label, withTags(own)]] : []
  if (o.link) out.push(['Lien', String(o.link)])
  return out
}

/** Note de musique du logo TikTok (dessinée trois fois, décalée). */
const TIKTOK_NOTE = 'M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z'

// ——— Le registre ———

export const APP_PLATFORMS: { [P in Platform]: AppPlatform<OptsOf[P]> } = {
  tiktok: {
    color: { light: '#1d1d1f', dark: '#f5f5f7' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: '#111' }],
        ['path', { d: TIKTOK_NOTE, fill: '#25F4EE', transform: 'translate(-.6 -.5)' }],
        ['path', { d: TIKTOK_NOTE, fill: '#FE2C55', transform: 'translate(.6 .5)' }],
        ['path', { d: TIKTOK_NOTE, fill: '#fff' }],
      ],
    },
    connectHint: 'Pour connecter un autre compte, connectez-vous d’abord à ce compte sur tiktok.com dans le navigateur du téléphone.',
    hideHintWhenFirst: true, reconnectHint: true, unavailable: MODULE_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: { ...UPGRADE, line: 'Nouvelles permissions : profil et statistiques du compte.', short: 'profil et statistiques du compte',
      text: 'TikTok peut maintenant donner à Chapote le profil et les statistiques de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.' },
    statsPending: config => (config.tiktok_stats ? null
      : 'Statistiques TikTok : elles s’afficheront après la validation de l’accès aux chiffres par TikTok, puis une reconnexion des comptes.'),
    replyInApp: 'Répondre dans TikTok',
    drafts: { label: 'À terminer dans TikTok' },
    sheet: {
      ownLabel: 'Légende',
      diffs: (o, item) => [
        ...(o.mode === 'draft' && item.status !== 'INBOX' ? [['Envoi', 'Brouillon dans l’app TikTok'] as Row] : []),
        ...(o.mode !== 'draft' && o.cover_image ? [['Miniature', 'image importée, ajoutée à la fin de la vidéo'] as Row] : []),
      ],
      edit: { label: 'Légende', max: 2200, multiline: true, locked: o => o.mode === 'draft' },
      manualTexts: (o, common, withTags) => { const own = String((o.title || o.caption) || common || '').trim(); return own ? [['Légende', withTags(own)]] : [] },
    },
    composer: {
      defaults: a => ({ mode: a.can_direct === false ? 'draft' : 'direct', privacy: '', comment: false, duet: false, stitch: false, commercial: false, yourBrand: false, branded: false, text: '' }),
      fromApi: (v, b: TikTokOpts): TikTokOpts => ({ ...b, mode: v.mode === 'draft' ? 'draft' : b.mode, privacy: str(v.privacy_level) ?? b.privacy,
        comment: bool(v.allow_comment) ?? b.comment, duet: bool(v.allow_duet) ?? b.duet, stitch: bool(v.allow_stitch) ?? b.stitch,
        text: str(v.caption) ?? str(v.title) ?? b.text, coverMs: num(v.cover_timestamp_ms) ?? b.coverMs, aigc: bool(v.is_aigc) ?? b.aigc,
        music: bool(v.auto_add_music) ?? b.music }),
      toApi: (t: TikTokOpts, s) => ({
        mode: t.mode, privacy_level: t.mode === 'direct' ? t.privacy : null, allow_comment: t.comment,
        ...(isTikTokPhoto(s.kind) ? (t.mode === 'direct' && t.music ? { auto_add_music: true } : {}) : { allow_duet: t.duet, allow_stitch: t.stitch }),
        brand_organic: t.commercial && t.yourBrand, brand_content: t.commercial && t.branded,
        ...(t.mode === 'direct' && !isTikTokPhoto(s.kind) && t.coverMs != null ? { cover_timestamp_ms: Math.round(t.coverMs) } : {}),
        ...(t.mode === 'direct' && !isTikTokPhoto(s.kind) && s.coverImage ? { cover_image: true } : {}),
        ...(t.mode === 'direct' && t.aigc ? { is_aigc: true } : {}),
        ...(t.text.trim() ? { title: t.text } : {}) }),
      problems: (t: TikTokOpts, s) => {
        const out: string[] = [], ci = s.creator
        if (ci === 'loading') out.push(`options du compte en cours de lecture…`)
        else if (!ci || 'error' in ci) out.push(`options du compte TikTok illisibles.`)
        else if (!ci.can_post) out.push(`${ci.message || 'publication impossible sur ce compte.'}`)
        else {
          const max = Math.min(ci.creator?.max_video_post_duration_sec || 600, 600)
          const photo = isTikTokPhoto(s.kind)
          if (!photo && s.duration != null && s.duration > max) out.push(`vidéo trop longue (${s.fmtDuration(max)} au plus sur ce compte).`)
          if (s.kind === 'carousel' && s.files?.some(isVideoMedia)) out.push(`photos seulement dans un carrousel TikTok (pas de vidéo).`)
          if (t.mode === 'direct' && !t.privacy) out.push(photo ? `choisissez qui peut voir la publication.` : `choisissez qui peut voir la vidéo.`)
          if (t.mode === 'direct' && t.commercial && !t.yourBrand && !t.branded) out.push(`indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux.`)
        }
        return out
      },
      // Publication directe : la visibilité se choisit toujours à la main (règles TikTok).
      needsOptions: (t: TikTokOpts) => t.mode === 'direct',
      recap: (t: TikTokOpts, common, extra) => {
        if (t.mode === 'draft') return [['Mode', 'brouillon dans l’app TikTok'], ['Légende', 'à écrire dans l’app']]
        const photo = isTikTokPhoto(extra.kind)
        const allow = [t.comment && 'commentaires', !photo && t.duet && 'duos', !photo && t.stitch && 'collages'].filter(Boolean).join(', ')
        return [
          ['Légende', (t.text || common.caption || common.title).trim() || '—'],
          ['Visibilité', t.privacy ? (extra.privacyLabel ? extra.privacyLabel(t.privacy) : t.privacy) : 'à choisir'],
          ['Autorisés', allow || 'rien'],
          photo ? ['Musique', yes(!!t.music)] : ['Miniature', extra.coverImage ? 'image importée, ajoutée à la fin de la vidéo' : coverText(t.coverMs, extra)],
          ['Contenu IA', yes(!!t.aigc)],
          ...(t.commercial ? [['Contenu commercial', [t.yourBrand && 'votre marque', t.branded && 'contenu de marque'].filter(Boolean).join(' + ') || 'à préciser'] as Row] : []),
        ]
      },
      applyCommon: (o: TikTokOpts, c) => ({ ...o, aigc: c.ai }),
      needsCreatorInfo: true,
    },
  },

  youtube: {
    color: { light: '#ff0033', dark: '#ff4d6a' },
    logo: {
      parts: [
        ['rect', { x: '1', y: '4.5', width: '22', height: '15', rx: '4.5', fill: '#FF0033' }],
        ['path', { d: 'M10 8.6v6.8l5.8-3.4z', fill: '#fff' }],
      ],
    },
    connectHint: 'Pour une chaîne de marque, choisissez-la sur l’écran Google qui s’ouvre.',
    hideHintWhenFirst: false, reconnectHint: false, unavailable: MODULE_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: {
      title: 'YouTube : nouvelle permission', short: 'commentaires depuis Chapote',
      line: 'Nouvelle permission : lire et répondre aux commentaires YouTube depuis Chapote.',
      text: 'Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.',
    },
    // Au-delà de 3 minutes : une vidéo classique (paysage), pas un Short.
    landscape: v => isLongVideo(v.duration_sec),
    sheet: {
      ownLabel: 'Description',
      diffs: o => [
        ...(o.title ? [['Titre YouTube', String(o.title)] as Row] : []),
        ...(Array.isArray(o.tags) && o.tags.length ? [['Mots-clés', o.tags.join(', ')] as Row] : []),
        ...(o.privacy_status ? [['Visibilité', `${visibilityLabel(String(o.privacy_status))}${o.made_for_kids ? ' · pour enfants' : ''}`] as Row] : []),
      ],
      edit: { label: 'Titre YouTube', max: YT_TITLE_MAX, multiline: false },
      manualTexts: (o, common) => {
        const out: Row[] = []
        if (o.title) out.push(['Titre YouTube', String(o.title)])
        const d = String(o.description || common || '').trim()
        if (d) out.push(['Description', d])
        return out
      },
    },
    composer: {
      defaults: youtubeDefaults,
      fromApi: (v, b: YouTubeOpts) => youtubeFromApi(v, b),
      toApi: (y: YouTubeOpts) => youtubeToApi(y),
      problems: (y: YouTubeOpts, s) => youtubeProblems(y, { duration: s.duration, config: s.config, longUploads: s.longUploads }),
      needsOptions: (y: YouTubeOpts) => !y.kids,
      recap: (y: YouTubeOpts, common, extra) => [
        ['Format', youtubeFormat(extra.duration, extra.config, y.format)],
        ['Titre', (y.title || common.title).trim() || '—'],
        ['Description', (y.description || common.caption).trim() || '—'],
        ['Visibilité', visibilityLabel(y.visibility)],
        ['Catégorie', categoryLabel(y.category)],
        ['Pour les enfants', y.kids ? yes(y.kids === 'yes') : 'à indiquer'],
        ['Contenu IA', yes(y.synthetic)],
        ['Miniature', extra.coverImage && isLongVideo(extra.duration, extra.config, y.format) ? 'image choisie' : 'choisie par YouTube'],
      ],
      applyCommon: (o: YouTubeOpts, c) => ({ ...o, kids: c.kids, synthetic: c.ai }),
      asksKids: true,
    },
  },

  instagram: {
    color: { light: '#c13584', dark: '#e1306c' },
    logo: {
      gradient: { id: 'ig', cx: '30%', cy: '107%', r: '150%', stops: [['0', '#FFD776'], ['.1', '#FFD776'], ['.5', '#F3425F'], ['1', '#9F31E3']] },
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: 'url(#ig)' }],
        ['rect', { x: '6', y: '6', width: '12', height: '12', rx: '3.6', fill: 'none', stroke: '#fff', strokeWidth: '1.8' }],
        ['circle', { cx: '12', cy: '12', r: '2.9', fill: 'none', stroke: '#fff', strokeWidth: '1.8' }],
        ['circle', { cx: '15.9', cy: '8.1', r: '1', fill: '#fff' }],
      ],
    },
    connectHint: 'Compte professionnel (Créateur ou Entreprise) seulement.',
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: { ...UPGRADE, text: 'Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.' },
    dm: {
      handle: 'at', windowText: 'Instagram n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne.',
      app: { label: 'Écrire depuis Instagram', url: who => `https://ig.me/m/${who}` }, accountsLabel: 'Compte Instagram',
    },
    sheet: {
      ownLabel: 'Légende',
      diffs: o => [
        ...(Array.isArray(o.collaborators) && o.collaborators.length ? [['Collaborateurs', o.collaborators.map((c: string) => `@${c}`).join(', ')] as Row] : []),
        ...(o.trial ? [['Reel d’essai', o.trial === 'manual'
          ? 'Montré d’abord à des non-abonnés ; vous choisissez la version à garder dans Instagram.'
          : 'Montré d’abord à des non-abonnés ; Instagram garde automatiquement la version qui marche le mieux.'] as Row] : []),
        ...(o.share_to_feed === false ? [['Fil', 'Reel seulement (pas dans le fil)'] as Row] : []),
      ],
      edit: { label: 'Légende', max: 2200, multiline: true },
      manualTexts: (o, common, withTags) => { const own = String(o.caption || common || '').trim(); return own ? [['Légende', withTags(own)]] : [] },
    },
    composer: {
      defaults: () => ({ text: '', feed: true, collaborators: '' }),
      fromApi: (v, b: InstaOpts): InstaOpts => ({ ...b, text: str(v.caption) ?? b.text, feed: bool(v.share_to_feed) ?? b.feed, coverMs: num(v.thumb_offset_ms) ?? b.coverMs,
        trial: v.trial === 'auto' || v.trial === 'manual' ? v.trial : b.trial }),
      toApi: (i: InstaOpts, s) => {
        const collaborators = parseCollaborators(i.collaborators)
        // Photo ou carrousel : légende et collaborateurs seulement.
        if (s.kind === 'image' || s.kind === 'carousel') {
          return { ...(i.text.trim() ? { caption: i.text } : {}), ...(collaborators.length ? { collaborators } : {}) }
        }
        return {
          share_to_feed: i.feed, ...(i.coverMs != null && !s.coverImage ? { thumb_offset_ms: Math.round(i.coverMs) } : {}),
          ...(i.text.trim() ? { caption: i.text } : {}), ...(collaborators.length ? { collaborators } : {}),
          ...(i.trial ? { trial: i.trial } : {}) }
      },
      problems: (i: InstaOpts, s) => {
        const out: string[] = []
        if (s.duration != null && (s.duration < 3 || s.duration > (s.config?.instagram_max_duration_sec || 900))) out.push(`un Reel dure de 3 s à 15 min.`)
        if (parseCollaborators(i.collaborators).length > 3) out.push(`3 collaborateurs au plus.`)
        return out
      },
      needsOptions: () => false,
      recap: (i: InstaOpts, common, extra) => {
        const collab = parseCollaborators(i.collaborators)
        return [
          ['Légende', (i.text || common.caption).trim() || '—'],
          ['Fil', i.feed ? 'Reel + fil' : 'Reel seulement'],
          ...(collab.length ? [['Collaborateurs', collab.map(x => `@${x}`).join(', ')] as Row] : []),
          ['Couverture', extra.coverImage ? 'image envoyée à part' : coverText(i.coverMs, extra)],
          ...(i.trial ? [['Reel d’essai', `${1 + (i.versions || []).length} version(s), montrées d’abord aux non-abonnés · ${i.trial === 'auto' ? 'partage automatique s’il marche' : 'partage depuis Instagram'}`] as Row] : []),
        ]
      },
    },
  },

  threads: {
    color: { light: '#000000', dark: '#e5e5ea' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: '#000' }],
        ['path', { d: 'M15.6 11.4c-.1 0-.2-.1-.3-.1-.2-2.6-1.6-4.1-4-4.1-1.4 0-2.6.6-3.3 1.7l1.3.9c.5-.8 1.3-1 2-1 .8 0 1.5.3 1.9.8.3.4.5.9.6 1.5-.7-.1-1.4-.2-2.2-.1-2.2.1-3.6 1.4-3.5 3.2.1.9.5 1.7 1.3 2.2.7.4 1.5.6 2.4.6 1.2-.1 2.1-.5 2.8-1.3.5-.6.8-1.4.9-2.4.6.3 1 .8 1.2 1.3.4.9.4 2.4-.8 3.6-1.1 1.1-2.4 1.5-4.4 1.6-2.2 0-3.8-.7-4.9-2.1-1-1.3-1.5-3.1-1.5-5.4s.5-4.1 1.5-5.4c1.1-1.4 2.8-2.1 4.9-2.1 2.2 0 3.9.7 5 2.1.6.7 1 1.5 1.2 2.5l1.6-.4c-.3-1.2-.8-2.2-1.5-3.1-1.4-1.8-3.5-2.7-6.2-2.7-2.7 0-4.8.9-6.2 2.7C4.6 7.3 4 9.4 4 12s.6 4.7 1.9 6.3c1.4 1.8 3.5 2.7 6.2 2.7 2.4 0 4.1-.6 5.5-2 1.8-1.8 1.8-4.1 1.2-5.5-.4-1-1.3-1.8-2.4-2.3zm-4 3.9c-1 .1-2-.4-2-1.3 0-.7.5-1.4 2-1.5h.5c.6 0 1.1.1 1.6.2-.2 2.2-1.2 2.6-2.1 2.6z', fill: '#fff' }],
      ],
    },
    connectHint: 'Le profil Threads connecté dans le navigateur du téléphone.',
    // Retour OAuth terminé par la page web (pas de lien d'app pour Threads).
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: false, kindLabel: 'Profil Threads',
    upgrade: { ...UPGRADE, text: THREADS_UPGRADE_TEXT },
    sheet: {
      ownLabel: 'Texte',
      diffs: o => [
        ...threadsKindRows(o),
        ...(o.reply_control && o.reply_control !== 'everyone' ? [['Qui peut répondre', THREADS_REPLY_LABEL[String(o.reply_control)] || String(o.reply_control)] as Row] : []),
        ...(o.topic_tag ? [['Sujet', String(o.topic_tag)] as Row] : []),
        ...(o.crossreshare_to_ig ? [['Story Instagram', o.crossreshare_to_ig_status === 'FAILED' ? 'Échec' : 'Oui'] as Row] : []),
        ...(o.link ? [['Lien', String(o.link)] as Row] : []),
      ],
      edit: { label: 'Texte Threads', max: 500, multiline: true },
      manualTexts: textAndLink('Texte', 'text'),
    },
    composer: {
      defaults: () => ({ text: '', replyControl: 'everyone', topicTag: '', link: '' }),
      fromApi: (v, b: ThreadsOpts): ThreadsOpts => ({ ...b, text: str(v.text) ?? b.text, replyControl: str(v.reply_control) ?? b.replyControl,
        topicTag: str(v.topic_tag) ?? b.topicTag, link: str(v.link) ?? b.link,
        ...(typeof v.crossreshare_to_ig === 'boolean' ? { igStory: v.crossreshare_to_ig } : {}) }),
      toApi: (t: ThreadsOpts, s) => {
        const tag = t.topicTag.trim().replace(/^#/, '')
        return {
          ...(t.text.trim() ? { text: t.text } : {}), ...(t.replyControl && t.replyControl !== 'everyone' ? { reply_control: t.replyControl } : {}),
          ...(tag ? { topic_tag: tag } : {}), ...(s.kind === 'text' && t.link.trim() ? { link: t.link.trim() } : {}),
          ...(t.igStory ? { crossreshare_to_ig: true } : {}) }
      },
      problems: (t: ThreadsOpts, s) => {
        const out: string[] = [], max = s.config?.threads_text_max || 500
        if (threadsLength(threadsText(t, s.caption, s.title)) > max) out.push(`texte trop long pour Threads (${max} caractères au plus).`)
        if ((threadsText(t, s.caption, s.title).match(/https?:\/\//g) || []).length > 5) out.push(`5 liens au plus dans le texte.`)
        const tag = t.topicTag.trim().replace(/^#/, '')
        if (tag && (tag.length > 50 || /[.&]/.test(tag))) out.push(`sujet : 50 caractères au plus, sans « . » ni « & ».`)
        if (s.kind === 'text' && !httpsOk(t.link)) out.push(`le lien doit commencer par https://.`)
        const maxSec = s.config?.threads_max_duration_sec || 300
        if (s.kind === 'video' && s.duration != null && s.duration > maxSec) out.push(`vidéo trop longue pour Threads (${s.fmtDuration(maxSec)} au plus).`)
        const maxImg = s.config?.threads_image_max_bytes || 8 * 1024 * 1024
        if (s.kind === 'image' && s.size != null && s.size > maxImg) out.push(`image trop lourde pour Threads (${s.fmtSize(maxImg)} au plus).`)
        return out
      },
      needsOptions: () => false,
      recap: (t: ThreadsOpts, common, extra) => [
        ['Texte', threadsText(t, common.caption, common.title) || '—'],
        ['Qui peut répondre', THREADS_REPLY_LABEL[t.replyControl] || t.replyControl],
        ...(t.topicTag.trim() ? [['Sujet', t.topicTag.trim().replace(/^#/, '')] as Row] : []),
        ...(extra.kind === 'text' && t.link.trim() ? [['Lien', t.link.trim()] as Row] : []),
        ...(t.igStory ? [['Story Instagram', 'Oui'] as Row] : []),
      ],
    },
  },

  facebook: {
    color: { light: '#0866ff', dark: '#4599ff' },
    logo: {
      parts: [
        ['circle', { cx: '12', cy: '12', r: '10.5', fill: '#0866FF' }],
        ['path', { d: 'M13.4 22.4v-7.1h2.4l.4-2.8h-2.8v-1.8c0-.8.3-1.4 1.4-1.4h1.5V6.8c-.3 0-1.2-.1-2.2-.1-2.2 0-3.6 1.3-3.6 3.7v2.1H8.1v2.8h2.4v7.1', fill: '#fff' }],
      ],
    },
    // Variante de l'app (≠ site) : tout chemin non vide, exemple d'un Reel.
    publishedLink: { pattern: /^https:\/\/((www\.|m\.|web\.)?facebook\.com|fb\.watch)\/\S+/i, example: 'https://www.facebook.com/reel/…' },
    connectHint: 'Vous choisissez ensuite les Pages à connecter (rôle qui permet de publier).',
    // Retour OAuth terminé par la page web (choix des Pages).
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: false, kindLabel: 'Page Facebook',
    upgrade: { ...UPGRADE, text: 'Facebook demande de nouvelles permissions pour cette Page (publications, commentaires ou messages). Reconnectez-la et acceptez-les : rien d’autre ne change.' },
    dm: { handle: 'name', windowText: 'Messenger n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne.' },
    sheet: {
      ownLabel: 'Description',
      diffs: o => [
        ...(o.title ? [['Titre Facebook', String(o.title)] as Row] : []),
        ...(o.format && o.format !== 'auto' ? [['Format', FACEBOOK_FORMAT[String(o.format)] || String(o.format)] as Row] : []),
        ...(o.link ? [['Lien', String(o.link)] as Row] : []),
      ],
      edit: { label: 'Description Facebook', max: 5000, multiline: true },
      manualTexts: textAndLink('Description', 'description'),
    },
    composer: {
      defaults: () => ({ description: '', title: '', format: 'auto', link: '' }),
      fromApi: (v, b: FacebookOpts): FacebookOpts => {
        const f = v.format === 'reel' || v.format === 'video' || v.format === 'auto' ? v.format : b.format
        return { ...b, description: str(v.description) ?? b.description, title: str(v.title) ?? b.title, format: f, link: str(v.link) ?? b.link }
      },
      toApi: (f: FacebookOpts, s) => ({
        ...(f.description.trim() ? { description: f.description } : {}), ...(s.kind === 'video' && f.title.trim() ? { title: f.title.trim() } : {}),
        ...(s.kind === 'video' && f.format !== 'auto' ? { format: f.format } : {}), ...(s.kind === 'text' && f.link.trim() ? { link: f.link.trim() } : {}) }),
      problems: (f: FacebookOpts, s) => {
        const out: string[] = [], max = s.config?.facebook_description_max || 5000
        const text = (f.description || s.caption).trim()
        if (text.length > max) out.push(`description trop longue pour Facebook (${max} caractères au plus).`)
        if (s.kind === 'text' && !text && !f.link.trim()) out.push(`écrivez un texte ou ajoutez un lien.`)
        if (s.kind === 'text' && !httpsOk(f.link)) out.push(`le lien doit commencer par https://.`)
        const reelMax = s.config?.facebook_reel_max_sec || 90
        if (s.kind === 'video' && f.format === 'reel' && s.duration != null && (s.duration < 3 || s.duration > reelMax))
          out.push(`un Reel Facebook dure de 3 s à ${s.fmtDuration(reelMax)}.`)
        const maxImg = s.config?.facebook_image_max_bytes || 10 * 1024 * 1024
        if (s.kind === 'image' && s.size != null && s.size > maxImg) out.push(`image trop lourde pour Facebook (${s.fmtSize(maxImg)} au plus).`)
        return out
      },
      needsOptions: () => false,
      recap: (f: FacebookOpts, common, extra) => [
        ['Description', (f.description || common.caption).trim() || '—'],
        ...(extra.kind === 'video' && f.title.trim() ? [['Titre', f.title.trim()] as Row] : []),
        ...(extra.kind === 'video' ? [['Format', FB_FORMAT_LABEL[f.format]] as Row] : []),
        ...(extra.kind === 'text' && f.link.trim() ? [['Lien', f.link.trim()] as Row] : []),
      ],
    },
  },

  podcast: {
    color: { light: '#8940fa', dark: '#a97bff' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: '#8940FA' }],
        ['rect', { x: '9.6', y: '5', width: '4.8', height: '8.6', rx: '2.4', fill: '#fff' }],
        ['path', { d: 'M7.2 11.4a4.8 4.8 0 0 0 9.6 0M12 16.2V19', fill: 'none', stroke: '#fff', strokeWidth: '1.6', strokeLinecap: 'round' }],
      ],
    },
    connectHint: 'Une émission dont cm sert le flux RSS, à inscrire une fois sur Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube.',
    // Pas d'OAuth : l'émission se crée par un formulaire, sans retour d'une plateforme.
    hideHintWhenFirst: false, reconnectHint: false, unavailable: MODULE_UNAVAILABLE, appCallback: false, kindLabel: 'Émission de podcast',
    // Une émission n'a pas de permissions à accepter : textes génériques, jamais montrés.
    upgrade: { ...UPGRADE, text: THREADS_UPGRADE_TEXT },
    sheet: {
      ownLabel: 'Description de l’épisode',
      diffs: o => [
        ...(o.title ? [['Titre de l’épisode', String(o.title)] as Row] : []),
        ...(o.episode_number ? [['N° d’épisode', String(o.episode_number)] as Row] : []),
        ...(o.season_number ? [['Saison', String(o.season_number)] as Row] : []),
        ...(o.episode_type && o.episode_type !== 'full' ? [['Type d’épisode', EPISODE_TYPE_LABEL[o.episode_type as EpisodeType] ?? String(o.episode_type)] as Row] : []),
        ...(typeof o.explicit === 'boolean' ? [['Contenu explicite', yes(o.explicit)] as Row] : []),
      ],
      edit: { label: 'Titre de l’épisode', max: TITLE_MAX, multiline: false },
      // Un épisode ne paraît que dans le flux servi par cm : rien à copier pour publier soi-même.
      manualTexts: () => [],
    },
    composer: {
      defaults: () => ({ title: '', description: '', episode: '', season: '', type: 'full', explicit: '' }),
      fromApi: (v, b: PodcastOpts): PodcastOpts => {
        const type = str(v.episode_type), explicit = bool(v.explicit)
        return { ...b, title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
          episode: num(v.episode_number)?.toString() ?? b.episode, season: num(v.season_number)?.toString() ?? b.season,
          type: type && (EPISODE_TYPES as string[]).includes(type) ? type as EpisodeType : b.type,
          explicit: explicit === undefined ? b.explicit : explicit ? 'yes' : 'no' }
      },
      toApi: (o: PodcastOpts) => {
        const episode = episodeNumber(o.episode), season = episodeNumber(o.season)
        return {
          ...(o.title.trim() ? { title: o.title.trim() } : {}), ...(o.description.trim() ? { description: o.description } : {}),
          ...(episode != null ? { episode_number: episode } : {}), ...(season != null ? { season_number: season } : {}),
          episode_type: o.type, ...(o.explicit ? { explicit: o.explicit === 'yes' } : {}) }
      },
      problems: (o: PodcastOpts, s) => episodeProblems(podcastDraft(o, s.title, s.caption)).map(p => EPISODE_PROBLEM_TEXT[p]),
      needsOptions: () => false,
      recap: (o: PodcastOpts, common) => {
        const d = podcastDraft(o, common.title, common.caption)
        return [
          ['Titre', d.title.trim() || '—'],
          ['Description', d.description.trim() || '—'],
          ...(o.episode.trim() ? [['N° d’épisode', o.episode.trim()] as Row] : []),
          ...(o.season.trim() ? [['Saison', o.season.trim()] as Row] : []),
          ['Type d’épisode', EPISODE_TYPE_LABEL[o.type]],
          ['Contenu explicite', o.explicit ? yes(o.explicit === 'yes') : 'Comme l’émission'],
        ]
      },
    },
  },

  linkedin: {
    color: { light: '#0a66c2', dark: '#70b5f9' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '4', fill: '#0A66C2' }],
        ['circle', { cx: '7.6', cy: '7.4', r: '1.6', fill: '#fff' }],
        ['path', { d: 'M6.2 9.9h2.8V18H6.2zM10.8 9.9h2.7v1.1c.4-.7 1.3-1.3 2.6-1.3 2.6 0 3.1 1.7 3.1 3.9V18h-2.8v-3.8c0-.9 0-2.1-1.3-2.1s-1.5 1-1.5 2V18h-2.8z', fill: '#fff' }],
      ],
    },
    connectHint: 'Votre profil LinkedIn personnel, connecté dans le navigateur du téléphone.',
    // Retour OAuth terminé par la page web (pas de lien d'app pour LinkedIn).
    hideHintWhenFirst: false, reconnectHint: false, unavailable: MODULE_UNAVAILABLE, appCallback: false, kindLabel: 'Profil LinkedIn',
    upgrade: {
      title: UPGRADE.title, short: 'publication depuis Chapote', line: 'Nouvelle permission : publier sur ce profil LinkedIn depuis Chapote.',
      text: 'LinkedIn demande une nouvelle permission pour ce profil (publication). Reconnectez-le et acceptez-la : rien d’autre ne change.',
    },
    statsPending: () => 'Statistiques : LinkedIn ne les donne pas pour un profil personnel.',
    sheet: {
      ownLabel: 'Texte',
      diffs: o => [
        ...(o.visibility === 'CONNECTIONS' ? [['Visible par', LINKEDIN_VISIBILITY_LABEL.CONNECTIONS] as Row] : []),
        ...(o.alt_text ? [['Texte alternatif', String(o.alt_text)] as Row] : []),
      ],
      edit: { label: 'Texte LinkedIn', max: 3000, multiline: true },
      manualTexts: (o, common, withTags) => { const own = String(o.text || common || '').trim(); return own ? [['Texte', withTags(own)]] : [] },
    },
    composer: {
      defaults: () => ({ text: '', visibility: 'PUBLIC', alt: '' }),
      fromApi: (v, b: LinkedInOpts): LinkedInOpts => ({ ...b, text: str(v.text) ?? str(v.caption) ?? b.text, alt: str(v.alt_text) ?? b.alt,
        ...(str(v.link) !== undefined ? { link: str(v.link) } : {}), ...(str(v.link_title) !== undefined ? { linkTitle: str(v.link_title) } : {}),
        ...(str(v.link_description) !== undefined ? { linkDescription: str(v.link_description) } : {}),
        ...(LINKEDIN_POLL_DURATIONS.some(([d]) => d === v.poll_duration) ? { pollDuration: v.poll_duration as LinkedInPollDuration } : {}),
        visibility: v.visibility === 'PUBLIC' || v.visibility === 'CONNECTIONS' ? v.visibility : b.visibility }),
      toApi: (l: LinkedInOpts, s) => ({ visibility: l.visibility, ...(l.text.trim() ? { text: l.text } : {}),
        ...(s.kind === 'image' && l.alt.trim() ? { alt_text: l.alt.trim() } : {}),
        ...(s.kind === 'text' && l.link?.trim() ? { link: l.link.trim(), ...(l.linkTitle?.trim() ? { link_title: l.linkTitle.trim() } : {}),
          ...(l.linkDescription?.trim() ? { link_description: l.linkDescription.trim() } : {}) } : {}),
        ...(s.kind === 'poll' ? { poll_duration: l.pollDuration || 'THREE_DAYS' } : {}) }),
      problems: (l: LinkedInOpts, s) => {
        const out: string[] = [], max = s.config?.linkedin_text_max || 3000, text = linkedinText(l, s.caption, s.title)
        if (text.length > max) out.push(`texte trop long pour LinkedIn (${max} caractères au plus).`)
        if (s.kind === 'text' && !text) out.push(`écrivez le texte de la publication.`)
        if (s.kind === 'text' && !httpsOk(l.link || '')) out.push(`le lien doit commencer par https://.`)
        if (s.kind === 'poll' && s.caption.trim().length > LINKEDIN_POLL_QUESTION_MAX) out.push(`question du sondage trop longue pour LinkedIn (${LINKEDIN_POLL_QUESTION_MAX} caractères au plus).`)
        const maxSec = s.config?.linkedin_max_duration_sec || 1800
        if (s.kind === 'video' && s.duration != null && (s.duration < 3 || s.duration > maxSec)) out.push(`une vidéo LinkedIn dure de 3 s à ${s.fmtDuration(maxSec)}.`)
        const maxImg = s.config?.linkedin_image_max_bytes || 10 * 1024 * 1024
        if (s.kind === 'image' && s.size != null && s.size > maxImg) out.push(`image trop lourde pour LinkedIn (${s.fmtSize(maxImg)} au plus).`)
        out.push(...linkedinFileProblems(s.kind, s.files))
        return out
      },
      needsOptions: () => false,
      recap: (l: LinkedInOpts, common, extra) => [
        ['Texte', linkedinText(l, common.caption, common.title) || '—'],
        ['Visible par', LINKEDIN_VISIBILITY_LABEL[l.visibility]],
        ...(extra.kind === 'image' && l.alt.trim() ? [['Texte alternatif', l.alt.trim()] as Row] : []),
        ...(extra.kind === 'text' && l.link?.trim() ? [['Lien', l.link.trim()] as Row, ['Titre de l’aperçu', (l.linkTitle || common.title).trim() || '—'] as Row] : []),
        ...(extra.kind === 'poll' ? [['Durée du sondage', LINKEDIN_POLL_DURATIONS.find(([d]) => d === (l.pollDuration || 'THREE_DAYS'))?.[1] || '3 jours'] as Row] : []),
      ],
    },
  },
}

// ——— Lecture du registre ———

/** Entrée d'une plateforme reçue du serveur ; undefined si cette version de l'app ne la connaît pas. */
export const appPlatform = (p: string | null | undefined): AppPlatform | undefined =>
  (p && isPlatform(p) ? APP_PLATFORMS[p] : undefined)
export const appComposer = (p: Platform): Composer<Opts> => APP_PLATFORMS[p].composer

// Capacité d'une plateforme reçue du serveur, tolérante aux valeurs inconnues : can(p, cap, unknown) du registre
// partagé (ré-exporté ci-dessus) ; plateforme d'une clé « p:id » : platformOfKey.

/** Libellé (clé i18n) des brouillons à terminer dans l'app de la plateforme (capacité `inboxDrafts` : TikTok seul ;
 *  avec une deuxième, l'écran Activité devra les montrer par plateforme). */
export const draftsLabel = (): string => {
  const p = platformsWhere(d => d.inboxDrafts)[0]
  return (p && APP_PLATFORMS[p].drafts?.label) || ''
}

/** Textes « nouvelles permissions » d'une plateforme ; plateforme inconnue de l'app (serveur plus récent) : ceux
 *  d'avant le registre (dernières branches des anciens `if`). */
export const upgradeOf = (p: string | null | undefined): AppPlatform['upgrade'] => appPlatform(p)?.upgrade ?? { ...UPGRADE, text: THREADS_UPGRADE_TEXT }

/** Lien d'une publication faite à la main : variante de l'app, sinon celle du registre partagé. */
export const publishedLinkOf = (p: string): { pattern: RegExp; example: string } | undefined =>
  (isPlatform(p) ? APP_PLATFORMS[p].publishedLink ?? platformDef(p).publishedLink : undefined)

/** Couleurs du thème (clés c.tiktok…), pour ui/theme.tsx. */
export const platformColors = (mode: 'light' | 'dark') =>
  Object.fromEntries(PLATFORM_IDS.map(p => [p, APP_PLATFORMS[p].color[mode]])) as Record<Platform, string>

/** Plateformes dont le retour OAuth s'ouvre dans l'app, dans l'ordre du registre. */
export const appCallbackPlatforms = (): Platform[] => PLATFORM_IDS.filter(p => APP_PLATFORMS[p].appCallback)
