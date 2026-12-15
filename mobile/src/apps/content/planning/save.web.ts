// Version web : le navigateur télécharge lui-même chaque fichier (lien signé), sans Galerie ni partage de fichier.
import { openLink } from '../../../ui/open-link'

export const galleryAccess = async () => true

export async function downloadFile(url: string): Promise<string> {
  await openLink(url)
  return url
}

export async function storeFile() { /* le navigateur a déjà enregistré le fichier */ }

/** Rien à reprendre : le navigateur refait tout le téléchargement. */
export const localExists = () => false
export const removeLocal = () => {}

export const openSettings = () => {}
