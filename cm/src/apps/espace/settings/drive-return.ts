// Retour après la connexion d'un Google Drive (sans React, testé : drive-return.test.ts) : on revient sur la page
// qui l'a lancée (Réglages → Stockage, Bibliothèque…), jamais vers une adresse extérieure ni vers /drive/*.
// Sans origine notée (parcours /bienvenue, qui reprend son étape depuis /bibliotheque) : la Bibliothèque.
import { safeNextPath } from '../../../lib/next-path.ts'

export const DRIVE_RETURN_KEY = 'cm.drive-return'
export const DRIVE_RETURN_DEFAULT = '/bibliotheque'

export function driveReturnTarget(raw: string | null | undefined): string {
  const v = (raw || '').trim()
  return v && safeNextPath(v) === v && !v.startsWith('/drive/') ? v : DRIVE_RETURN_DEFAULT
}

export function noteDriveReturn(path: string): void {
  try { sessionStorage.setItem(DRIVE_RETURN_KEY, path) } catch { /* stockage indisponible : retour par défaut */ }
}

export function takeDriveReturn(): string {
  let raw: string | null = null
  try { raw = sessionStorage.getItem(DRIVE_RETURN_KEY); sessionStorage.removeItem(DRIVE_RETURN_KEY) } catch { /* */ }
  return driveReturnTarget(raw)
}
