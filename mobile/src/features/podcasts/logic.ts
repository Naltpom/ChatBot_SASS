// Podcasts dans l'app : corps d'un épisode selon sa sortie, fichier son accepté, morceaux encore à envoyer, image de
// l'émission, relecture des épisodes en préparation, adresse sur une plateforme, écoutes. Les règles partagées avec le
// site sont dans core/podcast.ts ; les textes rendus sont des clés françaises, traduites par l'écran (t()).
import {
  CATEGORIES_MAX, CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, IMAGE_MAX_BYTES,
  SHOW_PROBLEM_TEXT, SUBCATEGORY_FR, audioFileKind, episodeProblems, imageSideOk, listingUrlOk, showProblems,
} from '../../core/podcast.ts'
import type {
  Category, Directory, DirectoryId, EpisodeState, EpisodeType, PodcastEpisode, PodcastShow, PodcastStats, ShowType,
} from '../../core/podcast.ts'
import { partPlan, type Part } from '../../lib/upload-logic.ts'

/** Corps de POST et PATCH /api/cm/podcasts : champs de l'émission, tous facultatifs en modification. */
export type ShowInput = Partial<Pick<PodcastShow, 'org_id' | 'slug' | 'title' | 'subtitle' | 'description' | 'author'
  | 'owner_name' | 'owner_email' | 'language' | 'categories' | 'explicit' | 'show_type' | 'website' | 'copyright' | 'locked'>>
  & { listings?: Partial<Record<DirectoryId, string | null>> }

/** Son d'un épisode : fichier envoyé ensuite par morceaux, ou vidéo de la bibliothèque de l'espace. */
export type EpisodeSource = { kind: 'upload'; file_name: string; size: number } | { kind: 'asset'; id: number }

/** Corps de POST /api/cm/podcasts/{id}/episodes. */
export type EpisodeInput = Partial<Pick<PodcastEpisode, 'title' | 'description' | 'publish_at' | 'episode_number'
  | 'season_number' | 'episode_type'>> & { publish_now?: boolean; source?: EpisodeSource }

export interface EpisodeFields {
  title: string
  description: string
  episode_number: number | null
  season_number: number | null
  episode_type: EpisodeType
}

/** Sortie de l'épisode : à une date, dès qu'il est prêt, ou hors du flux. */
export type When = 'later' | 'now' | 'draft'

export function episodeBody(f: EpisodeFields, when: When, at: Date): EpisodeInput {
  if (when === 'now') return { ...f, publish_now: true }
  return { ...f, publish_at: when === 'later' ? at.toISOString() : null }
}

/** Champ numérique saisi : vide → null ; un texte qui n'est pas un entier est refusé ensuite par episodeProblems. */
export const numberOrNull = (s: string): number | null => (s.trim() ? Number(s.trim()) : null)

/** Valeurs proposées pour un nouvel épisode : numéro suivant pour une émission en série, rien sinon. */
export function suggestedEpisodeNumber(show: Pick<PodcastShow, 'show_type' | 'episodes'>): string {
  if (show.show_type !== 'serial') return ''
  return String((show.episodes || []).reduce((m, e) => Math.max(m, e.episode_number || 0), 0) + 1)
}

export const FILE_MISSING = 'Choisissez le fichier son (MP3 ou M4A) ou une vidéo.'
export const ASSET_MISSING = 'Choisissez une vidéo de la bibliothèque.'
export const WHEN_PAST = 'Choisissez une heure de sortie à venir.'

/** Sortie choisie dans le formulaire : `at` ne compte que pour `later`. */
export interface Release { when: When; at: Date }

/** Premier refus d'un nouvel épisode avant tout appel (clé française), ou null. */
export function episodeFormProblem(f: EpisodeFields, source: 'file' | 'asset', hasFile: boolean, assetId: number | null,
  release: Release, now: Date = new Date()): string | null {
  const problems = episodeProblems(f)
  if (problems.length) return EPISODE_PROBLEM_TEXT[problems[0]]
  if (source === 'file' && !hasFile) return FILE_MISSING
  if (source === 'asset' && !assetId) return ASSET_MISSING
  if (release.when === 'later' && !(release.at.getTime() > now.getTime())) return WHEN_PAST
  return null
}

// Fichier son

export const UNSUPPORTED_FILE = 'Fichier non pris en charge : MP3, M4A, MP4 ou MOV.'
export const EMPTY_FILE = 'Fichier vide ou illisible.'

