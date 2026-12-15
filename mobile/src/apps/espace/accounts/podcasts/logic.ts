// Émission de podcast dans l'app (compte de la plateforme podcast, fiche dans Mes réseaux) : modification d'un épisode,
// fichier son d'une publication « Son », image et formulaire de l'émission, droits, relecture des épisodes en
// préparation, adresse sur une plateforme, écoutes. Les règles partagées avec le site sont dans core/apps/content/composer/podcast.ts ; les
// textes rendus sont des clés françaises, traduites par l'écran (t()).
import {
  AUDIO_EXTENSIONS, CATEGORIES_MAX, CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL,
  IMAGE_MAX_BYTES, SHOW_PROBLEM_TEXT, SUBCATEGORY_FR, episodeProblems, imageSideOk, listingUrlOk, showProblems,
} from '../../../../core/apps/content/composer/podcast.ts'
import type {
  Category, Directory, DirectoryId, EpisodeState, EpisodeType, PodcastEpisode, PodcastShow, PodcastStats, ShowType,
} from '../../../../core/apps/content/composer/podcast.ts'

/** Corps de POST et PATCH /api/cm/podcasts : champs de l'émission, tous facultatifs en modification. */
export type ShowInput = Partial<Pick<PodcastShow, 'org_id' | 'slug' | 'title' | 'subtitle' | 'description' | 'author'
  | 'owner_name' | 'owner_email' | 'language' | 'categories' | 'explicit' | 'show_type' | 'website' | 'copyright' | 'locked'>>
  & { listings?: Partial<Record<DirectoryId, string | null>> }

/** Corps de PATCH /api/cm/podcasts/episodes/{id} : textes, numéros et type (le son ne change pas). */
export type EpisodeInput = Partial<Pick<PodcastEpisode, 'title' | 'description' | 'episode_number' | 'season_number' | 'episode_type'>>

/** Clé de la fiche du compte d'une émission (« podcast:12 », route /account-sheet/[key]). */
export const showAccountKey = (id: number) => `podcast:${id}`

/** Ce que la personne peut faire dans la fiche : les réglages de l'émission sont au propriétaire seul (`can_manage` de
 *  l'émission ; absent d'une API qui ne le donne pas : `manage`, can_manage du compte) ; ses épisodes se modifient et
 *  se retirent dès qu'elle peut publier dessus (`can_edit`). */
export const showRights = (manage: boolean, show: Pick<PodcastShow, 'can_edit' | 'can_manage'> | null) =>
  ({ settings: show?.can_manage ?? manage, episodes: !!show?.can_edit })

// Modification d'un épisode

/** Valeurs saisies ; `number` et `season` restent du texte jusqu'à l'enregistrement. */
export interface EpisodeEdit { title: string; description: string; number: string; season: string; type: EpisodeType }

export const episodeEdit = (ep: Pick<PodcastEpisode, 'title' | 'description' | 'episode_number' | 'season_number' | 'episode_type'>): EpisodeEdit => ({
  title: ep.title, description: ep.description, number: ep.episode_number?.toString() ?? '',
  season: ep.season_number?.toString() ?? '', type: ep.episode_type,
})

/** Champ numérique saisi : vide → null ; un texte qui n'est pas un entier est refusé ensuite par episodeProblems. */
export const numberOrNull = (s: string): number | null => (s.trim() ? Number(s.trim()) : null)

/** Corps de la modification, ou le premier refus (clé française) avant tout appel. */
export function episodeEditBody(d: EpisodeEdit): { body: EpisodeInput; error?: undefined } | { error: string } {
  const body = { title: d.title.trim(), description: d.description, episode_number: numberOrNull(d.number),
    season_number: numberOrNull(d.season), episode_type: d.type }
  const problems = episodeProblems(body)
  return problems.length ? { error: EPISODE_PROBLEM_TEXT[problems[0]] } : { body }
}

/** Publication d'où vient l'épisode (fiche de publication), ou null. */
export const episodePostId = (ep: Pick<PodcastEpisode, 'source'>): number | null =>
  ep.source?.kind === 'post' && typeof ep.source.id === 'number' ? ep.source.id : null

// Fichier son d'une publication « Son »

export const UNSUPPORTED_SOUND = 'Son non pris en charge : MP3 ou M4A.'
export const EMPTY_FILE = 'Fichier vide ou illisible.'

/** Types proposés par le sélecteur de fichiers du téléphone pour un son MP3 ou M4A ; un M4A est déclaré sous l'un
 *  des types audio/mp4, audio/x-m4a, audio/m4a ou audio/mp4a-latm selon le téléphone. */
export const AUDIO_PICKER_TYPES = ['audio/mpeg', 'audio/mp4', 'audio/x-m4a', 'audio/m4a', 'audio/mp4a-latm']

export interface PickedFile { uri: string; name?: string | null; size: number; type?: string | null }

/** Nom déclaré au serveur : celui du sélecteur, sinon la fin de l'uri. */
export function pickedName(f: Pick<PickedFile, 'uri' | 'name'>): string {
  const given = (f.name || '').trim()
  if (given) return given
  const last = f.uri.split(/[?#]/)[0].split('/').pop() || ''
  try { return decodeURIComponent(last) || 'episode' } catch { return last || 'episode' }
}

/** Son choisi : nom et taille à déclarer, sinon le message du refus. Sans extension (fichier d'un fournisseur
 *  Android), le type déclaré par le téléphone décide. */
export function chooseSound(f: PickedFile): { name: string; size: number; error?: undefined } | { error: string } {
  const name = pickedName(f)
  const ext = (/\.([a-z0-9]+)$/i.exec(name)?.[1] || '').toLowerCase()
  const audio = ext ? AUDIO_EXTENSIONS.includes(ext) : AUDIO_PICKER_TYPES.includes((f.type || '').toLowerCase())
  if (!audio) return { error: UNSUPPORTED_SOUND }
  if (!(f.size > 0)) return { error: EMPTY_FILE }
  return { name, size: f.size }
}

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
