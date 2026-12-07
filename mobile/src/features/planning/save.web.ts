// Version web : le navigateur télécharge lui-même chaque fichier (lien signé), sans Galerie ni partage de fichier.
import { openLink } from './media'

export const galleryAccess = async () => true

export async function downloadFile(url: string): Promise<string> {
  await openLink(url)
  return url
}

export async function storeFile() { /* le navigateur a déjà enregistré le fichier */ }

export const openSettings = () => {}
