// Session mobile en mémoire et abonnés prévenus quand elle change (renouvelée ou re-vérifiée) : les en-têtes déjà
// donnés au lecteur vidéo ou à une page web ne valent plus. Pur (testé avec Node) : lib/http.ts s'en sert.

export function changeListeners() {
  const fns = new Set<() => void>()
  return {
    /** Rend la fonction de désabonnement. */
    on(fn: () => void): () => void {
      fns.add(fn)
      return () => { fns.delete(fn) }
    },
    emit() {
      for (const fn of [...fns]) {
        try { fn() } catch { /* un abonné en erreur ne prive pas les autres */ }
      }
    },
  }
}

export interface MobileSession { token: string; until: number }

export function sessionStore(now: () => number = Date.now) {
  let current: MobileSession | null = null
  const listeners = changeListeners()
  return {
    get: (): MobileSession | null => current,
    /** Fin de la session courante (ms depuis l'epoch), null sans session. */
    expiresAt: (): number | null => current?.until ?? null,
    /** Session renouvelée ou re-vérifiée : chaque abonné est prévenu une fois. */
    renew(token: string, expiresIn: number) {
      current = { token, until: now() + expiresIn * 1000 }
      listeners.emit()
    },
    /** Session de la connexion, ou aucune à la déconnexion (onSignedOut prévient alors) : rien à refaire pour les abonnés. */
    set(token: string | null, expiresIn = 0) {
      current = token && expiresIn ? { token, until: now() + expiresIn * 1000 } : null
    },
    /** Rend la fonction de désabonnement. */
    onChange: (fn: () => void) => listeners.on(fn),
  }
}
