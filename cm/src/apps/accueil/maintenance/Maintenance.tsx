// Page de maintenance (CM_APP_MAINTENANCE=true, services/cm_launch.py) : pour tout le monde sauf le staff.
// Fin prévue (CM_APP_MAINTENANCE_FIN) affichée dans l'heure locale du visiteur, avec le temps restant.
// L'état est relu toutes les minutes : la page se rouvre seule à la fin de la maintenance.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getLaunchStatus } from '../../../lib/api'
import { Brand } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { getLang, t } from '../../../lib/i18n'
import '../../../ui/launch.css'

function endText(iso: string | null, now: number): { when: string; left: string | null; late: boolean } | null {
  if (!iso) return null
  const end = new Date(iso)
  if (Number.isNaN(end.getTime())) return null
  const locale = getLang() === 'en' ? 'en-GB' : 'fr-FR'
  const sameDay = new Date(now).toDateString() === end.toDateString()
  const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(end)
  const day = new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long' }).format(end)
  const when = sameDay ? t('aujourd’hui à {h}', { h: time }) : t('{d} à {h}', { d: day, h: time })
  const ms = end.getTime() - now
  if (ms <= 0) return { when, left: null, late: true }
  const min = Math.ceil(ms / 60000)
  const left = min < 60 ? t('dans {n} min', { n: min }) : min < 48 * 60 ? t('dans {h} h {m}', { h: Math.floor(min / 60), m: String(min % 60).padStart(2, '0') }) : null
  return { when, left, late: false }
}

export default function Maintenance() {
  const { me, launchStatus, signOut } = useSession()
  const [now, setNow] = useState(() => Date.now())
  const [end, setEnd] = useState<string | null>(launchStatus?.maintenance_end ?? null)
  const [checking, setChecking] = useState(false)

  useEffect(() => { document.title = `${t('Maintenance')} · Chapote CM` }, [])
  const endChanged = useChanged(launchStatus?.maintenance_end)
  if (endChanged) setEnd(launchStatus?.maintenance_end ?? null)

  const check = async () => {
    setChecking(true)
    try {
      const st = await getLaunchStatus()
      setEnd(st.maintenance_end)
      if (!st.maintenance) window.location.reload()
    } catch { /* toujours en maintenance, ou réseau coupé */ } finally { setChecking(false); setNow(Date.now()) }
  }
  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 30_000)
    const poll = window.setInterval(check, 60_000)
    return () => { window.clearInterval(tick); window.clearInterval(poll) }
  }, [])

  const e = endText(end, now)

  return (
    <div className="lm">
      <header className="lw-top">
        <Brand />
        {me ? <button type="button" className="btn btn-sm" onClick={signOut}>{t('Se déconnecter')}</button>
          : <Link to="/connexion" className="small muted">{t('Connexion équipe')}</Link>}
      </header>
      <main className="lm-main">
        <div className="lm-card" role="status" aria-live="polite">
          <div className="lm-art" aria-hidden="true">
            <svg viewBox="0 0 120 120" width="120" height="120">
              <circle cx="60" cy="60" r="54" className="lm-ring" />
              <g className="lm-gear">
                <path d="M60 34l5 1 2 8 6 3 7-4 6 6-4 7 3 6 8 2 1 5-1 5-8 2-3 6 4 7-6 6-7-4-6 3-2 8-5 1-5-1-2-8-6-3-7 4-6-6 4-7-3-6-8-2-1-5 1-5 8-2 3-6-4-7 6-6 7 4 6-3 2-8z" />
                <circle cx="60" cy="60" r="10" className="lm-hole" />
              </g>
            </svg>
          </div>
          <p className="lw-eyebrow warn"><i aria-hidden="true" />{t('Maintenance en cours')}</p>
          <h1>{t('On peaufine Chapote CM.')}</h1>
          <p className="lw-lead">{t('Le site et l’app sont fermés quelques instants, le temps d’une mise à jour.')}</p>
          {e && (
            <div className="lm-eta">
              <span>{e.late ? t('C’est un peu plus long que prévu') : t('Retour prévu')}</span>
              <strong>{e.late ? t('Encore quelques minutes') : e.when}</strong>
              {e.left && <small>{e.left}</small>}
            </div>
          )}
          <ul className="lm-reassure">
            <li>{t('Vos publications programmées partent quand même à l’heure.')}</li>
            <li>{t('Rien n’est perdu : vos comptes, vos vidéos et vos réglages vous attendent.')}</li>
          </ul>
          <button type="button" className="btn btn-primary" onClick={check} disabled={checking}>
            {checking ? <><span className="spin" aria-hidden="true" />{t('Vérification…')}</> : t('Réessayer')}
          </button>
        </div>
        <p className="tiny muted lm-foot"><Link to="/privacy">{t('Confidentialité')}</Link> · <Link to="/terms">{t('Conditions d’utilisation')}</Link></p>
      </main>
    </div>
  )
}
