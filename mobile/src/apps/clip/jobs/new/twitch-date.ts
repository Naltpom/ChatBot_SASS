// Date courte d'un clip ou d'un stream : « 5 déc. », avec l'année seulement si ce n'est pas l'année en cours.
import { locale } from '../../../../lib/i18n'

export function fmtDay(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  const year = d.getFullYear() !== new Date().getFullYear() ? 'numeric' : undefined
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'short', year })
}
