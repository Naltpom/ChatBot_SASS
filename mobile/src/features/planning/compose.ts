// Nouvelle publication : ce qui reste propre à l'app. Les règles (natures, réglages par réseau, problèmes, corps de
// POST /api/cm/posts, dates et créneaux) sont communes avec le site : src/core/compose-kinds.ts, composer.ts,
// compose-flow.ts et compose-dates.ts. Ici : les fichiers du téléphone (noms, versions d'essai Instagram) et la clé
// d'un compte sous le nom de l'écran de rédaction.
import { accountKey as accKey } from '../../core/accounts.ts'
import type { InstaOpts as CoreInstaOpts, Opts as CoreOpts } from '../../core/composer.ts'

// Clé « plateforme:id » : la même partout (core/accounts.ts), gardée sous ce nom pour l'écran de rédaction.
export { accKey }

/** Version d'essai Instagram en plus de la principale : vidéo (vide = celle de l'étape 1), couverture, légende. */
export interface TrialVersion { video: { uri: string; name: string; size: number } | null; cover: { uri: string; mime: string } | null; text: string }
/** Réglages d'un compte, toutes plateformes (versions d'essai Instagram : fichiers du téléphone). */
export type Opts = CoreOpts<TrialVersion>
/** Réglages d'un compte Instagram (versions d'essai : fichiers du téléphone). */
export type InstaOpts = CoreInstaOpts<TrialVersion>

/** Nom de fichier : celui de la galerie, sinon tiré de l'adresse (avec une extension vidéo). */
export function fileNameOf(uri: string, fileName?: string | null, mime?: string | null): string {
  const raw = fileName || decodeURIComponent(uri.split('/').pop() || '') || 'video'
  if (/\.(mp4|mov|webm|m4v)$/i.test(raw)) return raw
  return `${raw.replace(/\.[^.]+$/, '')}.${mime === 'video/quicktime' ? 'mov' : mime === 'video/webm' ? 'webm' : 'mp4'}`
}

/** Nom d'une image : celui de la galerie, sinon tiré de l'adresse (extension .jpg ou .png). */
export function imageNameOf(uri: string, fileName?: string | null, mime?: string | null): string {
  const raw = fileName || decodeURIComponent(uri.split('/').pop() || '') || 'image'
  if (/\.(jpe?g|png)$/i.test(raw)) return raw
  return `${raw.replace(/\.[^.]+$/, '')}.${mime === 'image/png' ? 'png' : 'jpg'}`
}
