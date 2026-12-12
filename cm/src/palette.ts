// Préférences d'affichage. La couleur (orange par défaut, bleu océan, vert forêt) et la langue sont celles du
// compte (GET / PATCH /api/cm/profile), communes au site et à l'app. Le thème clair / sombre est propre à CET
// appareil : passer le PC en sombre le soir ne doit pas mettre le téléphone en sombre en plein jour. Il n'est
// donc ni envoyé au compte ni repris du compte (les anciennes versions de l'app l'envoient encore : ignoré ici).
// Une copie locale applique le tout avant le premier affichage. `rev` = numéro des préférences sur le compte :
// au chargement, si le compte a un autre numéro, on reprend sa couleur et sa langue ; sinon rien ne change.
// Appliquée sur <html data-palette data-theme> ; l'icône d'onglet suit la couleur.
import { applyLang, resolve, settingLang } from './i18n'
import { accountChange, fadeAppearance, firstSync, fromAccount, isLang, type AccountPrefs, type Appearance, type Palette, type ThemePref } from './appearance-logic'
export type { Appearance, Palette, ThemePref }

export const PALETTES: { id: Palette; label: string; color: string }[] = [
  { id: 'warm', label: 'Orange', color: '#F05A28' },
  { id: 'ocean', label: 'Bleu océan', color: '#0071e3' },
  { id: 'forest', label: 'Vert forêt', color: '#1f6b4a' },
]
export const THEMES: { id: ThemePref; label: string }[] = [
  { id: 'system', label: 'Automatique' }, { id: 'light', label: 'Clair' }, { id: 'dark', label: 'Sombre' },
]
const KEY = 'cm.appearance'
const OLD_KEY = 'cm.palette'          // ancien choix, gardé dans le navigateur seulement
const isPalette = (v: unknown): v is Palette => v === 'warm' || v === 'ocean' || v === 'forest'
const isTheme = (v: unknown): v is ThemePref => v === 'system' || v === 'light' || v === 'dark'

/** Copie locale (ou valeurs par défaut ; rev -1 = jamais synchronisée). */
export function getAppearance(): Appearance {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || 'null')
    if (v && isPalette(v.palette) && isTheme(v.theme) && typeof v.rev === 'number') return { ...v, language: isLang(v.language) ? v.language : 'system' }
    const old = localStorage.getItem(OLD_KEY)
    return { palette: isPalette(old) ? old : 'warm', theme: 'system', language: 'system', rev: -1 }
  } catch { return { palette: 'warm', theme: 'system', language: 'system', rev: -1 } }
}
export const getPalette = (): Palette => getAppearance().palette

function save(a: Appearance) {
  try { localStorage.setItem(KEY, JSON.stringify(a)); localStorage.setItem(OLD_KEY, a.palette) } catch { /* stockage indisponible */ }
}

function favicon(color: string) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" rx="6.2" fill="${color}"/><rect x="5" y="6.2" width="7.4" height="12.2" rx="1.8" fill="#fff" opacity=".45"/><rect x="8.3" y="5.4" width="7.4" height="12.2" rx="1.8" fill="#fff" opacity=".7"/><rect x="11.6" y="4.6" width="7.4" height="12.8" rx="1.8" fill="#fff"/><path d="M14.3 8.8v4.6l3.6-2.3z" fill="${color}"/></svg>`
  const link = document.querySelector<HTMLLinkElement>('link[rel="icon"]')
  if (link) link.href = 'data:image/svg+xml,' + encodeURIComponent(svg)
}

export function applyAppearance(a: Pick<Appearance, 'palette' | 'theme'>) {
  const root = document.documentElement
  if (a.palette === 'warm') delete root.dataset.palette; else root.dataset.palette = a.palette
  if (a.theme === 'system') delete root.dataset.theme; else root.dataset.theme = a.theme
  if (a.palette !== 'warm') {
    const p = PALETTES.find(x => x.id === a.palette)
    if (p) favicon(p.color)
  } else { const link = document.querySelector<HTMLLinkElement>('link[rel="icon"]'); if (link) link.href = '/favicon.svg' }
  window.dispatchEvent(new CustomEvent('cm-appearance'))
}
/** Compatibilité : ancien appel au démarrage. */
export const applyPalette = (p: Palette) => applyAppearance({ palette: p, theme: getAppearance().theme })

const call = async (init?: RequestInit): Promise<AccountPrefs> => {
  const r = await fetch('/api/cm/profile', { credentials: 'same-origin', ...init,
    headers: { 'Content-Type': 'application/json', 'X-Chapote-App': 'cm', 'X-Chapote-Lang': settingLang() } })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

/** Après la connexion : reprend la couleur et la langue du compte si son numéro a changé (le thème reste celui
 *  de ce navigateur). Un choix fait ici avant la synchronisation (rev -1) est envoyé au compte s'il n'y en a pas
 *  encore (rev 0). */
export async function syncAppearance(): Promise<void> {
  const local = getAppearance()
  let srv: AccountPrefs
  try { srv = await call() } catch { return }
  if (srv.prefs_rev === local.rev) return
  const first = firstSync(local, srv)
  if (first) {
    try { srv = await call({ method: 'PATCH', body: JSON.stringify(first) }) } catch { return }
  }
  const next = fromAccount(local, srv)
  save(next)
  applyAppearance(next)
  applyLang(resolve(next.language))
}

/** Choix fait ici : appliqué tout de suite, en fondu si la couleur ou le thème change. La couleur et la langue sont
 *  ensuite enregistrées sur le compte (le site et l'app les reprennent) ; le thème reste sur ce navigateur. */
export async function setAppearance(change: Partial<Pick<Appearance, 'palette' | 'theme' | 'language'>>): Promise<void> {
  const cur = getAppearance()
  const next = { ...cur, ...change }
  save(next)
  const apply = () => applyAppearance(next)
  const env = { viewTransitions: typeof document.startViewTransition === 'function',
    reducedMotion: window.matchMedia('(prefers-reduced-motion: reduce)').matches }
  if (fadeAppearance(cur, next, env)) document.startViewTransition(apply); else apply()
  const shared = accountChange(change)
  if (shared) {
    try { save(fromAccount(next, await call({ method: 'PATCH', body: JSON.stringify(shared) }))) }
    catch { /* hors ligne : gardé ici, renvoyé au prochain choix */ }
  }
  if (change.language) applyLang(resolve(change.language))
}
export const setPalette = (p: Palette) => setAppearance({ palette: p })
