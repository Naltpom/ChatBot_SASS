// FICHIER COPIÉ depuis shared/cm-core/types.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Types communs au site (cm/) et à l'app (mobile/). Source unique : shared/cm-core/ (voir accounts.ts).
export type Platform = 'tiktok' | 'youtube' | 'instagram' | 'threads' | 'facebook'
export type GroupColor = 'blue' | 'orange' | 'green' | 'purple' | 'pink' | 'teal' | 'amber' | 'slate'
  | 'red' | 'indigo' | 'cyan' | 'lime' | 'rose' | 'sky' | 'emerald' | 'brown'
/** État d'un compte (GET /api/cm/accounts → status) : connecté, droits à mettre à jour, expiré, déconnecté (gardé). */
export type AccountStatus = 'connected' | 'update_permissions' | 'expired' | 'disconnected'
/** État du stockage Drive d'un espace (GET /api/cm/spaces → storage.state). */
export type StorageState = 'ok' | 'almost_full' | 'full' | 'missing'
