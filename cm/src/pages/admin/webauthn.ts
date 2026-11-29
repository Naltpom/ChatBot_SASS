// Clé d'accès (WebAuthn) pour la re-vérification de l'administration, sans bibliothèque : les options viennent de
// l'API en JSON (base64url, api/src/services/twofa_service.py) et la réponse y repart dans le même format.
const fromB64 = (s: string) => {
  const b = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4))
  return Uint8Array.from(b, c => c.charCodeAt(0)).buffer
}
const toB64 = (buf: ArrayBuffer | null) => buf == null ? null
  : btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

export const passkeySupported = () => typeof window !== 'undefined' && !!window.PublicKeyCredential && !!navigator.credentials

/** Demande la clé d'accès au navigateur et rend la réponse prête à envoyer à /2fa/login/webauthn/complete. */
export async function getAssertion(optionsJson: string): Promise<Record<string, unknown>> {
  const o = JSON.parse(optionsJson) as {
    challenge: string; timeout?: number; rpId?: string; userVerification?: UserVerificationRequirement
    allowCredentials?: { id: string; type: 'public-key'; transports?: AuthenticatorTransport[] }[]
  }
  const cred = await navigator.credentials.get({
    publicKey: {
      challenge: fromB64(o.challenge), timeout: o.timeout, rpId: o.rpId, userVerification: o.userVerification,
      allowCredentials: (o.allowCredentials || []).map(c => ({ ...c, id: fromB64(c.id) })),
    },
  }) as PublicKeyCredential | null
  if (!cred) throw new Error('cancelled')
  const r = cred.response as AuthenticatorAssertionResponse
  const attachment = (cred as PublicKeyCredential & { authenticatorAttachment?: string | null }).authenticatorAttachment
  return {
    id: cred.id, rawId: toB64(cred.rawId), type: cred.type, clientExtensionResults: cred.getClientExtensionResults(),
    ...(attachment ? { authenticatorAttachment: attachment } : {}),
    response: {
      clientDataJSON: toB64(r.clientDataJSON), authenticatorData: toB64(r.authenticatorData),
      signature: toB64(r.signature), userHandle: toB64(r.userHandle),
    },
  }
}
