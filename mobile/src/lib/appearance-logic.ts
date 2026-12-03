// Règles de synchronisation des préférences d'affichage, sans React (testées : appearance-logic.test.ts).
// La couleur et la langue sont celles du compte, communes au site et à l'app ; le thème clair / sombre reste
// celui de ce téléphone : il n'est ni envoyé au compte, ni repris du compte (le site ou une ancienne version de
// l'app peuvent encore l'y écrire : ignoré).
import type { LangPref } from '../core/i18n.ts'  // « system », « fr » ou « en » : type commun (core/i18n.ts)
export type Palette = 'warm' | 'ocean' | 'forest'
export interface Shared { palette: Palette; langPref: LangPref }
export interface AccountPrefs { palette?: Palette; language?: LangPref; prefs_rev?: number }

export type Pull =
  | { kind: 'none' }                                                       // serveur sans préférences : rien à faire
  | { kind: 'push'; body: { palette: Palette; language: LangPref } }      // compte vierge : le choix du téléphone y part
  | { kind: 'apply'; palette: Palette; langPref: LangPref }               // changé ailleurs : on reprend le compte
  | { kind: 'same' }                                                       // déjà vu : le téléphone garde son choix

/** À l'ouverture (et au retour dans l'app) : que faire des préférences du compte. `seen` = dernier numéro vu. */
export function pullDecision(local: Shared, p: AccountPrefs, seen: number): Pull {
  if (!p.palette || p.prefs_rev == null) return { kind: 'none' }
  if (p.prefs_rev === 0 && (local.palette !== 'warm' || local.langPref !== 'system')) {
    return { kind: 'push', body: { palette: local.palette, language: local.langPref } }
  }
  if (p.prefs_rev !== seen) return { kind: 'apply', palette: p.palette, langPref: p.language || 'system' }
  return { kind: 'same' }
}

/** Choix fait dans l'app : ce qui part au compte (null si rien de partagé n'a changé). */
export function pushBody(now: Shared, synced: Shared): { palette?: Palette; language?: LangPref } | null {
  const body: { palette?: Palette; language?: LangPref } = {}
  if (now.palette !== synced.palette) body.palette = now.palette
  if (now.langPref !== synced.langPref) body.language = now.langPref
  return body.palette || body.language ? body : null
}
