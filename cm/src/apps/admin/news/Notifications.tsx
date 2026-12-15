// Administration → Niveaux des notifications (/admin/notifications) : le niveau de chaque type (critique,
// important, info) fixe ses réglages PAR DÉFAUT pour tous les utilisateurs ; chacun garde le dernier mot dans ses
// propres réglages (seuls ses écarts au défaut sont enregistrés, ils ne bougent pas). Enregistré dès le choix.
// La liste vient du catalogue de l'API (api/src/services/cm_notif_catalog.py), rangée par catégorie.
import { useEffect, useState } from 'react'
import { type AdminLevels, type AdminNotifType } from '../../../lib/admin-public-api'
import { getAdminLevels, resetAdminLevel, setAdminLevel, type Level } from '../api'
import { Msg, Seg, Skeleton } from '../../../ui/ui'
import type { CSSProperties } from 'react'
import { t } from '../../../lib/i18n'
import { useSaved } from '../../espace/settings'
import { AdminHead, Pill, errorText, toneColor, useAdmin, type Tone } from '../shared'

const LEVEL_TONE: Record<Level, Tone> = { critique: 'danger', important: 'warn', info: 'info' }
/** Canaux qu'ouvre chaque niveau par défaut (règle de l'API : Info sans e-mail). */
const LEVEL_CHANNELS: Record<Level, string> = {
  critique: 'Téléphone, navigateur et e-mail', important: 'Téléphone, navigateur et e-mail', info: 'Téléphone et navigateur, sans e-mail',
}

/** Canaux actifs par défaut pour ce type : pastilles allumées ou éteintes. */
function Channels({ x }: { x: AdminNotifType }) {
  const all: [string, boolean][] = [[t('Téléphone'), x.defaults.phone], [t('Navigateur'), x.defaults.web], [t('E-mail'), x.defaults.email]]
  return (
    <span className="adm-channels" aria-label={t('Canaux par défaut')}>
      {all.map(([l, on]) => <span key={l} className={on ? 'on' : 'off'}>{l}</span>)}
    </span>
  )
}

export default function AdminNotifications() {
  const run = useAdmin()
  const [data, setData] = useState<AdminLevels | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [only, setOnly] = useState(false)
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminLevels).then(setData).catch(e => setErr(errorText(e))) }, [run])
  const change = async (key: string, fn: () => Promise<AdminLevels>) => {
    setBusy(key); setErr('')
    try { setData(await run(fn)); ok() } catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const label = (lv: Level) => data?.levels.find(l => l.key === lv)?.label || lv
  const modified = (data?.types || []).filter(x => x.overridden).length
  const cats: { key: string; label: string; items: AdminNotifType[] }[] = []
  for (const x of data?.types || []) {
    if (only && !x.overridden) continue
    const c = cats.find(g => g.key === x.category)
    if (c) c.items.push(x); else cats.push({ key: x.category, label: x.category_label, items: [x] })
  }
  return (
    <>
      <AdminHead title={t('Niveaux des notifications')}>
        {t('Le niveau de chaque type fixe ses réglages par défaut pour tous les utilisateurs. Chacun garde le dernier mot dans ses réglages.')}
      </AdminHead>
      {data && (
        <div className="adm-levels">
          {data.levels.map(l => {
            const n = data.types.filter(x => x.level === l.key).length
            return (
              <div key={l.key} className="adm-level-card" style={{ '--tone': toneColor(LEVEL_TONE[l.key]) } as CSSProperties}>
                <span className="adm-level-name"><i aria-hidden="true" />{l.label}<b className="num">{n}</b></span>
                <span className="small muted">{t(LEVEL_CHANNELS[l.key])}</span>
              </div>
            )
          })}
        </div>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={320} />}
      {data && modified > 0 && (
        <div className="chips" role="group" aria-label={t('Filtrer')}>
          <button type="button" className="chip" aria-pressed={!only} onClick={() => setOnly(false)}>{t('Tous')} <span className="fchip-n">{data.types.length}</span></button>
          <button type="button" className="chip" aria-pressed={only} onClick={() => setOnly(true)}>{t('Modifiés')} <span className="fchip-n">{modified}</span></button>
        </div>
      )}
      {cats.map(c => (
        <section key={c.key} className="card card-flush adm-notif-cat" aria-labelledby={`cat-${c.key}`}>
          <h2 id={`cat-${c.key}`} className="adm-cat-head">{c.label}<span className="adm-count">{c.items.length}</span></h2>
          {c.items.map(x => (
            <div key={x.key} className={`adm-notif${x.overridden ? ' modified' : ''}`}>
              <div className="adm-notif-text">
                <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <span className="strong">{x.label}</span>
                  {x.overridden && <Pill tone="warn" title={t('niveau du catalogue : {level}', { level: label(x.default_level) })}>{t('Modifié')}</Pill>}
                </span>
                <span className="small muted">{x.description}</span>
                <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <Channels x={x} />
                  {x.always.length > 0 && <span className="tiny muted">{t('cloche et e-mail toujours actifs')}</span>}
                  {x.overridden && <span className="tiny muted">{t('niveau du catalogue : {level}', { level: label(x.default_level) })}</span>}
                </span>
              </div>
              <div className="adm-notif-pick">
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
