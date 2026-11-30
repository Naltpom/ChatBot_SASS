// Téléchargement d'une vidéo ou d'une miniature dans l'app (Nathan, 30/11/2026) : avant, le lien signé partait dans
// Chrome. Le fichier est téléchargé dans le cache de l'app (nom donné par le serveur : cm-<id>-video.mp4,
// cm-<id>-miniature.jpg), enregistré dans la Galerie, puis proposé au partage (Instagram, WhatsApp…).
// Android 13 et plus : aucune permission pour enregistrer ses propres fichiers ; avant : « écriture » seulement. Jamais
// READ_MEDIA_IMAGES / READ_MEDIA_VIDEO (app.json : granularPermissions vide), que Google Play réserve aux galeries.
import { Directory, File, Paths } from 'expo-file-system'
import * as MediaLibrary from 'expo-media-library/legacy'
import * as Sharing from 'expo-sharing'

export type Saved = { uri: string; gallery: boolean }

/** Télécharge `url` dans l'app puis l'enregistre dans la Galerie. `gallery` faux : refusé, le fichier reste partageable. */
export async function saveToGallery(url: string): Promise<Saved> {
  const dir = new Directory(Paths.cache, 'telechargements')
  if (!dir.exists) dir.create({ intermediates: true, idempotent: true })
  const file = await File.downloadFileAsync(url, dir, { idempotent: true })
  const perm = await MediaLibrary.requestPermissionsAsync(true)
  if (!perm.granted) return { uri: file.uri, gallery: false }
  await MediaLibrary.saveToLibraryAsync(file.uri)
  return { uri: file.uri, gallery: true }
}

export const canShare = () => Sharing.isAvailableAsync().catch(() => false)

/** Feuille de partage du système avec le fichier téléchargé. */
export async function shareFile(uri: string, mimeType: string, title: string) {
  await Sharing.shareAsync(uri, { mimeType, dialogTitle: title })
}
