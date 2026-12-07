// Enregistrement d'un fichier de publication sur le téléphone : téléchargé dans le cache de l'app, puis rangé dans la
// Galerie (Musique pour un son sous Android) ou, pour un son sur iPhone, proposé par la feuille de partage ; la copie du
// cache est effacée une fois rangée.
// Android 13 et plus : aucune permission pour enregistrer ses propres fichiers ; avant : « écriture » seulement. Jamais
// READ_MEDIA_IMAGES / READ_MEDIA_VIDEO (app.json : granularPermissions vide), que Google Play réserve aux galeries.
import { Directory, File, Paths } from 'expo-file-system'
import * as MediaLibrary from 'expo-media-library/legacy'
import * as Sharing from 'expo-sharing'
import { Linking } from 'react-native'
import type { SaveTarget } from './download-logic'

const cacheDir = () => {
  const dir = new Directory(Paths.cache, 'telechargements')
  if (!dir.exists) dir.create({ intermediates: true, idempotent: true })
  return dir
}

/** Accès à la Galerie, demandé seulement s'il manque. À appeler au premier plan : la demande a besoin de l'écran de
 *  l'app, et échoue si elle part pendant que la personne est dans une autre app. */
export async function galleryAccess(): Promise<boolean> {
  const now = await MediaLibrary.getPermissionsAsync(true)
  if (now.granted) return true
  if (!now.canAskAgain) return false
  return (await MediaLibrary.requestPermissionsAsync(true)).granted
}

/** Télécharge `url` dans le cache de l'app et rend son adresse locale. `name` null : nom donné par le serveur.
 *  Avec un nom, tâche de téléchargement : sur iPhone, session d'arrière-plan qui continue quand l'app est quittée. */
export async function downloadFile(url: string, name: string | null, headers?: Record<string, string>): Promise<string> {
  const dir = cacheDir()
  if (!name) return (await File.downloadFileAsync(url, dir, { idempotent: true, headers })).uri
  const dest = new File(dir, name)
  if (dest.exists) dest.delete()
  const task = File.createDownloadTask(url, dest, { headers, sessionType: 'background' })
  try {
    const file = await task.downloadAsync()
    if (!file) throw new Error('download paused')
    return file.uri
  } finally {
    task.release()
  }
}

/** Range le fichier téléchargé : Galerie, ou feuille de partage (son sur iPhone, au premier plan). */
export async function storeFile(uri: string, target: SaveTarget, mimeType: string | null, title: string): Promise<void> {
  if (target === 'share') await Sharing.shareAsync(uri, { mimeType: mimeType ?? undefined, dialogTitle: title })
  else await MediaLibrary.saveToLibraryAsync(uri)
  removeLocal(uri)
}

export function localExists(uri: string): boolean {
  try { return new File(uri).exists } catch { return false }
}

/** Efface une copie du cache ; sans effet si elle n'y est plus. */
export function removeLocal(uri: string): void {
  try {
    const f = new File(uri)
    if (f.exists) f.delete()
  } catch { /* cache vidé par le système entre-temps */ }
}

export const openSettings = () => { Linking.openSettings().catch(() => {}) }
