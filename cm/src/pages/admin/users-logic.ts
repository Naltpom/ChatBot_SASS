// Règles d'affichage de la page Utilisateurs (sans React, testées : users-logic.test.ts). Libellés en français,
// traduits avec t() à l'affichage.
import type { AdminFeature, AdminUser, FeatureSource, FeatureState } from '../../api/admin'

/** Choix d'une personne pour une fonctionnalité : suivre le défaut, ou une exception. */
export type Choice = 'default' | 'on' | 'off'
/** Réglage global d'une fonctionnalité : règle automatique, ou activée / désactivée pour tous. */
export type GlobalChoice = 'auto' | 'on' | 'off'

export const choiceOf = (s: Pick<FeatureState, 'override'> | undefined): Choice =>
  s?.override == null ? 'default' : s.override ? 'on' : 'off'
export const enabledOf = (c: Choice | GlobalChoice): boolean | null => c === 'on' ? true : c === 'off' ? false : null
export const globalChoiceOf = (f: Pick<AdminFeature, 'default'>): GlobalChoice =>
  f.default == null ? 'auto' : f.default ? 'on' : 'off'

/** Libellé du choix « par défaut » : avec sa valeur quand on la connaît (aucune exception en cours). */
export function defaultLabel(s: FeatureState | undefined): string {
  if (!s || s.override != null) return 'Par défaut'
  return s.on ? 'Par défaut (oui)' : 'Par défaut (non)'
}

export const SOURCE_LABEL: Record<FeatureSource, string> = {
  user: 'Exception', default: 'Réglage global', auto: 'Automatique', env: 'Serveur (secours)',
}

/** Après un changement d'exception : la ligne telle qu'on peut la deviner en attendant la réponse de l'API. */
export function withChoice(u: AdminUser, key: string, c: Choice, f?: AdminFeature): AdminUser {
  const cur = u.features[key]
  const override = enabledOf(c)
  let next: FeatureState
  if (f?.env_forced) next = { on: true, source: 'env', override, note: cur?.note ?? null }
  else if (override != null) next = { on: override, source: 'user', override, note: cur?.note ?? null }
  else if (f && f.default != null) next = { on: f.default, source: 'default', override: null, note: cur?.note ?? null }
  else next = { on: cur?.source === 'user' ? false : !!cur?.on, source: 'auto', override: null, note: cur?.note ?? null }
  return { ...u, features: { ...u.features, [key]: next } }
}

/** Badges d'une personne, dans l'ordre d'affichage. */
export function badgesOf(u: AdminUser): { label: string; tone: 'purple' | 'info' | 'ok' | 'warn' | 'muted' }[] {
  const out: { label: string; tone: 'purple' | 'info' | 'ok' | 'warn' | 'muted' }[] = []
  if (u.is_superadmin) out.push({ label: 'Superadmin', tone: 'purple' })
  else if (u.is_staff) out.push({ label: 'Équipe', tone: 'info' })
  if (u.cm_access === 'beta') out.push({ label: 'Bêta', tone: 'ok' })
  if (u.access === 'waitlist') out.push({ label: 'Liste d’attente', tone: 'warn' })
  if (!u.is_active) out.push({ label: 'Désactivé', tone: 'muted' })
  return out
}

/** Nombre d'exceptions d'une personne. */
export const overridesOf = (u: AdminUser) => Object.values(u.features).filter(s => s.override != null).length
