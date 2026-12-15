// Choix dans le téléphone pour la Nouvelle publication : vidéo, couverture Instagram, image, son, éléments d'un
// carrousel, story (photo ou vidéo), document PDF. Chaque fonction rend le fichier choisi (rien si on annule) et affiche elle-même l'erreur de la galerie.
import * as ImagePicker from 'expo-image-picker'
import { File } from 'expo-file-system'
import { t } from '../../../lib/i18n'
import { showDialog } from '../../../ui/dialog'
import { fileNameOf, imageNameOf } from './compose'
import { pickSound } from './media'

export interface PickedVideo { uri: string; name: string; size: number; duration: number | null; mime: string | null }
export interface Cover { uri: string; mime: string }

/** La galerie ne donne pas toujours la taille : on la lit sur le fichier. */
function sizeOf(uri: string, known: number | null | undefined): number {
  if (known) return known
  try { return new File(uri).size || 0 } catch { return 0 }
}

const galleryError = (e: unknown) => showDialog(t('Galerie indisponible'), (e as Error).message)

export async function pickVideoFile(): Promise<PickedVideo | null> {
  try {
    await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 })
    if (r.canceled || !r.assets?.length) return null
    const a = r.assets[0]
    const name = fileNameOf(a.uri, a.fileName, a.mimeType)
    return { uri: a.uri, name, size: sizeOf(a.uri, a.fileSize), duration: a.duration != null ? a.duration / 1000 : null, mime: a.mimeType || null }
  } catch (e) { galleryError(e); return null }
}

export async function pickCoverFile(): Promise<Cover | null> {
  try {
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, quality: 0.9 })
    if (r.canceled || !r.assets?.length) return null
    const a = r.assets[0]
    if (a.fileSize && a.fileSize > 8 * 1024 * 1024) { showDialog(t('Image trop lourde'), t('JPEG ou PNG, 8 Mo au plus.')); return null }
    return { uri: a.uri, mime: a.mimeType === 'image/png' ? 'image/png' : 'image/jpeg' }
  } catch (e) { galleryError(e); return null }
}

/** Image d'une publication Threads ou Facebook. */
export async function pickImageFile(): Promise<PickedVideo | null> {
  try {
    await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, quality: 1 })
    if (r.canceled || !r.assets?.length) return null
    const a = r.assets[0]
    return { uri: a.uri, name: imageNameOf(a.uri, a.fileName, a.mimeType), size: sizeOf(a.uri, a.fileSize), duration: null, mime: a.mimeType || null }
  } catch (e) { galleryError(e); return null }
}

/** Son d'un épisode de podcast. */
export async function pickSoundFile(): Promise<PickedVideo | null> {
  try {
    const r = await pickSound()
    if (!r) return null
    if (r.error !== undefined) { showDialog(t(r.error)); return null }
    return { uri: r.file.uri, name: r.file.name, size: r.file.size, duration: null, mime: r.file.type || null }
  } catch { showDialog(t('Lecture du fichier impossible.')); return null }
}

/** Images et vidéos d'un carrousel Threads, `room` au plus (au moins un choix proposé). */
export async function pickItemFiles(room: number): Promise<PickedVideo[]> {
  try {
    await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images', 'videos'], allowsMultipleSelection: true,
      selectionLimit: Math.max(1, room), allowsEditing: false, quality: 1 })
    if (r.canceled || !r.assets?.length) return []
    return r.assets.map(a => {
      const isVideo = a.type === 'video' || (a.mimeType || '').startsWith('video/')
      return { uri: a.uri, name: isVideo ? fileNameOf(a.uri, a.fileName, a.mimeType) : imageNameOf(a.uri, a.fileName, a.mimeType), size: sizeOf(a.uri, a.fileSize),
        duration: a.duration != null ? a.duration / 1000 : null, mime: a.mimeType || (isVideo ? 'video/mp4' : 'image/jpeg') }
    })
  } catch (e) { galleryError(e); return [] }
}

/** Photo ou vidéo d'une story. */
export async function pickStoryFile(): Promise<PickedVideo | null> {
  return (await pickItemFiles(1))[0] ?? null
}

/** Document PDF (LinkedIn), choisi dans les fichiers du téléphone. */
export async function pickDocumentFile(): Promise<PickedVideo | null> {
  try {
    const r = await File.pickFileAsync({ mimeTypes: ['application/pdf'] })
    if (!r || r.canceled) return null
    return { uri: r.result.uri, name: r.result.name, size: sizeOf(r.result.uri, r.result.size), duration: null, mime: r.result.type || 'application/pdf' }
  } catch { showDialog(t('Lecture du fichier impossible.')); return null }
}
