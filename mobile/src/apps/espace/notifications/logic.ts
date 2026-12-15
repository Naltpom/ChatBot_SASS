// Règles de l'écran Notifications, sans React Native (testées : logic.test.ts ; mêmes règles que le site,
// cm/src/apps/espace/settings/notif-logic.ts) : rubriques des types, résumé
// de l'exception d'un compte, outils de la liste des comptes selon leur nombre (règle commune du produit :
// ≤ 5 la liste seule, ≥ 6 pastilles de filtre, ≥ 15 recherche, ≥ 50 sections par groupe), et ?account=.
import type { AccountMode, NotifAccount, NotifType } from '../../../lib/api-notifications'
import { ACCOUNT_KEY_RE } from '../../../core/socle/platforms.ts'

export const CHIPS_AT = 6
export const SEARCH_AT = 15
export const GROUPS_AT = 50

/** Outils de liste à montrer pour `n` éléments. */
export function listTools(n: number) {
  return { chips: n >= CHIPS_AT, search: n >= SEARCH_AT, groups: n >= GROUPS_AT }
}

/** Types rangés par rubrique, dans l'ordre des rubriques ; une rubrique sans type n'apparaît pas. */
export function byCategory(types: NotifType[], categories: { key: string; label: string }[]) {
  return categories.map(c => ({ ...c, types: types.filter(x => x.category === c.key) })).filter(c => c.types.length > 0)
}

/** Types « importants » (niveau critique ou important) parmi ceux d'un compte : mode « Seulement l'important ». */
export function importantOf(acc: NotifAccount, types: NotifType[]): NotifType[] {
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

/** `instagram:9` (?account=) → clé valide (plateforme connue, id numérique), sinon null. */
export function parseAccountKey(v: string | null | undefined): string | null {
  const m = ACCOUNT_KEY_RE.exec((v || '').trim())
  return m ? `${m[1]}:${Number(m[2])}` : null
}

const fold = (s: string) => s.normalize('NFD').replaceAll(/[̀-ͯ]/g, '').toLowerCase()

export type AccountFilter = { platform: string | null; special: boolean; q: string }

/** Comptes affichés : plateforme, « Réglés à part » (mode autre que « Comme d'habitude »), recherche par nom. */
export function filterAccounts<A extends Pick<NotifAccount, 'platform' | 'name' | 'mode'>>(list: A[], f: AccountFilter): A[] {
  const q = fold(f.q.trim())
  return list.filter(a => (!f.platform || a.platform === f.platform) && (!f.special || a.mode !== 'default')
    && (!q || fold(a.name || '').includes(q)))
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
