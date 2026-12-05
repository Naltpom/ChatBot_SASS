// Podcasts dans l'app : corps d'un épisode selon sa sortie, fichier son accepté, morceaux encore à envoyer, image de
// l'émission, épisodes en préparation. Les règles partagées avec le site sont dans core/podcast.ts ; les textes
// rendus sont des clés françaises, traduites par l'écran (t()).
import { DIRECTORIES, IMAGE_MAX_BYTES, audioFileKind, imageSideOk } from '../../core/podcast.ts'
import type { Directory, DirectoryId, EpisodeType, PodcastEpisode, PodcastShow } from '../../core/podcast.ts'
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

/** Suite d'un envoi d'après l'épisode relu au serveur : `nothing`, il n'attend plus de fichier ; `unknown`, il en attend
 *  un sans dire où en est l'envoi ; `send`, les morceaux manquants (aucun : seulement /complete) et la part déjà reçue. */
export type ResumePlan =
  | { kind: 'nothing' }
  | { kind: 'unknown' }
  | { kind: 'send'; upload: UploadState; parts: Part[]; share: number }

export function resumePlan(ep: Pick<PodcastEpisode, 'audio_state' | 'upload'>): ResumePlan {
  if (ep.audio_state !== 'receiving') return { kind: 'nothing' }
  const up = ep.upload
  if (!up) return { kind: 'unknown' }
  return { kind: 'send', upload: up, parts: partsToSend(up), share: up.size > 0 ? Math.min(1, up.received_bytes / up.size) : 1 }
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

// Relecture

/** Délai entre deux relectures de l'émission tant qu'un épisode est en préparation. */
export const REFRESH_MS = 5000

export const isPreparing = (e: Pick<PodcastEpisode, 'state'>) => e.state === 'receiving' || e.state === 'processing'

// Affichage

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
