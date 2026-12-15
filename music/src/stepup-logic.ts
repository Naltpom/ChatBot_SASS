// Re-vérification d'un administrateur (sans React, testé dans stepup-logic.test.ts).
//
// Une session ouverte par un appareil de confiance (« C'est mon appareil » sur cm.chapote.fr, cookie commun à
// .chapote.fr) n'a pas franchi le second facteur : l'API ne la traite pas en administrateur ici
// (routers/music._admin_ok, même règle que l'administration). Une fiche entièrement privée répond alors 403
// `twofa_session_required` (ou `twofa_setup_required` : compte sans second facteur) ; une fiche dont une partie
// est privée arrive avec `admin_verify`. La fenêtre (apps/espace/settings/StepUp.tsx) valide la session courante
// (POST /api/auth/2fa/step-up puis /2fa/login/*) et la fiche est rechargée.

export type AdminBlock = 'twofa_session_required' | 'twofa_setup_required'

const BLOCKS: readonly string[] = ['twofa_session_required', 'twofa_setup_required']

/** Refus de la fiche dû à la re-vérification (sinon null). */
export function adminBlock(e: unknown): AdminBlock | null {
  const x = e as { status?: number; code?: string } | null
  return !!x && x.status === 403 && BLOCKS.includes(x.code || '') ? x.code as AdminBlock : null
}

/** Valeur `admin_verify` d'une fiche reçue (bandeau « partitions privées cachées »). */
export const pieceAdminBlock = (p: { admin_verify?: string | null } | null | undefined): AdminBlock | null =>
  p && BLOCKS.includes(p.admin_verify || '') ? p.admin_verify as AdminBlock : null

/** Code saisi, nettoyé : 6 chiffres de l'application (espaces retirés), ou code de secours tel quel. */
export function cleanCode(raw: string, recovery: boolean): string {
  const v = raw.trim()
  return recovery ? v : v.replace(/\s+/g, '')
}

/** Le bouton « Confirmer » est actif : 6 chiffres, ou un code de secours non vide. */
export function codeReady(raw: string, recovery: boolean): boolean {
  const v = cleanCode(raw, recovery)
  return recovery ? v.length >= 6 : /^\d{6}$/.test(v)
}

/** Lien vers la page où activer la vérification en deux étapes (donné par l'API ; repli : chapote.fr). */
export function securityUrl(detail: { security_url?: unknown } | null | undefined): string {
  const u = detail?.security_url
  return typeof u === 'string' && /^https?:\/\//.test(u) ? u : 'https://chapote.fr/app/profile'
}
