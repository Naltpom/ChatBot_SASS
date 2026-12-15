// Ouvre un lien externe ; s'il ne s'ouvre pas, l'adresse est montrée.
import { Linking } from 'react-native'
import { t } from '../lib/i18n'
import { showDialog } from './dialog'

/** Ouvre un lien externe (la publication sur la plateforme, le dossier Drive). */
export async function openLink(url: string) {
  try { await Linking.openURL(url) } catch { showDialog(t('Lien impossible à ouvrir'), url) }
}
