// Portail des apps (/apps), plein écran : proposé à l'ouverture par l'accueil (main.tsx, `showPortal`). Choisir une app
// l'ouvre et la retient comme dernière app ; toutes les apps disponibles sont alors notées comme vues.
import { useEffect, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import {
  APPS, DEFAULT_APPS_PREFS, homeApp, launcherApps, launcherNewApps, launcherSeenAfterPortal, showLauncher,
  type AppId, type AppsPrefs,
} from '../core/apps.ts'
import { AppMark, useAppsPrefs } from '../components/Launcher'
import { BrandMark } from '../components/ui'
import { useSession } from '../session'
import { t } from '../i18n'

const PITCH: Record<AppId, string> = {
  content: 'Planning, publication et statistiques',
  community: 'Commentaires, messages et mots-clés',
  clip: 'Montage de vidéos courtes',
  chain: 'Automatisations',
}

export default function AppsPortalPage() {
  const { config } = useSession()
  const apps = config?.apps
  const { prefs, failed, save } = useAppsPrefs()
  const go = useNavigate()
  // Figés à la première lecture : l'enregistrement du choix ne doit pas effacer les « Nouveau » affichés.
  const [fresh, setFresh] = useState<AppId[] | null>(null)
  const [direct, setDirect] = useState(true)
  useEffect(() => {
    if (!prefs || fresh) return
    setFresh(launcherNewApps(prefs, apps))
    setDirect(prefs.open !== 'portal')
  }, [prefs]) // eslint-disable-line react-hooks/exhaustive-deps -- fresh sert de garde ; apps est lu à ce moment

  if (!config) return null
  if (!showLauncher(apps)) return <Navigate to={APPS[homeApp(apps)].siteHome} replace />
  const known = prefs ?? (failed ? DEFAULT_APPS_PREFS : null)

  const choose = (id: AppId) => {
    const patch: Partial<AppsPrefs> = { last: id, seen: launcherSeenAfterPortal(apps) }
    if (!direct) patch.open = 'portal'
    else if (known?.open === 'portal') patch.open = 'last'
    save(patch).catch(() => {})
    go(APPS[id].siteHome, { replace: true })
  }

  return (
    <main className="col" style={{ minHeight: '100dvh', alignItems: 'center', justifyContent: 'center', gap: 20, padding: '32px 16px' }}>
      <BrandMark size={44} />
      <h1 style={{ margin: 0, textAlign: 'center' }}>{t('Tes apps')}</h1>
      <div className="col" style={{ gap: 10, width: '100%', maxWidth: 520 }} aria-busy={!known}>
        {launcherApps(apps).map(id => (
          <button key={id} type="button" className="card gearmenu-item" disabled={!known} onClick={() => choose(id)}
                  style={{ width: '100%', border: 0, font: 'inherit', textAlign: 'left', cursor: 'pointer', padding: 16 }}>
            <AppMark id={id} size={48} />
            <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
              <span className="strong">{APPS[id].name}</span>
              <span className="small muted">{t(PITCH[id])}</span>
            </span>
            {fresh?.includes(id) && (
              <span className="chip-soft" style={{ background: APPS[id].color, color: '#fff' }}>{t('Nouveau')}</span>
            )}
          </button>
        ))}
      </div>
      <label className="check" style={{ maxWidth: 520 }}>
        <input type="checkbox" checked={direct} onChange={e => setDirect(e.target.checked)} />
        <span>{t('À l’ouverture, aller directement à la dernière app utilisée')}</span>
      </label>
    </main>
  )
}
