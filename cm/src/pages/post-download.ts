// Bouton Télécharger de la fiche Publication : fichiers lancés l'un après l'autre, nom enregistré, repli de la
// miniature et fichiers à relancer. Le plan (quels fichiers, dans quel ordre) vient de core/post-preview.ts.
import type { DownloadFile, PostPreviewImage } from '../core/post-preview.ts'

/** Nom proposé par un en-tête Content-Disposition (`filename*` en UTF-8 d'abord, puis `filename`). */
export function dispositionName(header: string | null | undefined): string | null {
  if (!header) return null
  const star = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(header)
  if (star) {
    try { return decodeURIComponent(star[1].trim().replaceAll('"', '')) } catch { /* encodage invalide : nom simple */ }
  }
  const plain = /filename\s*=\s*"([^"]*)"|filename\s*=\s*([^;]+)/.exec(header)
  const name = (plain?.[1] ?? plain?.[2] ?? '').trim()
  return name || null
}

const extOf = (name: string): string | null => /\.([a-z0-9]{2,5})$/i.exec(name)?.[1]?.toLowerCase() ?? null

/** Nom enregistré : celui du plan. La miniature peut être un PNG ou un JPEG selon la couverture envoyée :
 *  l'extension du serveur prime alors. */
export function savedName(file: DownloadFile, served: string | null): string {
  if (file.what !== 'thumbnail' || !served) return file.name
  const ext = extOf(served)
  const mine = extOf(file.name)
  return ext && mine && ext !== mine ? `${file.name.slice(0, -mine.length)}${ext}` : file.name
}

const statusOf = (e: unknown): number | null =>
  typeof e === 'object' && e !== null && typeof (e as { status?: unknown }).status === 'number' ? (e as { status: number }).status : null

/** Miniature introuvable (404 : ni couverture, ni image de la vidéo, ni image de la plateforme) : la miniature gardée
 *  en base la remplace. Jamais pour le fichier principal ni une diapo. */
export function fallbackFile(file: DownloadFile, error: unknown, preview: PostPreviewImage | null | undefined): DownloadFile | null {
  if (file.what !== 'thumbnail' || file.source === 'preview' || !preview || statusOf(error) !== 404) return null
  return { what: 'thumbnail', name: file.name.replace(/\.[a-z0-9]+$/i, '.webp'), mime: 'image/webp', source: 'preview' }
}

export interface DownloadRun { done: number; failed: DownloadFile[] }
export interface DownloadDeps<T> {
  fetch: (file: DownloadFile) => Promise<T>
  save: (file: DownloadFile, data: T) => void
  /** Après chaque fichier : enregistrés et ratés jusque-là. */
  onProgress: (done: number, failed: number) => void
  fallback?: (file: DownloadFile, error: unknown) => DownloadFile | null
}

/** Un fichier après l'autre, dans l'ordre du plan : un seul fichier en mémoire à la fois, et un retour « k / N » juste.
 *  Les fichiers ratés sont rendus tels qu'au plan, pour que « Réessayer » ne relance qu'eux. */
export async function runDownloads<T>(files: readonly DownloadFile[], deps: DownloadDeps<T>): Promise<DownloadRun> {
  let done = 0
  const failed: DownloadFile[] = []
  for (const file of files) {
    try {
      deps.save(file, await deps.fetch(file))
      done++
    } catch (e) {
      const alt = deps.fallback?.(file, e)
      try {
        if (!alt) throw e
        deps.save(alt, await deps.fetch(alt))
        done++
      } catch {
        failed.push(file)
      }
    }
    deps.onProgress(done, failed.length)
  }
  return { done, failed }
}
