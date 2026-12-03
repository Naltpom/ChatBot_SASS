// Logique pure (testée sans téléphone) : fraîcheur de la session, lien de retour, sélection. Message d'erreur de
// l'API : apiErrorOf (core/api-base.ts) ; défi de double authentification : isChallenge (core/api-auth.ts) ;
// base64url du PKCE : bytesToB64url (core/security.ts), communs avec le site.

/** La session reste utilisable jusqu'à 60 s avant son expiration. */
export const sessionIsFresh = (until: number, now: number) => until - now > 60_000

/** Lit `code` et `state` d'un lien de retour (chapotecm://auth?code=…&state=…). */
export function parseReturn(url: string): { code: string | null; state: string | null } {
  const q = url.includes('?') ? url.slice(url.indexOf('?') + 1).split('#')[0] : ''
  const params: Record<string, string> = {}
  for (const part of q.split('&')) {
    if (!part) continue
    const [k, v = ''] = part.split('=')
    try { params[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, ' ')) } catch { /* lien abîmé */ }
  }
  return { code: params.code ?? null, state: params.state ?? null }
}

/** Sélection gardée avant la fusion du 01/12/2026 : `org:N/group:G` devient `group:G` (le groupe choisi reste),
 *  `perso` et `org:N` deviennent « Tous ». */
export function normalizeSel(v: unknown[]): string[] {
  const out: string[] = []
  for (const x of v) {
    if (typeof x !== 'string') continue
    const g = /(?:^|\/)group:(\d{1,10})$/.exec(x)
    const tok = g ? `group:${g[1]}` : x === 'perso' || x.startsWith('org:') ? 'all' : x
    if (!out.includes(tok)) out.push(tok)
  }
  const kept = out.length > 1 ? out.filter(x => x !== 'all') : out
  return kept.length ? kept : ['all']
}

/** Tiroir des écritures (bibliothèque, mots-clés, Drive…) pour la sélection affichée : celui du compte ou des groupes
 *  choisis s'ils sont tous dans un même tiroir, sinon le mien (null). Un compte ou un groupe inconnu compte pour le mien. */
export function selectionDrawer(sel: string[], accounts: { platform: string; id: number; org_id?: number | null }[],
  groups: { id: number; org_id?: number | null }[]): number | null {
  const orgs = new Set<number | null>()
  for (const tok of sel) {
    if (tok.startsWith('acc:')) {
      const a = accounts.find(x => `acc:${x.platform}:${x.id}` === tok)
      orgs.add(a ? a.org_id ?? null : null)
    } else if (tok.startsWith('group:')) {
      const g = groups.find(x => `group:${x.id}` === tok)
      orgs.add(g ? g.org_id ?? null : null)
    } else orgs.add(null)
  }
  return orgs.size === 1 ? [...orgs][0] : null
}
