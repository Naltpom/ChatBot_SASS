// Clés d'accès (WebAuthn) dans le navigateur : Windows Hello, Touch ID, l'empreinte ou le visage du téléphone,
// un gestionnaire de mots de passe. L'API envoie les options en JSON (py_webauthn `options_to_json` : les
// identifiants binaires en base64url) ; on les convertit pour navigator.credentials, puis la réponse du
// navigateur repart en JSON (même format que @simplewebauthn, celui qu'attend l'API). Sans dépendance.
// Fonctions de conversion pures : testées dans webauthn.test.ts.

export function b64urlToBytes(s: string): Uint8Array {
  const b64 = s.replaceAll('-', '+').replaceAll('_', '/') + '==='.slice((s.length + 3) % 4)
  const bin = atob(b64)
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

export function bytesToB64url(buf: ArrayBuffer | ArrayBufferView): string {
  const bytes = buf instanceof ArrayBuffer ? new Uint8Array(buf) : new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength)
  let bin = ''
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
  return btoa(bin).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}

type Desc = { id: string; type?: string; transports?: string[] }
const descriptors = (list: Desc[] | undefined) =>
  (list || []).map(d => ({ ...d, type: 'public-key' as const, id: b64urlToBytes(d.id), transports: d.transports as AuthenticatorTransport[] | undefined }))

/** Options de création (`/2fa/webauthn/register/begin`) → navigator.credentials.create({ publicKey }). */
export function creationOptions(json: string): PublicKeyCredentialCreationOptions {
  const o = JSON.parse(json)
  return { ...o, challenge: b64urlToBytes(o.challenge), user: { ...o.user, id: b64urlToBytes(o.user.id) },
    excludeCredentials: descriptors(o.excludeCredentials) }
}

/** Options de connexion (`/2fa/passkey/begin`, `/2fa/login/webauthn/begin`…) → navigator.credentials.get({ publicKey }). */
export function requestOptions(json: string): PublicKeyCredentialRequestOptions {
  const o = JSON.parse(json)
  return { ...o, challenge: b64urlToBytes(o.challenge), allowCredentials: descriptors(o.allowCredentials) }
}

/** Réponse du navigateur (création ou connexion) en JSON pour l'API. */
export function credentialJSON(cred: PublicKeyCredential): Record<string, unknown> {
  const r = cred.response as AuthenticatorResponse & Partial<AuthenticatorAttestationResponse & AuthenticatorAssertionResponse>
  const response: Record<string, unknown> = { clientDataJSON: bytesToB64url(r.clientDataJSON) }
  if (r.attestationObject) {
    response.attestationObject = bytesToB64url(r.attestationObject)
    const tr = typeof r.getTransports === 'function' ? r.getTransports() : undefined
    if (tr) response.transports = tr
  }
  if (r.authenticatorData) response.authenticatorData = bytesToB64url(r.authenticatorData)
  if (r.signature) response.signature = bytesToB64url(r.signature)
  if (r.userHandle !== undefined) response.userHandle = r.userHandle ? bytesToB64url(r.userHandle) : null
  return {
    id: cred.id, rawId: bytesToB64url(cred.rawId), type: cred.type, response,
    authenticatorAttachment: cred.authenticatorAttachment ?? undefined,
    clientExtensionResults: typeof cred.getClientExtensionResults === 'function' ? cred.getClientExtensionResults() : {},
  }
}

/** Le navigateur sait créer et utiliser des clés d'accès. */
export const passkeysSupported = () => typeof window !== 'undefined' && typeof window.PublicKeyCredential === 'function'
  && !!navigator.credentials?.create

/** La personne a fermé la fenêtre de la clé (ou le délai est passé) : pas une erreur à afficher. */
export const passkeyCancelled = (e: unknown) => (e as DOMException)?.name === 'NotAllowedError' || (e as DOMException)?.name === 'AbortError'

/** Crée une clé d'accès ; null si la personne a annulé. */
export async function createPasskey(optionsJson: string): Promise<Record<string, unknown> | null> {
  try {
    const cred = await navigator.credentials.create({ publicKey: creationOptions(optionsJson) }) as PublicKeyCredential | null
    return cred ? credentialJSON(cred) : null
  } catch (e) {
    if (passkeyCancelled(e)) return null
    throw e
  }
}

/** Utilise une clé d'accès ; null si la personne a annulé. */
export async function signWithPasskey(optionsJson: string): Promise<Record<string, unknown> | null> {
  try {
    const cred = await navigator.credentials.get({ publicKey: requestOptions(optionsJson) }) as PublicKeyCredential | null
    return cred ? credentialJSON(cred) : null
  } catch (e) {
    if (passkeyCancelled(e)) return null
    throw e
  }
}

/** Nom proposé pour une nouvelle clé : le système de l'appareil (« Windows », « iPhone »…). */
export function deviceName(ua: string): string {
  if (/iPhone/.test(ua)) return 'iPhone'
  if (/iPad/.test(ua)) return 'iPad'
  if (/Android/.test(ua)) return 'Android'
  if (/Windows/.test(ua)) return 'Windows'
  if (/Mac OS X|Macintosh/.test(ua)) return 'Mac'
  if (/CrOS/.test(ua)) return 'Chromebook'
  if (/Linux/.test(ua)) return 'Linux'
  return ''
}
