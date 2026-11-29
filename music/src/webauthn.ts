// Clé d'accès (WebAuthn) pour la re-vérification d'un administrateur. L'API envoie les options en JSON
// (py_webauthn `options_to_json` : identifiants binaires en base64url) ; on les convertit pour
// navigator.credentials.get, puis la réponse repart en JSON (format attendu par l'API). Sans dépendance.
// Les clés de chapote.fr valent ici (même RP ID, music.chapote.fr est dans les origines acceptées par l'API).

export function b64urlToBytes(s: string): Uint8Array {
  const b64 = s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)
  const bin = atob(b64)
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

export function bytesToB64url(buf: ArrayBuffer | ArrayBufferView): string {
  const bytes = buf instanceof ArrayBuffer ? new Uint8Array(buf) : new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength)
  let bin = ''
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/** Options de `/2fa/login/webauthn/begin` -> navigator.credentials.get({ publicKey }). */
export function requestOptions(json: string): PublicKeyCredentialRequestOptions {
  const o = JSON.parse(json)
  const allow = (o.allowCredentials || []) as { id: string; transports?: string[] }[]
  return { ...o, challenge: b64urlToBytes(o.challenge),
    allowCredentials: allow.map(d => ({ ...d, type: 'public-key' as const, id: b64urlToBytes(d.id),
      transports: d.transports as AuthenticatorTransport[] | undefined })) }
}

/** Réponse du navigateur en JSON pour l'API. */
export function credentialJSON(cred: PublicKeyCredential): Record<string, unknown> {
  const r = cred.response as AuthenticatorAssertionResponse
  return {
    id: cred.id, rawId: bytesToB64url(cred.rawId), type: cred.type,
    response: {
      clientDataJSON: bytesToB64url(r.clientDataJSON),
      authenticatorData: bytesToB64url(r.authenticatorData),
      signature: bytesToB64url(r.signature),
      userHandle: r.userHandle ? bytesToB64url(r.userHandle) : null,
    },
    authenticatorAttachment: cred.authenticatorAttachment ?? undefined,
    clientExtensionResults: typeof cred.getClientExtensionResults === 'function' ? cred.getClientExtensionResults() : {},
  }
}

export const passkeysSupported = () => typeof window !== 'undefined' && typeof window.PublicKeyCredential === 'function'
  && !!navigator.credentials?.get

/** Utilise une clé d'accès ; null si la personne a fermé la fenêtre de la clé (ou le délai est passé). */
export async function signWithPasskey(optionsJson: string): Promise<Record<string, unknown> | null> {
  try {
    const cred = await navigator.credentials.get({ publicKey: requestOptions(optionsJson) }) as PublicKeyCredential | null
    return cred ? credentialJSON(cred) : null
  } catch (e) {
    const name = (e as DOMException)?.name
    if (name === 'NotAllowedError' || name === 'AbortError') return null
    throw e
  }
}
