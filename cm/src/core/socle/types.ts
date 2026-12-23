// FICHIER COPIÉ depuis shared/cm-core/socle/types.ts : ne le modifiez pas ici (node shared/sync.mjs).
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
 *  dans l'ordre (absent : non fourni par le serveur). `rotation_after` : date ISO à partir de laquelle la rotation
 *  passive peut retirer des médias d'un tiroir plein au-delà de son quota (null ou absent : aucune). */
export interface StorageInfo {
  provider: StorageProvider
  state: StorageState
  used_bytes: number
  quota_bytes: number | null
  unlimited: boolean
  drive_available: boolean
  rotation_next?: readonly RotationCandidate[] | null
  rotation_after?: string | null
  /** Médias publiés retirés au bout de ce nombre de jours (PUT /api/cm/storage/retention) ; 0 : une heure après la
   *  publication ; null : jamais ; absent : serveur sans ce réglage. */
  retention_days?: RetentionDays | null
  /** Ce que la conservation choisie retirerait tout de suite (POST /api/cm/storage/retention/purge) ; null : aucune
   *  conservation choisie, ou tiroir d'une autre personne ; absent : serveur sans « Vider maintenant ». */
  retention_due?: RetentionDue | null
}
/** Durées de conservation des médias publiés proposées par l'API, en jours ; 0 : juste après publication (1 h). */
export type RetentionDays = 0 | 1 | 7 | 30 | 90
/** Médias que la conservation choisie peut retirer maintenant : publications, fichiers (hors couvertures), octets. */
export interface RetentionDue { posts: number; files: number; bytes: number }
/** Réponse de POST /api/cm/storage/retention/purge : le stockage à jour et ce qui a été retiré ; `remaining` : la
 *  suite part au passage horaire suivant. */
export interface RetentionPurged extends StorageInfo { freed: { posts: number; bytes: number; remaining: boolean } }
/** Publication déjà publiée dont le média partirait pour faire de la place à un dépôt (409 rotation_required →
 *  candidates). */
export interface RotationRequiredCandidate { post_id: number; title: string | null; kind: string; size_bytes: number; published_at: string | null }
/** Dépôt refusé tant que la personne n'accepte pas de retirer ces médias (409 rotation_required, rien n'est supprimé
 *  avant la confirmation). `candidates` : les premières publications du plan, à montrer ; `candidates_count` : leur
 *  nombre total ; `candidate_ids` : tous les identifiants du plan, à renvoyer en `confirm_rotation`. */
export interface RotationRequired {
  code: 'rotation_required'
  needed_bytes: number
  free_bytes: number
  freed_bytes: number
  candidates: RotationRequiredCandidate[]
  candidates_count: number
  candidate_ids: number[]
}
/** Fichier d'une publication retiré du stockage (GET /api/cm/posts/{id} → media_removed) ; `reason` : 'rotation'
 *  (place libérée pour un nouveau dépôt), 'retention' (durée de conservation choisie atteinte), d'autres valeurs
 *  peuvent venir du serveur. */
export interface MediaRemoved { at: string; reason: string }
/** Personne qui a fait un réglage d'administration. */
export interface AdminActor { id: number; email: string; name: string | null }
/** Stockage des médias, état global (GET /api/cm/admin/storage), en octets. `default_quota_bytes` null : sans limite ;
 *  `ceiling_bytes` null : sans plafond global (CM_MEDIA_GLOBAL_MAX_GB). */
export interface AdminStorageOverview {
  store: 'local' | 's3'
  default_quota_bytes: number | null
  default_updated_at: string | null
  default_updated_by: AdminActor | null
  used_bytes: number
  objects: number
  ceiling_bytes: number | null
  percent: number | null
  drawers_almost_full: number
  drawers_full: number
  exceptions: number
}
/** Exception d'une personne au quota par défaut (GET /api/cm/admin/storage/quotas → items) ; `quota_bytes` 0 et
 *  `unlimited` vrai : sans limite. `used_bytes` : son propre tiroir. */
export interface AdminStorageQuota {
  user_id: number
  email: string
  name: string | null
  quota_bytes: number
  unlimited: boolean
  note: string | null
  used_bytes: number
  set_by: AdminActor | null
  updated_at: string | null
}
/** GET /api/cm/admin/storage/quota-impact : effet d'un quota avant de le poser, sur les tiroirs qui suivent le quota
 *  par défaut ou sur ceux de `user_id`. `drawers_over` : tiroirs au-delà ; `bytes_over` : octets en trop, en tout ;
 *  `notice_days` : préavis avant la rotation passive. */
export interface AdminStorageQuotaImpact {
  quota_bytes: number | null
  user_id: number | null
  drawers: number
  drawers_over: number
  bytes_over: number
  notice_days: number
}
export interface AdminStorageQuotaPage { items: AdminStorageQuota[]; total: number; offset: number; limit: number }
/** Un jour de Paris du journal des médias ; `total_bytes` : espace occupé en fin de jour. */
export interface AdminStorageDay {
  day: string
  added_bytes: number
  removed_bytes: number
  net_bytes: number
  total_bytes: number
}
/** GET /api/cm/admin/storage/series : jours de `start` à `end` (AAAA-MM-JJ), tous les tiroirs ou ceux de `user_id`. */
export interface AdminStorageSeries {
  start: string
  end: string
  user_id: number | null
  start_total_bytes: number
  days: AdminStorageDay[]
}
export type MediaType = 'video' | 'image' | 'audio' | 'other'
/** Octets déposés un mois (AAAA-MM) pour un type de média ; `average_bytes` : par personne qui a déposé. */
export interface AdminStorageMonth {
  month: string
  media_type: MediaType
  bytes: number
  persons: number
  average_bytes: number
}
/** GET /api/cm/admin/storage/monthly : mois de `start` à `end` (AAAA-MM). */
export interface AdminStorageMonthly { start: string; end: string; user_id: number | null; items: AdminStorageMonth[] }
