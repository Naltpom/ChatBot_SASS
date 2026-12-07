// Règles des préférences d'affichage, sans navigateur (testées : appearance-logic.test.ts). La couleur et la
// langue sont celles du compte ; le thème clair / sombre reste celui de l'appareil (jamais envoyé ni repris).
export type Palette = 'warm' | 'ocean' | 'forest'
export type ThemePref = 'system' | 'light' | 'dark'
export type LangPref = 'system' | 'fr' | 'en'
export interface Appearance { palette: Palette; theme: ThemePref; language: LangPref; rev: number }
/** Réponse de GET / PATCH /api/cm/profile (le champ `theme` qu'elle porte encore est ignoré). */
export interface AccountPrefs { palette: Palette; language?: string | null; prefs_rev: number }

export const isLang = (v: unknown): v is LangPref => v === 'system' || v === 'fr' || v === 'en'

/** Ce qui part au compte pour un choix fait ici (null si seul le thème change). */
export function accountChange(change: Partial<Pick<Appearance, 'palette' | 'theme' | 'language'>>): { palette?: Palette; language?: LangPref } | null {
  const out: { palette?: Palette; language?: LangPref } = {}
  if (change.palette) out.palette = change.palette
  if (change.language) out.language = change.language
  return out.palette || out.language ? out : null
}

/** Préférences après lecture du compte : sa couleur et sa langue, le thème de cet appareil. */
export function fromAccount(local: Appearance, srv: AccountPrefs): Appearance {
  return { palette: srv.palette, theme: local.theme, language: isLang(srv.language) ? srv.language : local.language, rev: srv.prefs_rev }
}

/** Premier passage d'un navigateur jamais synchronisé (rev -1) sur un compte vierge (rev 0) : ses choix de
 *  couleur et de langue deviennent ceux du compte. null : rien à envoyer. */
export function firstSync(local: Appearance, srv: AccountPrefs): { palette: Palette; language: LangPref } | null {
  return local.rev === -1 && srv.prefs_rev === 0 && (local.palette !== 'warm' || local.language !== 'system')
    ? { palette: local.palette, language: local.language } : null
}

/** Fondu entre l'affichage courant et le nouveau : seulement quand la couleur ou le thème change, que le navigateur
 *  sait faire une View Transition et que le mouvement n'est pas réduit. Sinon le changement est immédiat. */
export function fadeAppearance(cur: Pick<Appearance, 'palette' | 'theme'>, next: Pick<Appearance, 'palette' | 'theme'>,
  env: { viewTransitions: boolean; reducedMotion: boolean }): boolean {
  return env.viewTransitions && !env.reducedMotion && (cur.palette !== next.palette || cur.theme !== next.theme)
}