/** Types proposés par le sélecteur de fichiers du téléphone (son MP3 ou M4A, vidéo MP4 ou MOV) ; un M4A est déclaré
 *  sous l'un des quatre types audio/mp4, audio/x-m4a, audio/m4a ou audio/mp4a-latm selon le téléphone. */
export const AUDIO_PICKER_TYPES = ['audio/mpeg', 'audio/mp4', 'audio/x-m4a', 'audio/m4a', 'audio/mp4a-latm', 'audio/aac',
  'video/mp4', 'video/quicktime']

export interface PickedFile { uri: string; name?: string | null; size: number; type?: string | null }

/** Nom déclaré au serveur : celui du sélecteur, sinon la fin de l'uri (une vidéo de la galerie peut ne pas en avoir). */
export function pickedName(f: Pick<PickedFile, 'uri' | 'name'>): string {
  const given = (f.name || '').trim()
  if (given) return given
  const last = f.uri.split(/[?#]/)[0].split('/').pop() || ''
  try { return decodeURIComponent(last) || 'episode' } catch { return last || 'episode' }
}

export type FileChoice =
  | { kind: 'audio' | 'video'; source: Extract<EpisodeSource, { kind: 'upload' }>; error?: undefined }
  | { error: string }

/** Fichier choisi : son ou vidéo accepté avec la source à déclarer, sinon le message du refus. */
export function chooseFile(f: PickedFile): FileChoice {
  const name = pickedName(f)
  const kind = audioFileKind({ name, type: f.type || undefined })
  if (!kind) return { error: UNSUPPORTED_FILE }
  if (!(f.size > 0)) return { error: EMPTY_FILE }
  return { kind, source: { kind: 'upload', file_name: name, size: f.size } }
}

// Envoi par morceaux

export type UploadState = NonNullable<PodcastEpisode['upload']>

/** Morceaux que le serveur n'a pas reçus en entier (reprise d'un envoi coupé ; aucun si le fichier est complet). */
export const partsToSend = (up: UploadState): Part[] =>
  partPlan(up.size, up.part_size).filter(p => p.start + p.length > up.received_bytes)

/** Part du fichier envoyée une fois le morceau `p` reçu (0 à 1). */
export const sentShare = (p: Part, size: number) => (size > 0 ? Math.min(1, (p.start + p.length) / size) : 1)

/** Suite d'un envoi d'après l'épisode relu au serveur : `nothing`, il n'attend plus de fichier ; `refused`, il en attend
 *  un sans taille (le serveur ne donne `upload` que pour un fichier déclaré non vide) ; `send`, les morceaux manquants
 *  (aucun : seulement /complete) et la part déjà reçue. */
export type ResumePlan =
  | { kind: 'nothing' }
  | { kind: 'refused'; error: string }
  | { kind: 'send'; upload: UploadState; parts: Part[]; share: number }

export function resumePlan(ep: Pick<PodcastEpisode, 'audio_state' | 'upload'>): ResumePlan {
  if (ep.audio_state !== 'receiving') return { kind: 'nothing' }
  const up = ep.upload
  if (!up) return { kind: 'refused', error: EMPTY_FILE }
  return { kind: 'send', upload: up, parts: partsToSend(up), share: up.size > 0 ? Math.min(1, up.received_bytes / up.size) : 1 }
}

// Envoi interrompu

/** Codes posés dans `data.code` des erreurs d'envoi par api.ts : arrêt demandé, fichier illisible, morceaux que le
 *  serveur attend encore (un 409 sur un épisode qui attend toujours son fichier : la reprise relit où il en est). */
export const UPLOAD_CANCELLED = 'cancelled'
export const UPLOAD_UNREADABLE = 'unreadable'
export const UPLOAD_OUT_OF_SYNC = 'out_of_sync'

export const UPLOAD_STOPPED = 'Envoi arrêté. « Reprendre l’envoi » repart où il s’est arrêté.'
export const UPLOAD_CUT = 'Envoi coupé ({error}). « Reprendre l’envoi » repart où il s’est arrêté.'
export const UPLOAD_RESELECT = 'Fichier illisible : choisissez-le à nouveau.'
export const UPLOAD_OTHER_FILE = 'Ce n’est pas le fichier de l’épisode ({size} attendus) : choisissez le même.'

/** Suite d'un envoi qui a échoué : `resume`, la reprise est proposée (arrêt, coupure réseau ou serveur) avec le texte
 *  et ses variables ; `reselect`, le fichier n'est plus lisible et doit être choisi à nouveau ; `finished`, le serveur
 *  n'attend plus de fichier (409) et il n'y a rien à reprendre ; `failed`, refus du serveur montré tel quel. */
export type UploadFailure =
  | { kind: 'resume'; text: string; vars?: Record<string, string> }
  | { kind: 'reselect'; text: string }
  | { kind: 'finished' }
  | { kind: 'failed'; message: string }

export function uploadFailure(e: unknown): UploadFailure {
  const err = (e || {}) as { status?: unknown; message?: unknown; data?: { code?: unknown } }
  const code = err.data?.code
  const message = typeof err.message === 'string' ? err.message : ''
  if (code === UPLOAD_CANCELLED) return { kind: 'resume', text: UPLOAD_STOPPED }
  if (code === UPLOAD_UNREADABLE) return { kind: 'reselect', text: UPLOAD_RESELECT }
  const status = typeof err.status === 'number' ? err.status : 0
  if (status === 409 && code !== UPLOAD_OUT_OF_SYNC) return { kind: 'finished' }
  if (status === 0 || status >= 500 || code === UPLOAD_OUT_OF_SYNC) return { kind: 'resume', text: UPLOAD_CUT, vars: { error: message } }
  return { kind: 'failed', message }
}

/** Suite d'un 409 sur un morceau ou sur /complete, d'après l'épisode relu (`after`, null si la relecture a échoué) :
 *  `done`, il n'attend plus de fichier et revient tel quel ; `resume`, il en attend encore, ou on ne sait pas où il en
 *  est : l'erreur part avec UPLOAD_OUT_OF_SYNC pour que la reprise relise l'épisode. */
export function conflictOutcome<E extends Pick<PodcastEpisode, 'audio_state'>>(after: E | null):
  { kind: 'done'; episode: E } | { kind: 'resume' } {
  return after && after.audio_state !== 'receiving' ? { kind: 'done', episode: after } : { kind: 'resume' }
}

/** Suite de la création d'un épisode : `upload`, son fichier part ; `added`, il n'y a rien à envoyer (vidéo de la
 *  bibliothèque) ; `reload`, la feuille a été fermée pendant la création : rien ne part, la fiche se relit et
 *  l'épisode attend son fichier. */
export function afterCreate(withFile: boolean, closed: boolean): 'upload' | 'added' | 'reload' {
  if (!withFile) return 'added'
  return closed ? 'reload' : 'upload'
}

/** Fichier choisi à nouveau pour reprendre un envoi : il doit avoir exactement la taille déclarée à la création. */
export const reselectProblem = (size: number, expected: number): string | null => (size === expected ? null : UPLOAD_OTHER_FILE)

// Image de l'émission

export const IMAGE_MISSING = 'Ajoutez l’image de l’émission : Apple et Spotify la demandent.'
export const IMAGE_TYPE = 'Image illisible : JPEG ou PNG.'
export const IMAGE_HEAVY = 'Image trop lourde (8 Mo au plus).'
export const IMAGE_SIDE = 'Image : carré de 1 400 à 3 000 px (celle-ci fait {w} × {h}).'

/** Image rendue par le sélecteur de la galerie (largeur et hauteur en pixels, type, poids en octets). */
export interface PickedImage { width?: number; height?: number; mimeType?: string | null; fileSize?: number | null }

export interface Problem { text: string; vars?: Record<string, number> }

/** Refus d'une image avant tout envoi ; `required` : à la création, l'image est obligatoire. Le serveur n'accepte que
 *  JPEG et PNG (une photo HEIC d'iPhone est refusée ici). */
export function showImageProblem(img: PickedImage | null, required: boolean): Problem | null {
  if (!img) return required ? { text: IMAGE_MISSING } : null
  if (img.mimeType && !/^image\/(jpe?g|png)$/i.test(img.mimeType)) return { text: IMAGE_TYPE }
  if (img.fileSize && img.fileSize > IMAGE_MAX_BYTES) return { text: IMAGE_HEAVY }
  const w = img.width || 0
  const h = img.height || 0
  if (!imageSideOk(w, h)) return { text: IMAGE_SIDE, vars: { w, h } }
  return null
}

/** Image exigée avant l'enregistrement : seulement à la création, y compris une émission créée dont l'image n'a pas
 *  pu être envoyée (`created`, modifiée ensuite au lieu d'être créée une 2e fois). */
export const showImageRequired = (show: PodcastShow | null, created: Pick<PodcastShow, 'image_url'> | null) =>
  !show && !created?.image_url

/** Type envoyé avec l'image (le serveur n'accepte que JPEG et PNG ; contrôlée avant par showImageProblem). */
export const imageUploadMime = (img: { uri: string; mimeType?: string | null }) =>
  /png$/i.test(img.mimeType || '') || (!img.mimeType && /\.png$/i.test(img.uri.split(/[?#]/)[0])) ? 'image/png' : 'image/jpeg'

// Formulaire de l'émission

export interface ShowForm {
  title: string
  subtitle: string
  description: string
  author: string
  owner_name: string
  owner_email: string
  language: string
  categories: Category[]
  explicit: boolean
  show_type: ShowType
  website: string
  copyright: string
  locked: boolean
  slug: string
}

/** Formulaire rempli depuis l'émission, ou valeurs d'une nouvelle émission (français, épisodique, flux verrouillé). */
export function showForm(show: PodcastShow | null): ShowForm {
  return {
    title: show?.title || '', subtitle: show?.subtitle || '', description: show?.description || '', author: show?.author || '',
    owner_name: show?.owner_name || '', owner_email: show?.owner_email || '', language: show?.language || 'fr',
    categories: show?.categories || [], explicit: show?.explicit || false, show_type: show?.show_type || 'episodic',
    website: show?.website || '', copyright: show?.copyright || '', locked: show ? show.locked : true, slug: show?.slug || '',
  }
}

/** Adresse du flux figée dès qu'un épisode est sorti : les plateformes suivent cette adresse. */
export const slugFrozen = (show: Pick<PodcastShow, 'published'> | null) => !!show && (show.published || 0) > 0

/** Premier refus du formulaire (clé française), ou null. */
export function showFormProblem(f: ShowForm): string | null {
  const problems = showProblems(f)
  return problems.length ? SHOW_PROBLEM_TEXT[problems[0]] : null
}

/** Corps de POST ou PATCH : l'adresse du flux n'est envoyée que si elle change et peut encore changer. */
export function showBody(f: ShowForm, show: Pick<PodcastShow, 'slug' | 'published'> | null): ShowInput {
  const body: ShowInput = { ...f }
  if (show && (slugFrozen(show) || f.slug === show.slug)) delete body.slug
  return body
}

/** Catégorie ajoutée, sauf doublon ou liste pleine (3 au plus). */
export function addCategory(list: Category[], c: Category): Category[] {
  const same = (x: Category) => x[0] === c[0] && (x[1] || null) === (c[1] || null)
  return list.length >= CATEGORIES_MAX || list.some(same) ? list : [...list, c]
}

/** Nom affiché d'une sous-catégorie d'Apple (français si connu, sinon le nom d'Apple). */
export const subcategoryLabel = (sub: string, lang: 'fr' | 'en' = 'fr') => (lang === 'fr' ? SUBCATEGORY_FR[sub] || sub : sub)

// Relecture

/** Délai entre deux relectures de l'émission tant qu'un épisode est en préparation. */
export const REFRESH_MS = 5000

export const isPreparing = (e: Pick<PodcastEpisode, 'state'>) => e.state === 'receiving' || e.state === 'processing'

/** Relectures de suite sans progrès d'un envoi après lesquelles la fiche cesse de se relire : un envoi abandonné laisse
 *  son épisode « receiving » sans fin. Tirer pour actualiser relit quand même. */
export const STALLED_REFRESHES_MAX = 6

/** Suivi de la relecture : octets reçus de chaque envoi en cours à la dernière lecture, lectures de suite sans
 *  progrès, et s'il faut relire encore. */
export interface RefreshWatch { received: string; stalled: number; refresh: boolean }
export const REFRESH_IDLE: RefreshWatch = { received: '', stalled: 0, refresh: false }

/** Suite de la relecture d'après les épisodes qui viennent d'être lus : un son en préparation chez cm finit toujours,
 *  on relit ; un envoi relu sans aucun octet de plus `STALLED_REFRESHES_MAX` fois de suite n'est plus attendu. */
export function nextRefresh(prev: RefreshWatch, episodes: Pick<PodcastEpisode, 'id' | 'state' | 'upload'>[]): RefreshWatch {
  const preparing = episodes.filter(isPreparing)
  if (!preparing.length) return REFRESH_IDLE
  const received = preparing.filter(e => e.state === 'receiving').map(e => `${e.id}:${e.upload?.received_bytes ?? '-'}`).join(',')
  if (preparing.some(e => e.state === 'processing')) return { received, stalled: 0, refresh: true }
  const stalled = received === prev.received ? prev.stalled + 1 : 0
  return { received, stalled, refresh: stalled < STALLED_REFRESHES_MAX }
}

// Affichage

/** Valeur d'une table de libellés pour une clé venue de l'API ; undefined pour une clé inconnue (jamais une propriété
 *  héritée comme « constructor »). */
const own = <T>(table: Record<string, T>, key: string): T | undefined => (Object.hasOwn(table, key) ? table[key] : undefined)

export type Tone = 'ok' | 'info' | 'muted' | 'err'
const STATE_TONE: Record<EpisodeState, Tone> = {
  published: 'ok', scheduled: 'info', draft: 'muted', receiving: 'info', processing: 'info', error: 'err', deleted: 'muted',
}

/** Couleur de la pastille d'état d'un épisode ; neutre pour un état que l'app ne connaît pas. */
export const episodeStateTone = (state: string): Tone => own(STATE_TONE, state) ?? 'muted'

/** Libellé (clé française) de l'état d'un épisode ; un état inconnu s'affiche tel que l'API le donne. */
export const episodeStateLabel = (state: string): string => own(EPISODE_STATE_LABEL, state) ?? state

/** Libellé (clé française) du type d'un épisode ; un type inconnu s'affiche tel que l'API le donne. */
export const episodeTypeLabel = (type: string): string => own(EPISODE_TYPE_LABEL, type) ?? type

/** Identifiant tiré d'un paramètre de route (« 12 ») ; null s'il n'est pas un entier positif. */
export function routeId(v: string | string[] | undefined): number | null {
  const s = Array.isArray(v) ? v[0] : v
  return s && /^\d+$/.test(s) && Number(s) > 0 ? Number(s) : null
}

/** Numéro d'un épisode : « S2 · #3 », « #3 », ou vide sans numéro (la saison seule ne s'affiche pas). */
export function episodeNumberLabel(e: Pick<PodcastEpisode, 'episode_number' | 'season_number'>): string {
  if (!e.episode_number) return ''
  return e.season_number ? `S${e.season_number} · #${e.episode_number}` : `#${e.episode_number}`
}

/** Plateformes où l'émission est déjà inscrite (adresse notée), dans l'ordre de DIRECTORIES. */
export const listedDirectories = (show: Pick<PodcastShow, 'listings'>): Directory[] =>
  DIRECTORIES.filter(d => !!show.listings?.[d.id])

// Inscription sur les plateformes

export const LISTING_URL_INVALID = 'Adresse de l’émission : https:// obligatoire.'

/** Adresse de l'émission saisie pour une plateforme : à enregistrer (null : l'effacer), ou le message du refus. */
export function listingInput(text: string): { url: string | null; error?: undefined } | { error: string } {
  const url = text.trim()
  if (!url) return { url: null }
  return listingUrlOk(url) ? { url } : { error: LISTING_URL_INVALID }
}

// Écoutes

/** Hauteur de chaque barre des écoutes par jour, en part de la plus haute (0 à 1 ; tout à 0 sans écoute). */
export function barShares(days: Pick<PodcastStats['by_day'][number], 'downloads'>[]): number[] {
  const max = Math.max(0, ...days.map(d => d.downloads))
  return days.map(d => (max > 0 ? d.downloads / max : 0))
}

/** Applis d'écoute, de la plus écoutée à la moins écoutée ; les applis que cm ne nomme pas sont réunies dans « Autres
 *  applis ». `label` : clé française de CLIENT_LABEL. */
export function clientRows(clients: Record<string, number>): { key: string; label: string; n: number }[] {
  const rows = new Map<string, number>()
  for (const [k, n] of Object.entries(clients)) {
    const key = own(CLIENT_LABEL, k) !== undefined ? k : 'other'
    rows.set(key, (rows.get(key) || 0) + n)
  }
  return [...rows].map(([key, n]) => ({ key, label: CLIENT_LABEL[key], n })).sort((a, b) => b.n - a.n)
}
