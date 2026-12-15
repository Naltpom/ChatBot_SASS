// Fiche d'une publication, logique propre à l'app : taille du cadre de l'aperçu, et file du bouton Télécharger (état
// de chaque fichier, essais bornés, où ranger chaque fichier, texte du bandeau). Pur : PostPreview affiche, download.ts
// fait les appels et les enregistrements.
import { downloadStatus, type DownloadFile, type DownloadPlan, type PreviewLayout, type TextRef } from '../../../core/socle/post-preview.ts'

/** Part de la hauteur de l'écran que l'aperçu ne dépasse pas : la suite de la fiche reste visible. */
const FRAME_MAX_SCREEN = 0.6
/** Cadre de l'aperçu : toute la largeur donnée, hauteur au ratio, plafonnée (bandes neutres autour du média). */
export function frameSize(ratio: number, width: number, screenHeight: number): { width: number; height: number } {
  return { width, height: Math.round(Math.min(width / ratio, screenHeight * FRAME_MAX_SCREEN)) }
}

/** Cadre d'une nature générique (inconnue de l'app) : celui de son fichier, carrousel s'il a des éléments. */
export function frameLayout(layout: PreviewLayout, mime: string | null | undefined, itemCount: number): PreviewLayout {
  if (layout !== 'generic') return layout
  if (itemCount > 0) return 'carousel'
  const family = (mime || '').split('/')[0]
  return family === 'video' ? 'video' : family === 'image' ? 'image' : family === 'audio' ? 'audio' : 'generic'
}

/** Texte replié au-delà d'environ 12 lignes (« Voir plus »). */
export const CLAMP_LINES = 12
const CLAMP_CHARS = 480
export const needsClamp = (text: string): boolean => text.length > CLAMP_CHARS || text.split('\n').length > CLAMP_LINES

/** Essais d'un fichier au premier plan avant de le dire « non enregistré » (« Réessayer » repart de zéro). */
export const MAX_ATTEMPTS = 3
/** Attente avant l'essai suivant, par essai déjà fait. */
const RETRY_DELAYS_MS = [2000, 5000] as const
/** Durée du bandeau « n fichiers enregistrés », comptée au premier plan. */
export const DONE_BANNER_MS = 4000

export type FileState = 'pending' | 'running' | 'done' | 'failed'
export interface JobFile extends DownloadFile {
  state: FileState
  attempts: number
  /** Copie téléchargée dans le cache, pas encore rangée : un nouvel essai ne refait que le rangement. */
  local: string | null
}
type FilePatch = Partial<Pick<JobFile, 'state' | 'attempts' | 'local'>>
export interface DownloadJob {
  postId: number
  /** Titre de la feuille de partage (son sur iPhone). */
  title: string
  /** Adresse de la miniature en base (fichier `source: 'preview'`). */
  previewUrl: string | null
  files: JobFile[]
  /** Accès à la Galerie refusé : rien n'est lancé. */
  denied: boolean
  notice: string | null
}

export function newJob(post: { id: number; title?: string | null; preview?: { url: string } | null }, plan: DownloadPlan): DownloadJob {
  return {
    postId: post.id, title: post.title || '', previewUrl: post.preview?.url ?? null,
    files: plan.files.map(f => ({ ...f, state: 'pending', attempts: 0, local: null })), denied: false, notice: plan.notice,
  }
}

export const nextPending = (job: DownloadJob): number => job.files.findIndex(f => f.state === 'pending')
export const isRunning = (job: DownloadJob | null | undefined): boolean =>
  !!job && !job.denied && job.files.some(f => f.state === 'pending' || f.state === 'running')

export function withFile(job: DownloadJob, i: number, patch: FilePatch): DownloadJob {
  return { ...job, files: job.files.map((f, k) => (k === i ? { ...f, ...patch } : f)) }
}

/** Échec d'un fichier. App en arrière-plan (réseau coupé par le système) : l'essai ne compte pas, il reprend au retour
 *  au premier plan. Au premier plan : nouvel essai tant qu'il en reste. */
export function afterFailure(f: Pick<JobFile, 'attempts'>, foreground: boolean): Pick<JobFile, 'state' | 'attempts'> {
  if (!foreground) return { state: 'pending', attempts: f.attempts }
  const attempts = f.attempts + 1
  return { state: attempts < MAX_ATTEMPTS ? 'pending' : 'failed', attempts }
}

