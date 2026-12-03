// FICHIER COPIÉ depuis shared/cm-core/api-base.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Socle des appels à l'API cm, commun au site (cm/) et à l'app (mobile/) : erreur de l'API et lecture de son corps,
// pages de résultats, forme d'un appel (Transport), corps JSON, requête du périmètre, en-têtes. Chaque projet garde
// son transport (fetch, cookie same-origin sur le site ; jeton d'appareil, renouvellement après 401 et choix de
// l'hôte dans l'app), mais tous deux lisent les erreurs et construisent les adresses de la même façon.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM (RequestInit, Response…) ni React ici.
import type { Translate } from './i18n.ts'

/** Refus de l'API (ou réseau injoignable : `status` 0). Une seule classe par projet (cm/src/api.ts et
 *  mobile/src/lib/http.ts la réexportent) : les écrans font des `instanceof ApiError`.
 *  `data` : détail structuré renvoyé par l'API (ex. { code: 'account_taken', claim_token }). */
export class ApiError extends Error {
  // Champs écrits à la main (pas de « public status » dans le constructeur) : node --experimental-strip-types,
  // qui lance les tests des deux projets, refuse les propriétés de paramètre.
  status: number
  data?: Record<string, any>
  constructor(status: number, message: string, data?: Record<string, any>) {
    super(message)
    this.status = status
    this.data = data
  }
}

/** Message lisible d'un refus de l'API, dans cet ordre :
 *  1. `detail` chaîne : le message du serveur, déjà dans la langue demandée (en-tête X-Chapote-Lang) ;
 *  2. `detail` objet avec `message` : ce message, et l'objet entier en `data` (code, jeton de reprise…) ;
 *  3. liste de pydantic (champ refusé) : « Champ invalide : … » ;
 *  4. `message` chaîne à la racine du corps ;
 *  5. sinon un repli selon le statut : réseau (0), trop de tentatives (429), serveur en panne (5xx), « Erreur N ».
 *  Les replis passent par `t` avec leurs {valeurs} : la clé anglaise est ainsi trouvée (l'app construisait
 *  « Erreur 502 » avant de traduire, la clé n'existait donc jamais). */
export function apiErrorOf(status: number, body: unknown, t: Translate): { message: string; data?: Record<string, any> } {
  const b = (body && typeof body === 'object' ? body : null) as { detail?: unknown; message?: unknown } | null
  const d = b?.detail
  if (typeof d === 'string') return { message: d }
  if (d && typeof d === 'object' && !Array.isArray(d) && (d as { message?: unknown }).message) {
    return { message: String((d as { message: unknown }).message), data: d as Record<string, any> }
  }
  if (Array.isArray(d) && d[0]?.msg) return { message: t('Champ invalide : {detail}', { detail: String(d[0].msg) }) }
  if (typeof b?.message === 'string' && b.message) return { message: b.message }
  if (status === 0) return { message: t('Connexion impossible : vérifiez votre réseau.') }
  if (status === 429) return { message: t('Trop de tentatives : réessayez dans un moment.') }
  if (status >= 500) return { message: t('Le serveur ne répond pas : réessayez dans un moment.') }
  return { message: t('Erreur {status}', { status }) }
}

/** Une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export interface Page<T> { items: T[]; next: string | null }

/** Ce qu'un appel transmet : méthode, corps déjà sérialisé, en-têtes en plus. Le RequestInit de chaque projet
 *  l'accepte (le type du DOM reste hors du module commun). */
export type CallInit = { method?: string; body?: string; headers?: Record<string, string> }

/** Forme du client de chaque projet : les `call` et `callPage` du site (cm/src/api.ts) et de l'app
 *  (mobile/src/lib/http.ts) y sont assignables, ce que chaque projet vérifie à la compilation. */
export interface Transport {
  call<T>(path: string, init?: CallInit): Promise<T>
  callPage<T>(path: string): Promise<Page<T>>
}

/** Corps JSON d'un appel (`send` des deux projets) ; sans corps, rien n'est envoyé. */
export const jsonInit = (method: string, body?: unknown): CallInit =>
  ({ method, body: body === undefined ? undefined : JSON.stringify(body) })

/** Périmètre affiché : un tiroir (`org`) et, éventuellement, un groupe de comptes OU un seul compte (« tiktok:12 »).
 *  Vue combinée de plusieurs groupes ou comptes, en lecture seule, qui prime sur le reste : `scope` sur le site
 *  (« all », « group:3,group:5 »), `sel` dans l'app (la même liste en tableau). */
export type Scope = {
  org: number | null; group: number | null; account?: string | null; scope?: string | null; sel?: readonly string[] | null
}
/** Périmètre, ou seulement un tiroir (nombre, null = le mien). */
export type ScopeArg = Scope | number | null
/** Tous les comptes que je vois (vue combinée). */
export const ALL: Scope = { org: null, group: null, scope: 'all' }

/** Requête du périmètre puis des autres paramètres (« ?org_id=-3&group_id=5&days=30 », ou rien). Vue combinée :
 *  seulement scope= ; sinon org_id, puis le compte, à défaut le groupe. Les paramètres vides ou absents ne partent
 *  pas. URLSearchParams, comme avant la mise en commun (une espace devient « + »). */
export function scopeQuery(scope: ScopeArg, extra: Record<string, string | number | undefined> = {}): string {
  const p = new URLSearchParams()
  const s = typeof scope === 'object' && scope !== null ? scope : null
  const org = s ? s.org : (scope as number | null)
  const multi = s?.scope || (s?.sel && s.sel.length ? s.sel.join(',') : null)
  if (multi) p.set('scope', multi)
  else {
    if (org != null) p.set('org_id', String(org))
    if (s?.account) p.set('account', s.account)
    else if (s && s.group != null) p.set('group_id', String(s.group))
  }
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== '') p.set(k, String(v))
  const q = p.toString()
  return q ? `?${q}` : ''
}

export type Order = 'asc' | 'desc'
/** Recherche et tri faits par l'API (jamais en mémoire côté navigateur ou téléphone). */
export interface ListOpts { q?: string; sort?: string; order?: Order }

/** Langue affichée (« fr », « en ») : messages d'erreur, notifications et e-mails du serveur la reprennent. */
export const LANG_HEADER = 'X-Chapote-Lang'
/** Client qui appelle (« cm » : le site, « cm-mobile » : l'app). */
export const APP_HEADER = 'X-Chapote-App'
export const APP_ID = { web: 'cm', mobile: 'cm-mobile' } as const
/** En-têtes de langue et, si `app` est donné, du client. Sans `app` : appels qui n'envoient pas X-Chapote-App
 *  aujourd'hui (renouvellement de session et notifications de l'app), on n'y change rien. */
export const apiHeaders = (lang: string, app?: string): Record<string, string> =>
  (app ? { [APP_HEADER]: app, [LANG_HEADER]: lang } : { [LANG_HEADER]: lang })
