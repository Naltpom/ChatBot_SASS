// Parcours d'arrivée (web) : deux drapeaux de session, sans état serveur.
// - « nouveau » : posé à l'inscription ; l'accueil (/) envoie alors vers /bienvenue, qui l'efface (une seule fois).
// - « retour » : posé quand /bienvenue envoie chez TikTok, Google ou Instagram ; au retour sur la page d'arrivée de
//   la connexion (Comptes, Bibliothèque), on revient à l'étape au lieu de laisser la personne perdue (30 min au plus).
const NEW = 'cm.welcome.new'
const BACK = 'cm.welcome.back'
const BACK_TTL = 30 * 60_000

const put = (k: string, v: string) => { try { sessionStorage.setItem(k, v) } catch { /* stockage indisponible */ } }
const take = (k: string): string | null => {
  try { const v = sessionStorage.getItem(k); sessionStorage.removeItem(k); return v } catch { return null }
}

export const markNewAccount = () => put(NEW, '1')
/** Lecture sans effacer (l'accueil peut être rendu deux fois) ; /bienvenue l'efface avec `takeNewAccount`. */
export const isNewAccount = () => { try { return sessionStorage.getItem(NEW) === '1' } catch { return false } }
export const takeNewAccount = () => take(NEW) === '1'
export const markWelcomeLeave = () => put(BACK, String(Date.now()))
/** Vrai une seule fois, si on revient d'une connexion lancée depuis /bienvenue. */
export function takeWelcomeReturn(now = Date.now()): boolean {
  const v = Number(take(BACK))
  return v > 0 && now - v < BACK_TTL
}

/** Étapes de /bienvenue, reprises telles quelles par /inscription (précédées de « Compte ») : mêmes mots, même ordre. */
export const WELCOME_STEPS = ['Vos informations', 'Vos comptes', 'Google Drive', 'Première vidéo'] as const
