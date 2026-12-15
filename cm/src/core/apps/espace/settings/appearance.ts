// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/appearance.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Préférences d'affichage. La couleur et la langue sont celles du compte (GET / PATCH /api/cm/profile), communes au
// site et à l'app ; le thème clair / sombre reste celui de l'appareil : jamais envoyé, jamais repris du compte.
// Chaque appareil retient le numéro `prefs_rev` vu en dernier et ne reprend le compte que s'il a changé.
export type Palette = 'warm' | 'ocean' | 'forest'
export type ThemePref = 'system' | 'light' | 'dark'
export type LangPref = 'system' | 'fr' | 'en'
export interface Shared { palette: Palette; language: LangPref }
/** Réponse de GET / PATCH /api/cm/profile (le champ `theme` qu'elle peut porter est ignoré). */
export interface AccountPrefs { palette?: Palette; language?: string | null; prefs_rev?: number }

export const isPalette = (v: unknown): v is Palette => v === 'warm' || v === 'ocean' || v === 'forest'
export const isTheme = (v: unknown): v is ThemePref => v === 'system' || v === 'light' || v === 'dark'
export const isLang = (v: unknown): v is LangPref => v === 'system' || v === 'fr' || v === 'en'

export type Pull =
  | { kind: 'none' }
  | { kind: 'push'; body: Shared }
  | { kind: 'apply'; palette: Palette; language: LangPref; rev: number }
  | { kind: 'same' }

/** Lecture du compte. `seen` : dernier numéro vu ici (-1 : jamais). `none` : serveur sans préférences ; `push` : compte
 *  vierge, les choix de cet appareil y partent ; `apply` : changé ailleurs, on reprend la couleur et la langue du
 *  compte (langue absente ou inconnue : celle de l'appareil) ; `same` : déjà vu. */
export function pullDecision(local: Shared, p: AccountPrefs, seen: number): Pull {
  if (!p.palette || p.prefs_rev == null) return { kind: 'none' }
  if (p.prefs_rev === 0 && (local.palette !== 'warm' || local.language !== 'system')) {
    return { kind: 'push', body: { palette: local.palette, language: local.language } }
  }
  if (p.prefs_rev !== seen) return { kind: 'apply', palette: p.palette, language: isLang(p.language) ? p.language : local.language, rev: p.prefs_rev }
  return { kind: 'same' }
}

/** Choix fait ici : ce qui part au compte (null si ni la couleur ni la langue n'ont changé). */
export function pushBody(now: Shared, synced: Shared): Partial<Shared> | null {
  const body: Partial<Shared> = {}
  if (now.palette !== synced.palette) body.palette = now.palette
  if (now.language !== synced.language) body.language = now.language
  return body.palette || body.language ? body : null
}

/** Fondu entre l'affichage courant et le nouveau : seulement quand la couleur ou le thème change, que le navigateur
 *  sait faire une View Transition et que le mouvement n'est pas réduit. Sinon le changement est immédiat. */
export function fadeAppearance(cur: { palette: Palette; theme: ThemePref }, next: { palette: Palette; theme: ThemePref },
  env: { viewTransitions: boolean; reducedMotion: boolean }): boolean {
  return env.viewTransitions && !env.reducedMotion && (cur.palette !== next.palette || cur.theme !== next.theme)
}
