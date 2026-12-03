// FICHIER COPIÉ depuis shared/cm-core/rights.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Droits d'auteur de l'œuvre jouée dans une vidéo (Post.rights), communs au site (cm/) et à l'app (mobile/) :
// libellés, avertissement montré avant de publier, et ce qui compte comme risqué. Source unique : shared/cm-core/.
import type { Rights } from './types.ts'

/** Libellés (en français : chaque écran les passe à t). */
export const RIGHTS_LABEL: Record<Rights, string> = { public_domain: 'Domaine public', protected: 'Œuvre protégée', unknown: 'Droits inconnus' }
/** Avertissement avant de publier une œuvre à risque (passé à t par l'écran). */
export const RIGHTS_WARNING = '⚠️ Œuvre protégée : risque de réclamation de droits d’auteur (Content ID, son coupé, vidéo bloquée).'
/** Risque de réclamation : œuvre protégée, ou droits inconnus (on prévient aussi : rien ne dit qu'elle est libre).
 *  Droits non précisés (null, absent, choix vide d'un formulaire) : pas d'avertissement. */
export const isRisky = (r: Rights | '' | null | undefined): boolean => r === 'protected' || r === 'unknown'
