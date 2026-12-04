// Carte générique d'une publication hors réseaux dans le planning (GET /calendar → extras : épisodes de podcast…).
// Le planning n'en connaît pas la nature : titre, sous-titre, heure, état, icône et page à ouvrir viennent du serveur
// (api/src/services/cm_sources.py). Une source nouvelle s'y affiche sans rien changer ici.
import { Link } from 'react-router-dom'
import type { CalendarExtra } from '../api'
import { fmtTime } from '../format'
import { t } from '../i18n'
import { Icon, type IconName } from './ui'

const ICONS: IconName[] = ['mic', 'calendar', 'video', 'image', 'text']
const STATE: Record<CalendarExtra['state'], string> = { planned: 'Programmé', done: 'Publié', failed: 'Erreur' }

/** Éléments par jour (clé AAAA-MM-JJ, heure locale), comme les publications du planning. */
export function extrasByDay(extras: CalendarExtra[] | undefined, dayKey: (d: Date) => string): Map<string, CalendarExtra[]> {
  const m = new Map<string, CalendarExtra[]>()
  for (const x of extras || []) {
    if (!x.at) continue
    const k = dayKey(new Date(x.at))
    m.set(k, [...(m.get(k) || []), x])
  }
  return m
}

export function PlanningExtra({ x }: { x: CalendarExtra }) {
  const icon = (ICONS as string[]).includes(x.icon) ? (x.icon as IconName) : 'calendar'
  return (
    <Link to={x.href} className={`pl-extra pl-extra-${x.state}`} title={x.detail || undefined}>
      <span className="pl-extra-ico"><Icon name={icon} size={18} /></span>
      <span className="col grow" style={{ gap: 2 }}>
        <span className="small ellipsis" style={{ fontWeight: 600 }}>{x.title}</span>
        <span className="tiny muted ellipsis">
          {x.at ? `${fmtTime(x.at)} · ` : ''}{t(x.kind_label)}{x.subtitle ? ` · ${x.subtitle}` : ''} · {t(STATE[x.state])}
        </span>
      </span>
    </Link>
  )
}
