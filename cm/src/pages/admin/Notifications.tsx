// Administration → Niveaux des notifications (/admin/notifications) : le niveau de chaque type (critique,
// important, info) fixe ses réglages PAR DÉFAUT pour tous les utilisateurs ; chacun garde le dernier mot dans ses
// propres réglages (seuls ses écarts au défaut sont enregistrés, ils ne bougent pas). Enregistré dès le choix.
// La liste vient du catalogue de l'API (api/src/services/cm_notif_catalog.py), rangée par catégorie.
import { useEffect, useState } from 'react'
import { getAdminLevels, resetAdminLevel, setAdminLevel, type AdminLevels, type AdminNotifType, type Level } from '../../api/admin'
import { Msg, Seg, Skeleton } from '../../components/ui'
import { t } from '../../i18n'
import { useSaved } from '../settings/shared'
import { AdminHead, BackToAdmin, errorText, useAdmin } from './shared'

/** Ce que donne le niveau, en clair : « Par défaut : téléphone, navigateur et e-mail ». */
function defaultsText(x: AdminNotifType): string {
  const on = [x.defaults.phone && t('téléphone'), x.defaults.web && t('navigateur'), x.defaults.email && t('e-mail')].filter(Boolean) as string[]
  const list = on.length > 1 ? t('{a} et {b}', { a: on.slice(0, -1).join(', '), b: on[on.length - 1] }) : on[0] || t('rien')
  return t('Par défaut : {list}', { list })
}

export default function AdminNotifications() {
  const run = useAdmin()
  const [data, setData] = useState<AdminLevels | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminLevels).then(setData).catch(e => setErr(errorText(e))) }, [run])
  const change = async (key: string, fn: () => Promise<AdminLevels>) => {
    setBusy(key); setErr('')
    try { setData(await run(fn)); ok() } catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const label = (lv: Level) => data?.levels.find(l => l.key === lv)?.label || lv
  const cats: { key: string; label: string; items: AdminNotifType[] }[] = []
  for (const x of data?.types || []) {
    const c = cats.find(g => g.key === x.category)
    if (c) c.items.push(x); else cats.push({ key: x.category, label: x.category_label, items: [x] })
  }
  return (
    <>
      <BackToAdmin />
      <AdminHead title={t('Niveaux des notifications')}>
        {t('Le niveau de chaque type fixe ses réglages par défaut pour tous les utilisateurs. Chacun garde le dernier mot dans ses réglages.')}
      </AdminHead>
      <Msg>{t('Critique et Important : téléphone, navigateur et e-mail (pour les types qui ont un e-mail). Info : téléphone et navigateur, sans e-mail.')}</Msg>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={320} />}
      {cats.map(c => (
        <section key={c.key} className="card col set-card" aria-labelledby={`cat-${c.key}`}>
          <h2 id={`cat-${c.key}`}>{c.label}</h2>
          {c.items.map(x => (
            <div key={x.key} className="admin-level">
              <div className="col" style={{ gap: 2, minWidth: 0 }}>
                <span className="strong">{x.label}</span>
                <span className="small muted">{x.description}</span>
                <span className="tiny muted">
                  {defaultsText(x)}
                  {x.always.length > 0 && ` · ${t('cloche et e-mail toujours actifs')}`}
                  {x.overridden && ` · ${t('niveau du catalogue : {level}', { level: label(x.default_level) })}`}
                </span>
              </div>
              <div className="row-nw admin-level-pick">
                <Seg<Level> label={t('Niveau de « {type} »', { type: x.label })} value={x.level}
                            options={(data?.levels || []).map(l => [l.key, l.label])}
                            onChange={lv => { if (lv !== x.level && busy == null) change(x.key, () => setAdminLevel(x.key, lv)) }} />
                {x.overridden && (
                  <button type="button" className="btn btn-ghost btn-sm" disabled={busy != null} onClick={() => change(x.key, () => resetAdminLevel(x.key))}>
                    {t('Rétablir')}
                  </button>
                )}
              </div>
            </div>
          ))}
        </section>
      ))}
      {saved}
    </>
  )
}
