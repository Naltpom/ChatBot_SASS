// FICHIER COPIÉ depuis shared/cm-core/api-drive.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Drive : stockage des vidéos d'un espace (un ou plusieurs Drive, quota, durée de garde) et Drive d'archivage des
// publications (connexion Google « drive.file »). Types et appels communs au site (cm/src/api.ts) et à l'app
// (mobile/src/lib/api.ts) : chaque projet passe son transport (`driveCalls({ call, callPage })`).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, scopeQuery as q, type Transport } from './api-base.ts'
import { storagePath } from './api-paths.ts'
import type { Platform } from './platforms.ts'
import type { Retention, StorageState } from './types.ts'

/** Stockage Drive d'un espace (obligatoire pour publier mes comptes, docs/CM_ROUTINES.md §9). Le serveur
 *  (api/src/services/cm_storage.py) donne toujours l'espace utilisé (0 sans Drive) et une durée de garde, nulle tant
 *  qu'aucun Drive n'est relié. */
export interface Storage {
  connected: boolean; email: string | null; folder_url?: string | null; quota_gb: number | null; used_bytes: number; drive_free_bytes: number | null
  retention: Retention | null; delete_after_days: number | null; state: StorageState; max_quota_gb?: number | null
  /** Pas de Drive à relier (aucun compte à moi) : lu comme « ok ». */
  not_needed?: boolean
}
/** Un des Drive de l'espace (plusieurs stockages par espace) : son nom (« Google Drive » par défaut), sa place dans
 *  l'ordre de remplissage, la place qui reste et les comptes ou groupes qui lui sont réservés. */
export interface StorageItem extends Storage {
  id: number; name: string; position: number; room_bytes: number | null; error: string | null
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null
}
export type Storages = Storage & { storages: StorageItem[] }
/** Drive d'archivage des publications de l'outil. */
export type DriveArchive = { oauth_enabled: boolean; connected: boolean; email: string | null; error: string | null; folder_url: string | null; folder_name: string }

/** Appels du Drive, sur le transport du projet. */
export function driveCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getDriveArchive: (org: number | null) => t.call<DriveArchive>(`/api/cm/drive/archive${q(org)}`),
    /** `name` : nom du nouveau stockage (ajout d'un Drive de plus). */
    startDriveOAuth: (org: number | null, name?: string) =>
      send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', { org_id: org, ...(name ? { name } : {}) }),
    exchangeDriveOAuth: (code: string, state: string) =>
      send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state }),
    disconnectDriveArchive: (org: number | null) => send<DriveArchive>('DELETE', `/api/cm/drive/archive${q(org)}`),
    getStorage: (org: number | null) => t.call<Storage>(`/api/cm/drive/storage${q(org)}`),
    putStorage: (org: number | null, body: { quota_gb: number | null; retention: Retention; delete_after_days?: number | null }) =>
      send<Storage>('PUT', `/api/cm/drive/storage${q(org)}`, body),
    // Même adresse que storagePath (api-paths.ts), écrite une seule fois.
    getStorages: (org: number | null) => t.call<Storages>(storagePath(org)),
    addStorage: (org: number | null, from_id: number, name: string) =>
      send<Storages>('POST', `/api/cm/drive/storages${q(org)}`, { from_id, name }),
    patchStorage: (org: number | null, id: number, body: Record<string, unknown>) =>
      send<Storages>('PATCH', `/api/cm/drive/storages/${id}${q(org)}`, body),
    removeStorage: (org: number | null, id: number) => send<Storages>('DELETE', `/api/cm/drive/storages/${id}${q(org)}`),
  }
}
