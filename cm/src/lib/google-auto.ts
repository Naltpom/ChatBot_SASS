const NO_AUTO = 'cm.google.no-auto'
/** « Se déconnecter » : Google ne reconnecte plus tout seul ce navigateur (l'encart reste proposé). */
export function forgetGoogleAuto() {
  try { localStorage.setItem(NO_AUTO, '1') } catch { /* stockage indisponible */ }
  try { window.google?.accounts?.id?.disableAutoSelect?.() } catch { /* script pas chargé */ }
}
/** Connexion réussie : la reconnexion automatique par Google redevient possible. */
export function allowGoogleAuto() {
  try { localStorage.removeItem(NO_AUTO) } catch { /* stockage indisponible */ }
}
export const autoAllowed = () => { try { return localStorage.getItem(NO_AUTO) !== '1' } catch { return false } }
