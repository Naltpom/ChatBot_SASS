// FICHIER COPIÉ depuis shared/cm-core/base64url.ts : ne le modifiez pas ici (node shared/sync.mjs).
// base64url (RFC 4648 §5, sans « = ») commun au site (cm/) et à l'app (mobile/). Module minuscule à part : le site
// l'importe dans son chunk principal (cm/src/webpush.ts) sans y faire entrer les règles de sécurité (security.ts,
// qui le réexporte). Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
// Écrit à la main, sans btoa ni atob : ils manquent sous Hermes (moteur de l'app). Le site s'en sert pour WebAuthn
// (ArrayBuffer converti en Uint8Array par cm/src/webauthn.ts), l'app pour PKCE et la lecture d'un jeton.

const B64URL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

/** Octets → base64url sans « = ». */
export function bytesToB64url(bytes: Uint8Array): string {
  let out = ''
  let i = 0
  for (; i + 2 < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2]
    out += B64URL[(n >> 18) & 63] + B64URL[(n >> 12) & 63] + B64URL[(n >> 6) & 63] + B64URL[n & 63]
  }
  const rest = bytes.length - i
  if (rest === 1) {
    const n = bytes[i] << 16
    out += B64URL[(n >> 18) & 63] + B64URL[(n >> 12) & 63]
  } else if (rest === 2) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8)
    out += B64URL[(n >> 18) & 63] + B64URL[(n >> 12) & 63] + B64URL[(n >> 6) & 63]
  }
  return out
}

/** base64url (ou base64 classique, « = » final permis) → octets. Les caractères hors alphabet sont ignorés, comme
 *  le faisait le décodage de l'app : un jeton abîmé donne des octets faux, pas une exception. */
export function b64urlToBytes(s: string): Uint8Array {
  const out: number[] = []
  let bits = 0, n = 0
  for (const ch of s) {
    const v = ch === '+' ? 62 : ch === '/' ? 63 : B64URL.indexOf(ch)
    if (v < 0) continue
    bits = ((bits << 6) | v) & 0xffffff; n += 6
    if (n >= 8) { n -= 8; out.push((bits >> n) & 0xff) }
  }
  return new Uint8Array(out)
}

/** Décodage strict, pour le site : base64url ou base64 (« = » final permis), sinon une exception, comme le faisait
 *  atob avant la mise en commun. Les options WebAuthn et la clé Web Push viennent de l'API : une valeur abîmée doit
 *  échouer tout de suite, pas plus tard dans navigator.credentials ou pushManager avec des octets faux. L'app garde
 *  le décodage tolérant (b64urlToBytes) pour la lecture d'un jeton. */
export function b64urlToBytesStrict(s: string): Uint8Array {
  const body = s.replace(/=+$/, '')
  if (!/^[A-Za-z0-9+/_-]*={0,2}$/.test(s) || body.length % 4 === 1) throw new Error('base64url invalide')
  return b64urlToBytes(body)
}
