// FICHIER COPIÉ depuis shared/cm-core/types.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Types communs au site (cm/) et à l'app (mobile/). Source unique : shared/cm-core/ (voir accounts.ts).
// Plateforme : dérivée du registre (platforms.ts), ré-exportée ici pour les imports existants.
export type { Platform } from './platforms'
export type GroupColor = 'blue' | 'orange' | 'green' | 'purple' | 'pink' | 'teal' | 'amber' | 'slate'
  | 'red' | 'indigo' | 'cyan' | 'lime' | 'rose' | 'sky' | 'emerald' | 'brown'
/** État d'un compte (GET /api/cm/accounts → status) : connecté, droits à mettre à jour, expiré, déconnecté (gardé). */
export type AccountStatus = 'connected' | 'update_permissions' | 'expired' | 'disconnected'
/** État du stockage Drive d'un espace (GET /api/cm/spaces → storage.state). */
export type StorageState = 'ok' | 'almost_full' | 'full' | 'missing'
/** Publication d'une source hors réseaux (GET /api/cm/calendar → extras, api/src/services/cm_sources.py, ex. épisode de
 *  podcast) : carte générique du planning, sans logique propre à la source (titre, heure, état, page qui l'ouvre). */
export interface CalendarExtra {
  source: string; id: number; at: string | null; title: string; subtitle: string | null
  state: 'planned' | 'done' | 'failed'; kind_label: string; icon: string; href: string; detail: string | null; group: string
}
