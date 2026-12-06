// Pastilles d'une ligne de la liste d'attente (/admin/utilisateurs/attente) : méthode d'inscription et adresse e-mail
// confirmée ou non. Libellés en français, traduits à l'affichage.

/** `method` : méthode connue ; `neutral` : valeur que le site ne connaît pas. */
export type MethodTone = 'method' | 'neutral'
export interface Badge<T extends string> { label: string; tone: T }

const METHODS: Record<string, string> = { google: 'Google', apple: 'Apple', local: 'E-mail' }

/** Pastille de la méthode d'inscription (`auth_source`), ou null si l'API ne la donne pas. */
export function authMethodBadge(source: string | null | undefined): Badge<MethodTone> | null {
  if (!source) return null
  const label = METHODS[source]
  return label ? { label, tone: 'method' } : { label: 'Autre', tone: 'neutral' }
}

/** Pastille de confirmation de l'adresse e-mail, ou null si l'API ne la donne pas. */
export function confirmationBadge(confirmed: boolean | null | undefined): Badge<'ok' | 'warn'> | null {
  if (confirmed == null) return null
  return confirmed ? { label: 'Confirmé', tone: 'ok' } : { label: 'Non confirmé', tone: 'warn' }
}
