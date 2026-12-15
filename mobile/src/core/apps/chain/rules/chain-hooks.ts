// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain-hooks.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Chain Maker, webhooks : types de l'API des webhooks entrants et des secrets du tiroir, chemins, adresses à coller dans
// une autre application et contrôle du nom d'un secret, communs au site (cm/) et à l'app (mobile/). Contrat :
// docs/CM_CHAIN_HOOKS.md. Les textes rendus sont des clés françaises passées au `t` du projet ; CHAIN_HOOK_TEXTS les liste.
import { chainRulePath } from './chain.ts'

/** `token` : jeton en `Authorization: Bearer` ou `?token=` ; `signed` : signature HMAC horodatée. */
export type HookMode = 'token' | 'signed'
/** Déclencheur des automatisations qui ont un webhook ; ses listes `text_vars`, `number_vars`, `url_vars` déclarent les
 *  variables `hook.<nom>`. */
export const HOOK_TRIGGER = 'chain.hook.received'
/** Action « appeler une URL » : POST JSON signé vers une autre application. */
export const URL_CALL = 'webhook.url.call'

export interface Hook {
  public_id: string
  url: string
  mode: HookMode
  enabled: boolean
  rotated_at: string | null
  last_called_at: string | null
}

/** Rendus seulement par la création et la régénération : l'API ne les redonne jamais. */
export interface HookSecrets {
  token: string
  secret: string
}

/** Appel reçu ; ni jeton, ni secret, ni signature, ni corps. `bytes` : taille du corps reçu. */
export interface HookCall {
  id: number
  at: string
  status: number
  bytes: number
  run_id: number | null
}

/** Secret du tiroir : son nom seulement, la valeur n'est jamais rendue. */
export interface ChainSecret {
  name: string
  updated_at: string
}

export const chainRuleHookPath = (id: number) => `${chainRulePath(id)}/hook`
export const chainRuleHookRotatePath = (id: number) => `${chainRuleHookPath(id)}/rotate`
/** Appels reçus, des plus récents aux plus anciens ; `before` : id du dernier reçu. */
export const chainRuleHookCallsPath = (id: number, before?: number) =>
  `${chainRuleHookPath(id)}/calls${before === undefined ? '' : `?before=${before}`}`
/** Appels par page de l'API : une page moins pleine est la dernière. */
export const HOOK_CALLS_PAGE = 50

export const chainSecretsPath = () => '/api/cm/chain/secrets'
export const chainSecretPath = (name: string) => `${chainSecretsPath()}/${encodeURIComponent(name)}`

/** Adresse de réception, appelée en POST seulement. */
export const hookPublicPath = (publicId: string) => `/api/cm/hooks/${encodeURIComponent(publicId)}`
export const hookUrl = (origin: string, publicId: string) => `${origin.replace(/\/+$/, '')}${hookPublicPath(publicId)}`
/** Adresse avec le jeton, pour un outil qui ne sait pas ajouter d'en-tête (bouton de Stream Deck), toujours en POST. */
export const tokenUrl = (origin: string, publicId: string, token: string) =>
  `${hookUrl(origin, publicId)}?token=${encodeURIComponent(token)}`

/** Taille maximale du corps reçu, en octets. */
export const HOOK_BODY_MAX = 64 * 1024
/** Écart accepté entre `X-Chapote-Timestamp` et l'heure du serveur, en secondes. */
export const HOOK_TOLERANCE_S = 300

/** Longueurs acceptées par l'API pour la valeur d'un secret. */
export const SECRET_VALUE_MIN = 8
export const SECRET_VALUE_MAX = 4096

const SECRET_NAME = /^[a-z][a-z0-9_]{0,39}$/
const TEXT = {
  required: 'Champ obligatoire.',
  secretName: 'Une lettre minuscule d’abord, puis lettres minuscules, chiffres ou _, 40 caractères au plus.',
  secretValue: 'Entre {min} et {max} caractères.',
  secretAscii: 'Caractères ASCII imprimables seulement : ni accent, ni emoji, ni tabulation.',
}
/** Texte de l'erreur du nom d'un secret, null s'il est valide. */
export function secretNameError(name: string): string | null {
  if (!name) return TEXT.required
  return SECRET_NAME.test(name) ? null : TEXT.secretName
}

// Blancs que retire `str.strip()` de Python : l'API garde la valeur sans eux.
const BLANK = '[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]'
const EDGE_BLANKS = new RegExp(`^${BLANK}+|${BLANK}+$`, 'g')
const PRINTABLE_ASCII = /^[\x20-\x7e]+$/

/** Erreur de la valeur d'un secret, jugée comme l'API sur la valeur sans les blancs des bords, à passer au `t` du projet
 *  avec ses paramètres ; null si elle est valide. */
export function secretValueError(value: string): { text: string; params?: Record<string, number> } | null {
  const clean = value.replaceAll(EDGE_BLANKS, '')
  if (!clean) return { text: TEXT.required }
  if (clean.length < SECRET_VALUE_MIN || clean.length > SECRET_VALUE_MAX) {
    return { text: TEXT.secretValue, params: { min: SECRET_VALUE_MIN, max: SECRET_VALUE_MAX } }
  }
  return PRINTABLE_ASCII.test(clean) ? null : { text: TEXT.secretAscii }
}

export const CHAIN_HOOK_TEXTS: readonly string[] = Object.values(TEXT)