/** Étape à faire pour un fichier : le télécharger, ou seulement ranger la copie du cache si elle y est encore. */
export const fileStep = (f: Pick<JobFile, 'local'>, localExists: (uri: string) => boolean): 'fetch' | 'store' =>
  f.local && localExists(f.local) ? 'store' : 'fetch'

/** Copies du cache encore là (pas rangées), à effacer quand la file est remplacée. */
export const leftovers = (job: DownloadJob | null | undefined): string[] =>
  job ? job.files.flatMap(f => (f.local ? [f.local] : [])) : []

/** Attente avant de relancer un fichier qui a déjà échoué `attempts` fois. */
export const retryDelay = (attempts: number): number =>
  RETRY_DELAYS_MS[Math.min(Math.max(attempts, 1), RETRY_DELAYS_MS.length) - 1]

/** « Réessayer » : seulement les fichiers non enregistrés, avec tous leurs essais ; une copie déjà téléchargée sert encore. */
export function retryMissing(job: DownloadJob): DownloadJob {
  return { ...job, denied: false, files: job.files.map(f => (f.state === 'failed' ? { ...f, state: 'pending', attempts: 0 } : f)) }
}

export type SaveTarget = 'gallery' | 'share'
/** Photos (iPhone) n'accepte pas le son : feuille de partage pour lui seul. Android range le son dans Musique. */
export function saveTarget(mime: string | null, os: string): SaveTarget {
  return os === 'ios' && (mime || '').startsWith('audio/') ? 'share' : 'gallery'
}

const MIME_BY_EXT: Readonly<Record<string, string>> = {
  mp4: 'video/mp4', mov: 'video/quicktime', jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp',
  gif: 'image/gif', mp3: 'audio/mpeg', m4a: 'audio/mp4',
}
/** Type d'un fichier : celui du plan, sinon déduit de son extension. */
export function mimeOf(f: Pick<DownloadFile, 'mime' | 'name'>): string | null {
  if (f.mime) return f.mime
  const ext = /\.([a-z0-9]+)$/i.exec(f.name)?.[1]?.toLowerCase()
  return ext ? MIME_BY_EXT[ext] ?? null : null
}

/** L'accès à la Galerie se demande à l'appui, au premier plan : le système refuse une demande faite en arrière-plan. */
export const needsGallery = (files: readonly Pick<DownloadFile, 'mime' | 'name'>[], os: string): boolean =>
  files.some(f => saveTarget(mimeOf(f), os) === 'gallery')

/** Lien signé à demander (download-link) ; null : miniature en base, lue avec la session. */
export function linkRequest(f: DownloadFile): { kind: 'video' | 'thumbnail' | 'item'; index?: number } | null {
  if (f.source === 'preview') return null
  if (f.what === 'item') return { kind: 'item', index: f.index ?? 0 }
  return { kind: f.what === 'media' ? 'video' : 'thumbnail' }
}

/** Nom du fichier enregistré ; null pour la miniature : le serveur donne son extension (jpg ou png). */
export const savedName = (f: DownloadFile): string | null => (f.what === 'thumbnail' && f.source !== 'preview' ? null : f.name)

export interface Banner {
  state: 'progress' | 'done' | 'failed' | 'denied'
  text: TextRef
  /** « Réessayer » (fichiers non enregistrés). */
  retry: boolean
  /** « Ouvrir les réglages » (accès à la Galerie refusé). */
  settings: boolean
  notice: TextRef | null
}

/** Bandeau sous le bouton : en cours, enregistré, échec, ou accès refusé. */
export function bannerOf(job: DownloadJob): Banner {
  const notice = job.notice ? { key: job.notice } : null
  if (job.denied) return { state: 'denied', text: { key: 'Accès à la Galerie refusé' }, retry: false, settings: true, notice: null }
  const done = job.files.filter(f => f.state === 'done').length
  const failed = job.files.filter(f => f.state === 'failed').length
  const s = downloadStatus(done, job.files.length, failed)
  return { state: s.state, text: { key: s.key, params: s.params }, retry: s.state === 'failed', settings: false, notice }
}
