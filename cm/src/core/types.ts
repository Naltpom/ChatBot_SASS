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
/** État d'une publication sur une plateforme (une « cible » d'un post : GET /api/cm/posts → targets[].status). */
export type TargetStatus = 'DRAFT' | 'SCHEDULED' | 'DISPATCHING' | 'PUBLISHING' | 'AWAITING_ROUTINE' | 'ROUTINE_CLAIMED'
  | 'PUBLISHED' | 'INBOX' | 'FAILED' | 'CANCELLED' | 'MANUAL'
/** Rôle sur un compte ou un groupe partagé (GET /api/cm/me/capabilities, partages, invitations). */
export type CmRole = 'admin' | 'editor' | 'viewer'
/** État d'un commentaire (« Traité interface ») : nouveau, répondu, masqué, ignoré, contacté (message privé). */
export type CommentStatus = 'new' | 'replied' | 'hidden' | 'ignored' | 'contacted'
/** Durée de garde des vidéos dans le Drive de l'espace (GET/PUT /api/cm/drive/storage → retention). */
export type Retention = 'keep' | 'delete_after_publish' | 'delete_after_days'
/** Droits d'auteur de l'œuvre jouée (Post.rights ; absent = non précisés). Libellés et risque : rights.ts. */
export type Rights = 'public_domain' | 'protected' | 'unknown'
