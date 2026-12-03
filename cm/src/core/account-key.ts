// FICHIER COPIÉ depuis shared/cm-core/account-key.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clé d'un compte, « plateforme:id », et sa lecture : communes au site (cm/) et à l'app (mobile/). Module minuscule à
// part : le sélecteur de comptes du site (cm/src/components/AccountPicker.tsx, chargé sur toutes les pages) l'importe
// sans faire entrer accounts.ts (tri, sections, lots, groupes…) dans le chunk principal ; accounts.ts le réexporte.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import type { Platform } from './types'
import { ACCOUNT_KEY_RE } from './platforms.ts'

/** Clé d'un compte, « plateforme:id ». Plateforme typée `string` : la clé ne dépend que du texte, et les appelants
 *  qui n'ont qu'une chaîne (sélecteur de comptes du site, rédaction de l'app) prennent la même fonction. */
export const accountKey = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`

/** « tiktok:12 » → { platform, id } (null si l'adresse est mal formée). */
export function parseAccountKey(k: string | null | undefined): { platform: Platform; id: number } | null {
  const m = ACCOUNT_KEY_RE.exec(k || '')
  return m ? { platform: m[1] as Platform, id: Number(m[2]) } : null
}
