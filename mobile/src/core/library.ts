// FICHIER COPIÉ depuis shared/cm-core/library.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Bibliothèque (cartes vidéo et dossiers Drive) : règles et textes communs au site (pages/Library.tsx) et à l'app
// (features/library/components.tsx, app/(tabs)/library.tsx).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// La traduction est celle du projet, passée en paramètre `t` : les vérifications i18n des deux projets voient ainsi
// ces textes et exigent leur traduction anglaise dans le dictionnaire commun (i18n-en-*.ts).

import type { Order } from './api-base.ts'
import type { Asset, Source } from './api-library.ts'
import type { Translate } from './i18n.ts'

/** Pastille de la carte vidéo : publiée, programmée, réserve, en attente, sinon « Nouvelle » (`fresh` : couleur
 *  d'accent). Le libellé est déjà traduit. */
export function assetBadge(a: Pick<Asset, 'published' | 'scheduled' | 'kind'>, t: Translate): { label: string; fresh: boolean } {
  if (a.published > 0 || a.kind === 'published') return { label: t('Publiée'), fresh: false }
  if (a.scheduled > 0 || a.kind === 'routine') return { label: t('Programmée'), fresh: false }
  if (a.kind === 'reserve') return { label: t('Réserve'), fresh: false }
  if (a.kind === 'waiting') return { label: t('En attente'), fresh: false }
  return { label: t('Nouvelle'), fresh: true }
}

/** Ligne d'infos d'un dossier Drive, sans la date de dernière lecture (ajoutée par l'écran, mise en forme locale). */
export function sourceLine(s: Pick<Source, 'videos' | 'new' | 'role' | 'can_upload'>, t: Translate): string {
  const parts = [s.videos > 1 ? t('{n} vidéos', { n: s.videos }) : t('{n} vidéo', { n: s.videos })]
  if (s.new) parts.push(t('{n} à publier', { n: s.new }))
  parts.push(s.role === 'writer' ? t('Éditeur') : t('Lecteur'))
  if (s.role === 'writer' && s.can_upload === false) parts.push(t('dépôt de fichiers refusé par Google'))
  if (s.can_upload === true) parts.push(t('archivage direct'))
  return parts.join(' · ')
}

/** Tris de la liste des vidéos (valeur envoyée au serveur, libellé français passé à t par l'écran). */
export type AssetSort = 'recent' | 'name' | 'duration' | 'size'
export const ASSET_SORTS: [AssetSort, string][] = [['recent', 'Date d’ajout'], ['name', 'Nom'], ['duration', 'Durée'], ['size', 'Taille']]

/** Sens naturel d'un tri : le nom de A à Z, le reste du plus grand (ou plus récent) au plus petit. */
export const assetNaturalOrder = (s: AssetSort): Order => (s === 'name' ? 'asc' : 'desc')
