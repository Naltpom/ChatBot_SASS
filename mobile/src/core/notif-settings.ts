// FICHIER COPIÉ depuis shared/cm-core/notif-settings.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles des réglages des notifications (page Notifications du site, écran Notifications de l'app), sans interface :
// rubriques des types, résumé de l'exception d'un compte, filtres et sections de la liste des comptes, compte demandé
// par l'adresse (?compte= sur le site, ?account= dans l'app). Outils de la liste selon le nombre de comptes : la règle
// commune du produit, listTools de accounts.ts (≤ 5 la liste seule, ≥ 6 pastilles, ≥ 15 recherche, ≥ 50 sections).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import type { AccountMode, NotifAccount, NotifType } from './api-notifications.ts'
import { ACCOUNT_KEY_RE } from './platforms.ts'
import { fold } from './text.ts'

/** Types rangés par rubrique, dans l'ordre des rubriques ; une rubrique sans type n'apparaît pas. */
export function byCategory<T extends Pick<NotifType, 'category'>>(types: T[], categories: { key: string; label: string }[]) {
  return categories.map(c => ({ ...c, types: types.filter(x => x.category === c.key) })).filter(c => c.types.length > 0)
}

/** Types « importants » (niveau critique ou important) parmi ceux d'un compte : mode « Seulement l'important ». */
export function importantOf<T extends Pick<NotifType, 'key' | 'level'>>(acc: Pick<NotifAccount, 'types'>, types: T[]): T[] {
  return types.filter(x => acc.types.includes(x.key) && (x.level === 'critique' || x.level === 'important'))
}

/** Nombre de types coupés pour ce compte (mode « Personnalisé ») : « Personnalisé · 2 coupés ». */
export function offCount(acc: { mode: AccountMode; off: string[]; types: string[] }): number {
  return acc.mode === 'custom' ? acc.off.filter(k => acc.types.includes(k)).length : 0
}

/** Coche / décoche un type dans le mode « Personnalisé » : liste triée des types coupés. */
export function toggleOff(off: string[], key: string, on: boolean): string[] {
  const s = new Set(off)
  if (on) s.delete(key)
  else s.add(key)
  return [...s].sort()
}

/** Compte demandé par l'adresse (`instagram:9`) → clé normalisée (plateforme connue, id sans zéro de tête), sinon
 *  null. Rend une chaîne, la clé des réglages (NotifAccount.key) ; parseAccountKey de accounts.ts rend un objet. */
export function normalizeAccountKey(v: string | null | undefined): string | null {
  const m = ACCOUNT_KEY_RE.exec((v || '').trim())
  return m ? `${m[1]}:${Number(m[2])}` : null
}

export type AccountFilter = { platform: string | null; special: boolean; q: string }

/** Comptes affichés : plateforme, « Réglés à part » (mode autre que « Comme d'habitude »), recherche par nom. Le @
 *  est gardé (fold `at: false`) : on cherche dans un nom affiché, pas un pseudo. */
export function filterAccounts<A extends Pick<NotifAccount, 'platform' | 'name' | 'mode'>>(list: A[], f: AccountFilter): A[] {
  const q = fold(f.q.trim(), { at: false })
  return list.filter(a => (!f.platform || a.platform === f.platform) && (!f.special || a.mode !== 'default')
    && (!q || fold(a.name || '', { at: false }).includes(q)))
}

/** Sections par groupe (= client) pour les longues listes : un compte paraît dans chacun de ses groupes ; ceux
 *  qui n'en ont aucun vont dans la dernière section (`id` null). Sections vides retirées, groupes par nom. */
export function sectionsByGroup<A extends Pick<NotifAccount, 'key'>>(
  list: A[], groups: { id: number; name: string; accounts: { platform: string; id: number }[] }[],
): { id: number | null; name: string | null; accounts: A[] }[] {
  const seen = new Set<string>()
  const out: { id: number | null; name: string | null; accounts: A[] }[] = []
  for (const g of [...groups].sort((a, b) => a.name.localeCompare(b.name))) {
    const keys = new Set(g.accounts.map(x => `${x.platform}:${x.id}`))
    const accounts = list.filter(a => keys.has(a.key))
    accounts.forEach(a => seen.add(a.key))
    if (accounts.length) out.push({ id: g.id, name: g.name, accounts })
  }
  const rest = list.filter(a => !seen.has(a.key))
  if (rest.length) out.push({ id: null, name: null, accounts: rest })
  return out
}
