// Fichiers d'un clip créé (MP4, projet HyperFrames) : téléchargés dans le cache de l'app avec la session, puis partagés
// ou enregistrés dans la galerie. Ces fichiers sont réservés à l'administration vérifiée : un téléchargement refusé
// (session expirée ou sans second facteur) re-vérifie la session puis recommence une fois.
// Un fichier partagé reste dans le cache jusqu'au partage suivant : sur Android, la feuille de partage rend la main
// quand le sélecteur se ferme, avant que l'appli choisie ait lu le fichier.
import { Directory, File, Paths } from 'expo-file-system'
import * as MediaLibrary from 'expo-media-library/legacy'
import * as Sharing from 'expo-sharing'
import { clipFileName } from '../../../core/clip-jobs.ts'
import { clipFilePath, type Clip } from '../../../core/clip.ts'
import { API_URL, authHeaders } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { getStatus } from '../api'

export type ClipFile = 'clip.mp4' | 'hyperframes.zip'

const MIME: Record<ClipFile, string> = { 'clip.mp4': 'video/mp4', 'hyperframes.zip': 'application/zip' }
const UTI: Record<ClipFile, string> = { 'clip.mp4': 'public.mpeg-4', 'hyperframes.zip': 'public.zip-archive' }

const localName = (clip: Pick<Clip, 'title'>, name: ClipFile) =>
  name === 'clip.mp4' ? `${clipFileName(clip.title)}.mp4` : `${clipFileName(clip.title)}-hyperframes.zip`

function removeQuietly(uri: string) {
  try { const f = new File(uri); if (f.exists) f.delete() } catch { /* déjà effacé */ }
}

async function downloadTo(dir: Directory, jobId: string, clip: Clip, name: ClipFile, onProgress?: (part: number) => void): Promise<string> {
  if (!dir.exists) dir.create({ intermediates: true, idempotent: true })
  const dest = new File(dir, localName(clip, name))
  const url = API_URL + clipFilePath(jobId, clip.id, name, clip.rendered_at, name === 'clip.mp4')
  const get = async () => (await File.downloadFileAsync(url, dest, {
    headers: await authHeaders(), idempotent: true,
    onProgress: p => { if (p.totalBytes > 0) onProgress?.(p.bytesWritten / p.totalBytes) },
  })).uri
  try { return await get() }
  catch {
    removeQuietly(dest.uri)
    await getStatus()
    try { return await get() }
    catch (e) { removeQuietly(dest.uri); throw new Error(t('Téléchargement impossible : {error}', { error: (e as Error)?.message || t('Erreur') }), { cause: e }) }
  }
}

/** Télécharge un fichier du clip dans le cache ; rend son adresse locale. `onProgress` : part reçue (0-1), si connue. */
export function downloadClipFile(jobId: string, clip: Clip, name: ClipFile, onProgress?: (part: number) => void): Promise<string> {
  return downloadTo(new Directory(Paths.cache, 'clip'), jobId, clip, name, onProgress)
}

/** Télécharge un fichier à partager, après avoir effacé ceux des partages précédents. */
export function downloadClipFileToShare(jobId: string, clip: Clip, name: ClipFile, onProgress?: (part: number) => void): Promise<string> {
  const dir = new Directory(Paths.cache, 'clip-partage')
  try { if (dir.exists) dir.delete() } catch { /* fichier encore ouvert : écrasé par le téléchargement */ }
  return downloadTo(dir, jobId, clip, name, onProgress)
}

/** Feuille de partage du système avec un fichier téléchargé par `downloadClipFileToShare`. */
export async function shareClipFile(uri: string, name: ClipFile): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) throw new Error(t('Le partage n’est pas disponible sur cet appareil.'))
  await Sharing.shareAsync(uri, { mimeType: MIME[name], UTI: UTI[name], dialogTitle: t('Partager le clip') })
}

/** Enregistre le MP4 du clip dans la galerie. Écriture seule : aucun accès en lecture à la galerie n'est demandé. */
export async function saveClipToGallery(jobId: string, clip: Clip, onProgress?: (part: number) => void): Promise<void> {
  const uri = await downloadClipFile(jobId, clip, 'clip.mp4', onProgress)
  try {
    const perm = await MediaLibrary.requestPermissionsAsync(true)
    if (!perm.granted) throw new Error(t('Accès à la galerie refusé : autorisez-le dans les réglages du téléphone.'))
    await MediaLibrary.saveToLibraryAsync(uri)
  } finally { removeQuietly(uri) }
}
