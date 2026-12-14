// FICHIER COPIÉ depuis shared/cm-core/socle/api-paths.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Adresses de l'API cm communes au site (cm/) et à l'app (mobile/) : chaque projet garde son propre client HTTP
// (cookies sur le site, jeton dans l'app), mais les routes et leurs paramètres sont écrits une seule fois ici.
// Source unique : shared/cm-core/ (voir accounts.ts).
import type { Platform } from './types'

type AccRef = { platform: Platform; id: number; org_id?: number | null }
const qs = (p: Record<string, string | number | null | undefined>) => {
  const s = Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
  return s ? `?${s}` : ''
}

/** Tous mes comptes et ceux partagés avec moi, déconnectés gardés compris (page Comptes, fiche compte). */
export const accountsAllPath = () => '/api/cm/accounts?scope=all&disconnected=1'
/** Même liste, plus mes chaînes Twitch (`platform: "twitch"`) : Mes réseaux. */
export const networksAllPath = () => `${accountsAllPath()}&twitch=1`
/** Espaces de la personne (avec leur Drive). */
export const spacesPath = () => '/api/cm/spaces'
/** Stockage Drive d'un espace (null = comptes perso). */
export const storagePath = (org: number | null) => `/api/cm/drive/storages${qs({ org_id: org })}`
/** « Supprimer les données » d'un compte déconnecté : aperçu (GET), suppression (POST), code par e-mail (`/code`). */
export const erasePath = (a: AccRef, tail: '' | '/code' = '', posts?: 'future' | 'all') =>
  `/api/cm/accounts/${a.platform}/${a.id}/erase${tail}${qs({ org_id: a.org_id ?? null, posts })}`
/** Préférences d'ouverture des apps (GET, PATCH partiel). */
export const profileAppsPath = () => '/api/cm/profile/apps'
/** Connexion Twitch de Clip Maker : départ (`start`) et échange du code (`exchange`), en POST. */
export const twitchOAuthPath = (step: 'start' | 'exchange') => `/api/cm/twitch/oauth/${step}`
/** Chaînes Twitch de la personne (GET) ; avec un id : déconnexion (DELETE). */
export const twitchAccountsPath = (id?: number) => `/api/cm/twitch/accounts${id === undefined ? '' : `/${id}`}`
/** Sous-titres YouTube d'une cible : ajout ou remplacement (PUT, `?language=&name=`, fichier .srt ou .vtt) ; avec une
 *  langue : retrait (DELETE). État des pistes : `options.youtube_upload.captions` de la cible. */
export const targetCaptionsPath = (id: number, language?: string) =>
  `/api/cm/targets/${id}/captions${language ? `/${encodeURIComponent(language)}` : ''}`
