// Version web : le navigateur télécharge lui-même le fichier (lien signé), pas de Galerie ni de partage de fichier.
import { openWebPage } from '../../lib/open-web'

export type Saved = { uri: string; gallery: boolean }

export async function saveToGallery(url: string): Promise<Saved> {
  // Lien signé reçu après une attente réseau : nouvel onglet si le navigateur le permet, sinon cet onglet (le
  // fichier se télécharge, la page reste).
  openWebPage(url)
  return { uri: url, gallery: false }
}

export const canShare = async () => false

export async function shareFile(_uri: string, _mimeType: string, _title: string) { /* rien sur le web */ }
