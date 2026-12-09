// FICHIER COPIÉ depuis shared/cm-core/types.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Types communs au site (cm/) et à l'app (mobile/). Source unique : shared/cm-core/ (voir accounts.ts).
// Plateforme : dérivée du registre (platforms.ts), ré-exportée ici pour les imports existants.
export type { Platform } from './platforms'
export type GroupColor = 'blue' | 'orange' | 'green' | 'purple' | 'pink' | 'teal' | 'amber' | 'slate'
  | 'red' | 'indigo' | 'cyan' | 'lime' | 'rose' | 'sky' | 'emerald' | 'brown'
/** État d'un compte (GET /api/cm/accounts → status) : connecté, droits à mettre à jour, expiré, déconnecté (gardé). */
export type AccountStatus = 'connected' | 'update_permissions' | 'expired' | 'disconnected'
/** État du stockage d'un tiroir (GET /api/cm/spaces → storage.state, GET /api/cm/drive/storage → state) : celui du
 *  stockage Chapote quand `provider` vaut 'chapote' (jamais 'missing'). 'missing' : serveur qui exige un Drive. */
export type StorageState = 'ok' | 'almost_full' | 'full' | 'missing'
/** Où vont les fichiers des publications du tiroir. */
export type StorageProvider = 'chapote' | 'drive'
/** Média qui partirait en premier si la place manque (publié depuis plus de 72 h, plus ancien d'abord). `at` : date
 *  ISO de sa dernière publication. */
export interface RotationCandidate { post_id: number; title: string | null; at: string; bytes: number }
/** Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage et /drive/storages), en octets.
 *  `quota_bytes` null et `unlimited` vrai : aucun quota pour ce tiroir. `drive_available` : le tiroir a déjà relié
 *  un Google Drive ; sinon aucune option Drive n'est montrée. `rotation_next` : médias qui partiraient en premier,
 *  dans l'ordre (absent : non fourni par le serveur). */
export interface StorageInfo {
  provider: StorageProvider
  state: StorageState
  used_bytes: number
  quota_bytes: number | null
  unlimited: boolean
  drive_available: boolean
  rotation_next?: readonly RotationCandidate[] | null
}
/** Fichier d'une publication retiré du stockage (GET /api/cm/posts/{id} → media_removed) ; `reason` : 'rotation'
 *  (place libérée pour un nouveau dépôt), d'autres valeurs peuvent venir du serveur. */
export interface MediaRemoved { at: string; reason: string }
