// Statistiques de la liste d'attente (BetaAdmin.tsx) : petites tuiles de chiffres, puis cartes Lancement (ouverture,
// maintenance, accès direct, e-mail d'ouverture, lien du test Android), étapes du questionnaire, prix, temps de
// réponse, et parcours d'inscription en pleine largeur. Les interrupteurs eux-mêmes sont dans le .env de l'API
// (CM_APP_AVAILABLE…) : la carte les dit en clair, les noms des variables restent sous « Réglages serveur ».
import type { ReactNode } from 'react'
import type { BetaAdmin as Data } from '../api'
import { JourneyFunnel } from '../journeys'
import { Bar } from './BetaAdminList'
import { LAST, PRICE, SCREENS, STEPS, dateLabel, secs, stepPct } from './beta-admin-logic'
import { Skeleton } from '../../../ui/ui'
import { getLang, t } from '../../../lib/i18n'

type Stats = Data['stats']

/** Petite tuile de chiffre. */
function Tile({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return <div className="adm-wl-tile"><span className="adm-wl-tile-label">{label}</span><b>{value}</b>{sub && <span className="adm-wl-tile-sub">{sub}</span>}</div>
}

/** Ligne d'une liste à barres : libellé, barre, valeur. */
function BarRow({ label, pct, done, children }: { label: ReactNode; pct: number; done?: boolean; children: ReactNode }) {
  return <li className="adm-wl-barrow"><span>{label}</span><Bar pct={pct} done={done} /><span className="adm-wl-barval">{children}</span></li>
}

/** Ligne d'état de la carte « Lancement » : pastille, libellé, valeur, précision. */
function Fact({ label, value, sub, dot }: { label: string; value: ReactNode; sub?: ReactNode; dot?: 'ok' | 'warn' | 'danger' | 'muted' }) {
  return (
    <div className="adm-wl-fact">
      <dt>{dot && <i className={`adm-dot adm-wl-dot-${dot}`} aria-hidden="true" />}{label}</dt>
      <dd className="adm-wl-fact-value">{value}</dd>
      {sub && <dd className="adm-wl-fact-sub">{sub}</dd>}
    </div>
  )
}

function Tiles({ s }: { s: Stats }) {
  return (
    <div className="adm-wl-tiles">
      <Tile label={t('Inscrits sur la liste')} value={s.total} sub={s.finished != null && t('{n} questionnaires finalisés', { n: s.finished })} />
      {/* s.android : volontaires (accès bêta ou non) ; s.android_beta : ceux de « Adresses Google Play » à inviter. */}
      <Tile label={t('Volontaires pour l’app Android')} value={s.android} sub={t('{n} à inviter (12 minimum pour Google Play)', { n: s.android_beta ?? 0 })} />
      {s.ios != null && <Tile label={t('Volontaires pour l’app iPhone')} value={s.ios} />}
      <Tile label={t('Accès bêta donnés')} value={s.beta} />
      <Tile label={t('À prévenir à l’ouverture')} value={s.to_notify} />
      {s.unconfirmed != null && <Tile label={t('Adresses e-mail non confirmées')} value={s.unconfirmed} sub={t('Comptées à part des autres chiffres')} />}
      {s.suspect != null && <Tile label={t('Suspects')} value={s.suspect} sub={t('Admin ou score ≥ 4')} />}
    </div>
  )
}

function LaunchCard({ data, notifying, onNotify }: { data: Data | null; notifying: boolean; onNotify: () => void }) {
  const day = (iso: string | null) => dateLabel(iso, getLang())
  return (
    <section className="card adm-wl-panel adm-wl-launch" aria-labelledby="wl-launch">
      <h2 id="wl-launch" className="adm-side-title">{t('Lancement')}</h2>
      {data && (
        <dl className="adm-wl-facts">
          <Fact dot={data.available ? 'ok' : 'warn'} label={t('Ouverture au public')} value={data.available ? t('Ouverte') : t('Fermée (bêta privée)')}
                sub={!data.available && data.opens_at && t('prévue le {d}', { d: day(data.opens_at) })} />
          <Fact dot={data.maintenance ? 'danger' : 'ok'} label={t('Maintenance')} value={data.maintenance ? t('En cours') : t('Non')}
                sub={data.maintenance && data.maintenance_end && t('fin prévue le {d}', { d: day(data.maintenance_end) })} />
          <Fact dot="muted" label={t('Accès direct, sans liste d’attente')} value={t('Administration et adresses autorisées')} />
        </dl>
      )}
      <button type="button" className="btn btn-sm btn-primary adm-wl-notify" onClick={onNotify}
              disabled={!data?.available || !data.stats.to_notify || notifying}
              title={!data?.available ? t('Ouvrez d’abord au public (réglage serveur).') : undefined}>
        {t('Prévenir l’ouverture ({n})', { n: data?.stats.to_notify ?? 0 })}
      </button>
      <p className="tiny muted adm-wl-link">
        {data?.play_test_url
          ? <>{t('Lien du test Android envoyé aux testeurs :')} <a href={data.play_test_url} target="_blank" rel="noopener">{data.play_test_url}</a></>
          : t('Pas encore de lien de test Android (réglage serveur) : les testeurs reçoivent l’e-mail sans lien.')}
      </p>
      <details className="tiny muted adm-wl-dev">
        <summary>{t('Réglages serveur, pour le développeur')}</summary>
        {t('Fichier .env de l’API : CM_APP_AVAILABLE (ouverture), CM_APP_MAINTENANCE et CM_APP_MAINTENANCE_FIN (maintenance), CM_ACCESS_EMAILS (accès direct), CM_PLAY_TEST_URL (lien du test Android), puis redémarrer l’API.')}
      </details>
    </section>
  )
}

function StepsCard({ steps }: { steps: number[] }) {
  const max = Math.max(...steps)
  return (
    <section className="card adm-wl-panel adm-wl-steps" aria-labelledby="wl-steps">
      <h2 id="wl-steps" className="adm-side-title">{t('Où en sont les inscrits dans le questionnaire')}</h2>
      <p className="tiny muted">{t('Dernière étape franchie par chaque personne. Sans finalisation, une relance part une semaine après l’inscription.')}</p>
      <ul className="adm-wl-bars">
        {steps.map((n, i) => (
          <BarRow key={i} pct={max ? (n / max) * 100 : 0} done={i === LAST}
                  label={<><b>{i}</b> · {t(STEPS[i])} <span className="muted">({stepPct(i)} %)</span></>}><b>{n}</b></BarRow>
        ))}
      </ul>
    </section>
  )
}

function PricesCard({ prices }: { prices: Stats['prices'] }) {
  const max = Math.max(...Object.values(prices))
  return (
    <section className="card adm-wl-panel adm-wl-prices" aria-labelledby="wl-prices">
      <h2 id="wl-prices" className="adm-side-title">{t('Prix prêt à payer par mois')}</h2>
      <ul className="adm-wl-bars">
        {(Object.entries(prices) as [string, number][]).map(([k, n]) => (
          <BarRow key={k} label={t(PRICE[k])} pct={max ? (n / max) * 100 : 0}><b>{n}</b></BarRow>
        ))}
      </ul>
    </section>
  )
}

function TimingCard({ tm }: { tm: NonNullable<Stats['timing']> }) {
  const rows = SCREENS.map(([k, l]) => [l, tm.steps[k]] as const)
  const max = Math.max(1, ...rows.map(([, v]) => v?.median_ms || 0))
  return (
    <section className="card adm-wl-panel adm-wl-timing" aria-labelledby="wl-timing">
      <h2 id="wl-timing" className="adm-side-title">{t('Temps de réponse')}</h2>
      <p className="tiny muted">{t('Médiane par question, et avant le premier geste (hésitation). Une question qui fait traîner ou hésiter mérite d’être raccourcie.')}</p>
      <ul className="adm-wl-bars">
        {rows.map(([l, v]) => (
          <BarRow key={l} label={t(l)} pct={((v?.median_ms || 0) / max) * 100}>
            <b>{secs(v?.median_ms)}</b>{v?.first_ms != null && <span className="tiny muted"> · {t('hésitation {s}', { s: secs(v.first_ms) })}</span>}
          </BarRow>
        ))}
      </ul>
      <p className="small">
        <span className="strong">{t('Questionnaire complet (médiane)')}</span> {secs(tm.total_median_ms)} <span className="muted">({tm.finished})</span>
        {tm.backs_avg != null && <> · <span className="strong">{t('Retours en arrière (moyenne)')}</span> {tm.backs_avg}</>}
      </p>
    </section>
  )
}

export default function BetaAdminStats({ data, notifying, onNotify }: { data: Data | null; notifying: boolean; onNotify: () => void }) {
  const s = data?.stats
  return (
    <section className="col adm-wl-stats" aria-label={t('Statistiques')}>
      {s ? <Tiles s={s} /> : <Skeleton h={72} n={4} />}
      <div className="adm-wl-cardgrid">
        <LaunchCard data={data} notifying={notifying} onNotify={onNotify} />
        {s?.steps && s.total > 0 && <StepsCard steps={s.steps} />}
        {s && Object.values(s.prices).some(Boolean) && <PricesCard prices={s.prices} />}
        {s?.timing && SCREENS.some(([k]) => s.timing?.steps[k]?.n) && <TimingCard tm={s.timing} />}
      </div>
      <JourneyFunnel />
    </section>
  )
}
