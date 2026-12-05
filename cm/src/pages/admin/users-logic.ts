// Règles d'affichage de la page Utilisateurs (sans React, testées : users-logic.test.ts). Libellés en français,
// traduits avec t() à l'affichage.
import type { AdminFeature, AdminUser, FeatureSource, FeatureState, MemberRole, MemberStatus } from '../../api/admin'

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

/** Libellé dans la langue de l'interface : anglais s'il existe, sinon français, sinon la clé. */
export const featureLabel = (f: Pick<AdminFeature, 'key' | 'label' | 'label_en'>, lang: string): string =>
  (lang === 'en' && f.label_en) || f.label || f.key
export const featureDescription = (f: Pick<AdminFeature, 'description' | 'description_en'>, lang: string): string =>
  (lang === 'en' && f.description_en) || f.description

/** Nom d'un groupe de briques (fournisseur), à passer à t() ; un fournisseur sans libellé garde son identifiant. */
export const BRICK_GROUP_LABEL: Record<string, string> = {
  content: 'Content : publications et vidéos',
  community: 'Community : commentaires et messages',
  account: 'Comptes : abonnés et connexion',
  storage: 'Stockage : Drive',
  library: 'Bibliothèque : nouvelles vidéos des dossiers',
  webhook: 'Webhooks : appels d’URL',
}
export const brickGroupLabel = (group: string): string => BRICK_GROUP_LABEL[group] ?? group

/** Briques groupées par fournisseur (`group`, sinon le fournisseur lu dans `brick.<fournisseur>.…`), dans l'ordre de
 *  l'API. */
export function brickGroups(bricks: AdminFeature[]): { group: string; items: AdminFeature[] }[] {
  const out: { group: string; items: AdminFeature[] }[] = []
  for (const f of bricks) {
    const group = f.group || f.key.split('.')[1] || f.key
    const found = out.find(g => g.group === group)
    if (found) found.items.push(f)
    else out.push({ group, items: [f] })
  }
  return out
}

export const SOURCE_LABEL: Record<FeatureSource, string> = {
  user: 'Exception', default: 'Réglage global', auto: 'Automatique',
}

/** Après un changement d'exception : la ligne telle qu'on peut la deviner en attendant la réponse de l'API. */
export function withChoice(u: AdminUser, key: string, c: Choice, f?: AdminFeature): AdminUser {
  const cur = u.features[key]
  const override = enabledOf(c)
  let next: FeatureState
  if (override != null) next = { on: override, source: 'user', override, note: cur?.note ?? null }
  else if (f && f.default != null) next = { on: f.default, source: 'default', override: null, note: cur?.note ?? null }
  else next = { on: cur?.source === 'user' ? false : !!cur?.on, source: 'auto', override: null, note: cur?.note ?? null }
  return { ...u, features: { ...u.features, [key]: next } }
}

type Tone = 'purple' | 'info' | 'ok' | 'warn' | 'danger' | 'muted'

/** Rôle dans cm : le propriétaire de la plateforme et les admins de CM sont « admin ». */
export const roleOf = (u: Pick<AdminUser, 'owner' | 'is_superadmin' | 'role'>): MemberRole =>
  u.owner || u.is_superadmin ? 'admin' : u.role || 'member'
/** Adhésion à cm ; API sans `status` : déduite de l'accès (liste d'attente, accès donné), sinon null. */
export const statusOf = (u: Pick<AdminUser, 'status' | 'access' | 'cm_access'>): MemberStatus | null =>
  u.status !== undefined ? u.status : u.access === 'waitlist' ? 'waitlist' : u.cm_access ? 'active' : null

export const ROLE_LABEL: Record<MemberRole, string> = { member: 'Membre', admin: 'Admin de CM', service: 'Service' }
export const STATUS_LABEL: Record<MemberStatus, string> = { active: 'Accès donné', waitlist: 'Liste d’attente', blocked: 'Refusé' }
export const STATUS_TONE: Record<MemberStatus, Tone> = { active: 'ok', waitlist: 'warn', blocked: 'danger' }

/** « Membre · Accès donné » : rôle et adhésion, en deux libellés (traduits à l'affichage). */
export function memberLine(u: AdminUser): string[] {
  const st = statusOf(u)
  return [u.owner ? 'Propriétaire' : ROLE_LABEL[roleOf(u)], st ? STATUS_LABEL[st] : 'Sans adhésion']
}

/** Badges d'une personne, dans l'ordre d'affichage. */
export function badgesOf(u: AdminUser): { label: string; tone: Tone }[] {
  const out: { label: string; tone: Tone }[] = []
  const st = statusOf(u)
  if (u.owner) out.push({ label: 'Propriétaire', tone: 'purple' })
  else if (u.is_superadmin) out.push({ label: 'Admin de CM', tone: 'purple' })
  else if (u.role === 'service') out.push({ label: 'Service', tone: 'info' })
  else if (u.is_staff) out.push({ label: 'Équipe', tone: 'info' })
  if (st === 'blocked') out.push({ label: 'Refusé', tone: 'danger' })
  else {
    if (u.cm_access === 'beta') out.push({ label: 'Bêta', tone: 'ok' })
    if (st === 'waitlist' || u.access === 'waitlist') out.push({ label: 'Liste d’attente', tone: 'warn' })
  }
  if (!u.is_active) out.push({ label: 'Désactivé', tone: 'muted' })
  return out
}

/** Actions de la fiche : accès (donner, liste d'attente, refuser) et rôle (nommer admin, retirer). Aucune sur le
 *  propriétaire de la plateforme ; sur soi-même, rien qui retire son accès ou son rôle d'admin (l'API refuse : 409). */
export type MemberAction = 'give' | 'waitlist' | 'block' | 'admin' | 'unadmin'
export function memberActions(u: AdminUser, selfId: number | null | undefined): MemberAction[] {
  if (u.owner) return []
  const self = selfId != null && u.id === selfId
  const st = statusOf(u)
  const role = roleOf(u)
  const out: MemberAction[] = []
  if (st !== 'active') out.push('give')
  if (!self && st !== 'waitlist') out.push('waitlist')
  if (!self && st !== 'blocked') out.push('block')
  if (role === 'member') out.push('admin')
  else if (role === 'admin' && !self) out.push('unadmin')
  return out
}

/** Nombre d'exceptions d'une personne. */
export const overridesOf = (u: AdminUser) => Object.values(u.features).filter(s => s.override != null).length
