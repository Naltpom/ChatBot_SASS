// Réglages → Apps : l'app ouverte au lancement et le portail des nouvelles apps, enregistrés sur le compte (les mêmes
// dans l'app mobile). Rubrique présente seulement avec le lanceur (au moins 2 apps).
import { useState } from 'react'
import { Navigate } from 'react-router-dom'
import { APPS, launcherApps, showLauncher, type AppId, type AppsOpen, type AppsPrefs } from '../../core/apps.ts'
import { AppMark, useAppsPrefs } from '../../components/Launcher'
import { Icon, Msg, Skeleton } from '../../components/ui'
import { useSession } from '../../session'
import { t } from '../../i18n'
import { SetHead, useSaved } from './shared'
import './notifications.css'

const ACCESS_LABEL = { members: 'Inclus', invited: 'Sur invitation', cm_admins: 'Admins de CM' } as const

export default function AppsSettingsPage() {
  const { config } = useSession()
  const apps = config?.apps
  const { prefs, failed, save } = useAppsPrefs()
  const [ok, toast] = useSaved()
  const [err, setErr] = useState('')
  if (!config) return null
  if (!showLauncher(apps)) return <Navigate to="/reglages" replace />

  const ids = launcherApps(apps)
  const set = (patch: Partial<AppsPrefs>) => {
    setErr('')
    save(patch).then(ok).catch(e => setErr(e?.message || t('Erreur')))
  }
  const choices: [AppsOpen, string, AppId | null][] = [
    ['last', t('Dernière app utilisée'), null],
    ...ids.map(id => [id, APPS[id].name, id] as [AppsOpen, string, AppId]),
    ['portal', t('Choisir à chaque ouverture'), null],
  ]

  return (
    <>
      <SetHead title={t('Apps')}>{t('Les mêmes réglages sur le site et dans l’app.')}</SetHead>
      {failed && <Msg kind="err">{t('Réglages des apps illisibles pour le moment. Réessayez plus tard.')}</Msg>}
      {!prefs && !failed && <Skeleton h={220} />}
      {prefs && (
        <>
          <section className="card col set-card" aria-labelledby="t-open">
            <h2 id="t-open">{t('À l’ouverture')}</h2>
            <div role="radiogroup" aria-labelledby="t-open" className="col" style={{ gap: 0 }}>
              {choices.map(([value, label, id]) => (
                <button key={value} type="button" role="radio" aria-checked={prefs.open === value} className="set-row"
                        onClick={() => set({ open: value })}>
                  {id ? <AppMark id={id} size={28} /> : <Icon name={value === 'last' ? 'clock' : 'grid'} />}
                  <span className="grow">{label}</span>
                  {prefs.open === value && <Icon name="check" />}
                </button>
              ))}
            </div>
            {prefs.open === 'clip' && (
              <p className="tiny muted" style={{ margin: 0 }}>{t('Clip Maker n’a pas d’écran dans l’app mobile : elle s’ouvre alors sur son accueil.')}</p>
            )}
          </section>

          <section className="card col set-card" aria-labelledby="t-mine">
            <h2 id="t-mine">{t('Mes apps')}</h2>
            {ids.map(id => (
              <div key={id} className="set-row" style={{ cursor: 'default' }}>
                <AppMark id={id} size={28} />
                <span className="grow">{APPS[id].name}</span>
                <span className="tiny muted">{t(ACCESS_LABEL[APPS[id].access])}</span>
              </div>
            ))}
          </section>

          <section className="card col set-card" aria-labelledby="t-new">
            <h2 id="t-new">{t('Nouvelles apps')}</h2>
            <label className="nt-dev" style={{ cursor: 'pointer' }}>
              <span className="grow">{t('Montrer le portail quand une nouvelle app arrive')}</span>
              <input type="checkbox" role="switch" className="nt-switch" checked={prefs.portal_new}
                     onChange={e => set({ portal_new: e.target.checked })} />
            </label>
          </section>
        </>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {toast}
    </>
  )
}
