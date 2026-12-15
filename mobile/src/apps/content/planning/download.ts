// Téléchargements des publications : une file par publication, gardée au niveau du module pour survivre à la
// navigation (la fiche peut être quittée pendant le téléchargement), reprise au retour au premier plan.
// Lue par les écrans avec useDownload ; aucune boîte ni notification : le bandeau de DownloadButton suffit.
import { useSyncExternalStore } from 'react'
import { AppState, Platform } from 'react-native'
import type { DownloadPlan } from '../../../core/socle/post-preview.ts'
import { downloadLink } from '../../../lib/api'
import { authHeaders } from '../../../lib/http'
import {
  afterFailure, DONE_BANNER_MS, fileStep, isRunning, leftovers, linkRequest, mimeOf, needsGallery, newJob, nextPending, retryDelay,
  retryMissing, saveTarget, savedName, withFile, type DownloadJob, type JobFile,
} from './download-logic'
import { apiUrl } from './media'
import { downloadFile, galleryAccess, localExists, removeLocal, storeFile } from './save'

const jobs = new Map<number, DownloadJob>()
const listeners = new Set<() => void>()
const hideTimers = new Map<number, ReturnType<typeof setTimeout>>()
let waitingForeground: (() => void)[] = []

const emit = () => listeners.forEach(fn => fn())
function put(job: DownloadJob) { jobs.set(job.postId, job); emit() }
function drop(postId: number) { jobs.delete(postId); emit() }
const isForeground = () => AppState.currentState === 'active'

AppState.addEventListener('change', s => {
  if (s !== 'active') return
  const waiting = waitingForeground
  waitingForeground = []
  waiting.forEach(fn => fn())
})
/** Résolue au retour dans l'app (tout de suite si elle est déjà au premier plan). */
const whenForeground = (): Promise<void> =>
  isForeground() ? Promise.resolve() : new Promise(resolve => { waitingForeground.push(resolve) })
const sleep = (ms: number) => new Promise<void>(resolve => { setTimeout(resolve, ms) })

async function fetchFile(job: DownloadJob, f: JobFile): Promise<string> {
  const req = linkRequest(f)
  if (req) {
    const { url } = await downloadLink(job.postId, req.kind, req.index)
    return downloadFile(url, savedName(f))
  }
  if (!job.previewUrl) throw new Error('no preview')
  return downloadFile(apiUrl(job.previewUrl, null), f.name, await authHeaders())
}

/** Télécharge le fichier `i` s'il n'est pas déjà dans le cache (gardé dans la file aussitôt), puis le range. */
async function fetchAndStore(job: DownloadJob, i: number): Promise<void> {
  const f = job.files[i]
  let uri = fileStep(f, localExists) === 'store' ? f.local : null
  if (!uri) {
    uri = await fetchFile(job, f)
    update(job.postId, i, { local: uri })
  }
  const mime = mimeOf(f)
  const target = saveTarget(mime, Platform.OS)
  if (target === 'share') await whenForeground()
  await storeFile(uri, target, mime, job.title)
}

function update(postId: number, i: number, patch: Parameters<typeof withFile>[2]): DownloadJob | null {
  const job = jobs.get(postId)
  if (!job) return null
  const next = withFile(job, i, patch)
  put(next)
  return next
}

/** Le bandeau « enregistré » reste quelques secondes devant la personne : compté seulement une fois revenue dans l'app. */
async function hideWhenSeen(postId: number) {
  await whenForeground()
  clearTimeout(hideTimers.get(postId))
  hideTimers.set(postId, setTimeout(() => {
    hideTimers.delete(postId)
    const job = jobs.get(postId)
    if (job && !isRunning(job) && job.files.every(f => f.state === 'done')) drop(postId)
  }, DONE_BANNER_MS))
}

async function run(postId: number) {
  for (;;) {
    const job = jobs.get(postId)
    if (!job) return
    const i = nextPending(job)
    if (i < 0) break
    const file = job.files[i]
    update(postId, i, { state: 'running' })
    try {
      await fetchAndStore(job, i)
      update(postId, i, { state: 'done', local: null })
    } catch {
      const foreground = isForeground()
      const after = afterFailure(file, foreground)
      update(postId, i, after)
      if (!foreground) await whenForeground()
      else if (after.state === 'pending') await sleep(retryDelay(after.attempts))
    }
  }
  const job = jobs.get(postId)
  if (job && job.files.every(f => f.state === 'done')) hideWhenSeen(postId).catch(() => {})
}

/** Bouton Télécharger : l'accès à la Galerie est demandé ici, à l'appui, puis la file part. Sans effet si une file
 *  tourne déjà pour cette publication. */
export async function startDownload(post: { id: number; title?: string | null; preview?: { url: string } | null }, plan: DownloadPlan): Promise<void> {
  if (isRunning(jobs.get(post.id)) || !plan.files.length) return
  clearTimeout(hideTimers.get(post.id))
  leftovers(jobs.get(post.id)).forEach(removeLocal)
  const job = newJob(post, plan)
  if (needsGallery(job.files, Platform.OS) && !(await galleryAccess().catch(() => false))) { put({ ...job, denied: true }); return }
  put(job)
  run(post.id).catch(() => {})
}

/** « Réessayer » : relance seulement les fichiers non enregistrés. */
export async function retryDownload(postId: number): Promise<void> {
  const job = jobs.get(postId)
  if (!job || isRunning(job)) return
  if (needsGallery(job.files, Platform.OS) && !(await galleryAccess().catch(() => false))) { put({ ...job, denied: true }); return }
  put(retryMissing(job))
  run(postId).catch(() => {})
}

const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }

/** File de la publication (null : rien en cours ni à montrer). */
export function useDownload(postId: number): DownloadJob | null {
  return useSyncExternalStore(subscribe, () => jobs.get(postId) ?? null)
}
