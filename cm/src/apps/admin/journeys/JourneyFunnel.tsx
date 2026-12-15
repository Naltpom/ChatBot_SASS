// Bêta et lancement (/admin/beta) : l'entonnoir de chaque parcours d'inscription caché (cm/src/lib/journeys.ts), mesuré
// par l'API (cm_journey_milestones, aucun outil tiers). Un visiteur compte une fois par étape ; « Temps écoulé » :
// comptes provisoires effacés faute de finalisation ; « Me prévenir » : intéressés par la future offre au Go (parcours
// « discussion »).
import { useEffect, useState } from 'react'
import { getJourneyFunnel, type JourneyFunnel as Data } from '../api'
import { Msg, Seg, Skeleton } from '../../../ui/ui'
import { fmtSize } from '../../../lib/format'
import { JOURNEY_PATHS, type Journey } from '../../../lib/journeys'
import { t } from '../../../lib/i18n'
import '../../../ui/journeys.css'

const NAME: Record<Journey, string> = { classique: 'Classique', planifier: 'Planifier d’abord', discussion: 'Discussion guidée' }
const STEP: Record<string, string> = {
  started: 'Parcours ouvert', account_created: 'Compte créé', account_connected: 'Compte connecté',
  post_scheduled: 'Publication programmée', drive_connected: 'Drive connecté', first_published: 'Première publication partie',
  test_published: 'Publication de test envoyée', comment_seen: 'Commentaire vu',
}

export default function JourneyFunnel() {
  const [days, setDays] = useState<number>(0)
  const [data, setData] = useState<Data | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getJourneyFunnel(days || undefined).then(d => { setData(d); setErr('') }).catch(e => setErr((e as Error).message)) }, [days])
  return (
    <div className="card col" style={{ gap: 14 }}>
      <div className="row between" style={{ gap: 10 }}>
        <h2 style={{ fontSize: 17, margin: 0 }}>{t('Parcours d’inscription')}</h2>
        <Seg<number> label={t('Période')} value={days} onChange={setDays} options={[[0, t('Depuis le début')], [30, t('30 jours')], [7, t('7 jours')]]} />
      </div>
      <p className="muted small" style={{ margin: 0 }}>{t('Adresses cachées (à envoyer vous-même), accès bêta direct. Chaque visiteur compte une fois par étape.')}</p>
      {err && <Msg kind="err">{err}</Msg>}
      {!data ? <Skeleton h={120} n={3} /> : (
        <div className="pc-funnels">
          {data.journeys.map(j => {
            const first = j.steps[0]?.count || 0
            return (
              <section key={j.journey} className="col" style={{ gap: 8 }} aria-label={t(NAME[j.journey])}>
                <div className="col" style={{ gap: 2 }}>
                  <strong>{t(NAME[j.journey])}</strong>
                  <span className="tiny muted">{JOURNEY_PATHS[j.journey]}</span>
                </div>
                {j.steps.map(s => (
                  <div key={s.step} className="row-nw" style={{ gap: 10 }}>
                    <span className="small" style={{ flex: '0 1 170px', minWidth: 0 }}>{t(STEP[s.step] || s.step)}</span>
                    <span style={{ flex: 1, height: 10, borderRadius: 99, background: 'var(--surface-2)', overflow: 'hidden' }}>
                      <span style={{ display: 'block', height: '100%', width: `${first ? (s.count / first) * 100 : 0}%`, background: 'var(--primary)', borderRadius: 99 }} />
                    </span>
                    <span className="small strong" style={{ width: 64, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                      {s.count}{first && s.step !== 'started' ? <span className="muted" style={{ fontWeight: 400 }}> · {Math.round((s.count / first) * 100)} %</span> : null}
                    </span>
                  </div>
                ))}
                <span className="small muted">
                  {t('{n} comptes créés', { n: j.accounts })}{j.in_progress ? ` · ${t('{n} en cours', { n: j.in_progress })}` : ''}{j.expired ? ` · ${t('{n} temps écoulé', { n: j.expired })}` : ''}{j.plan_notify ? ` · ${t('« Me prévenir » : {n}', { n: j.plan_notify })}` : ''}
                </span>
              </section>
            )
          })}
        </div>
      )}
      {data && <p className="tiny muted" style={{ margin: 0 }}>{t('Zone temporaire des vidéos : {used} utilisés sur {total}.', { used: fmtSize(data.temp.used_bytes), total: fmtSize(data.temp.pool_bytes) })}</p>}
    </div>
  )
}
