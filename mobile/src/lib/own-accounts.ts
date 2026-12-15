// Comptes de la personne : les siens, ceux partagés avec elle, aucun.
import { useSession } from './session'

/** Mes propres comptes (pas ceux des groupes partagés avec moi). */
export function useOwnAccounts() {
  const { accounts } = useSession()
  return accounts.filter(a => a.mine !== false)
}

/** Aucun compte, ni à moi ni partagé avec moi (liste lue) : les pages principales proposent alors « Connecter un compte ». */
export function useNoAccount(): boolean {
  const { me, ready, spaces } = useSession()
  return !!me && ready && spaces.length > 0 && spaces.every(s => !(s.accounts || 0))
}

/** Comptes visibles grâce à une invitation acceptée. */
export function useSharedAccounts() {
  const { accounts } = useSession()
  return accounts.filter(a => a.mine === false)
}
