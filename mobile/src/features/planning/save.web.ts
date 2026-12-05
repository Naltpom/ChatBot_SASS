// Version web : le navigateur télécharge lui-même le fichier (lien signé), pas de Galerie ni de partage de fichier.
import { openLink } from './media'

export type Saved = { uri: string; gallery: boolean }

export async function saveToGallery(url: string): Promise<Saved> {
  await openLink(url)
  return { uri: url, gallery: false }
}

export const canShare = async () => false

export async function shareFile() { /* rien sur le web */ }
