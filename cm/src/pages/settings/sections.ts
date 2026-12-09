// Rubriques des Réglages, dans l'ordre du sommaire (mêmes noms que dans l'app). Chacune a sa vraie adresse :
// /reglages/<id>. Fichier léger (sans React) : la coque (titre de la barre du haut) le lit sans charger la page.
import type { IconName } from '../../components/ui'

export type SectionId = 'compte' | 'preferences' | 'apps' | 'notifications' | 'securite' | 'stockage' | 'assistant-ia' | 'connexions-ia' | 'aide'

/** `short` : titre de la barre du haut (téléphone : place comptée) ; `label` reste celui du sommaire et de la page. */
export const SECTIONS: { id: SectionId; label: string; short?: string; icon: IconName }[] = [
  { id: 'compte', label: 'Mon compte', icon: 'users' },
  { id: 'preferences', label: 'Préférences', icon: 'settings' },
  { id: 'apps', label: 'Apps', icon: 'grid' },
  { id: 'notifications', label: 'Notifications', icon: 'bell' },
  { id: 'securite', label: 'Sécurité et connexion', short: 'Sécurité', icon: 'shield' },
  { id: 'stockage', label: 'Stockage', icon: 'layers' },
  { id: 'assistant-ia', label: 'Assistant IA', icon: 'bolt' },
  { id: 'connexions-ia', label: 'Connexions IA', icon: 'link' },
  { id: 'aide', label: 'Aide et avis', icon: 'info' },
]

/** Anciennes ancres de /reglages (liens d'e-mails, favoris, cloche) → rubrique. */
const OLD_ANCHORS: Record<string, SectionId> = {
  notifications: 'notifications', '2fa': 'securite', securite: 'securite', 'mot-de-passe': 'compte', supprimer: 'compte',
  compte: 'compte', apparence: 'preferences', preferences: 'preferences', stockage: 'stockage', aide: 'aide', avis: 'aide',
}

/** Adresse de la rubrique pour une ancienne adresse de /reglages (#ancre, ?avis=1) ; null : le sommaire. */
export function legacyTarget(hash: string, search: string): string | null {
  if (new URLSearchParams(search).get('avis') === '1') return '/reglages/aide?avis=1'
  const id = OLD_ANCHORS[hash.replace(/^#/, '')]
  return id ? `/reglages/${id}` : null
}
