// Clip Maker → Réglages, « Intelligence artificielle » : clé Anthropic et modèles de chaque tâche, montage par l'IA,
// réflexion ; dépenses de Claude (total, 30 derniers jours, par personne, par projet).
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Seg } from '../../../ui/ui'
import { errorText, useAdmin } from '../../espace/settings'
import { Pill } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import { fmtUsd } from '../../../core/apps/clip/jobs/clip.ts'
import { costRows } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { costUserLabel } from '../../../core/apps/clip/jobs/clip-access.ts'
import { modelShort } from '../../../core/apps/clip/jobs/clip-home.ts'
import * as api from '../api'
import type { Costs, Settings } from '../api'
import { CLIP_ROOT, SaveNote, SettingsCard, type Notice, type SectionProps } from './home-parts'
import { MODEL_TASKS } from './home-texts'
import { CostCard } from './parts'

export function KeySection({ s, save, note }: SectionProps) {
  const run = useAdmin()
  const [key, setKey] = useState('')
  const [testing, setTesting] = useState(false)
  const [test, setTest] = useState<Notice | null>(null)
  const check = async () => {
    setTesting(true); setTest(null)
    try {
      const r = await run(api.testKey)
      setTest(r.ok ? { kind: 'ok', text: t('Clé valide : {name} répond.', { name: r.name || r.model || 'Claude' }) } : { kind: 'err', text: r.error || t('Clé refusée.') })
    } catch (e) { setTest({ kind: 'err', text: errorText(e) }) } finally { setTesting(false) }
  }
  return (
    <SettingsCard id="key" title={t('Clé Anthropic et modèles')}
                  lead={t('Claude lit la transcription et choisit les meilleurs moments. La clé est chiffrée sur le serveur et ne ressort jamais.')}>
      {s.has_key && <span className="row" style={{ gap: 8 }}><Pill tone="ok" dot>{t('Clé enregistrée')}</Pill><code className="small">{s.key_hint}</code></span>}
      <label className="field" htmlFor="pc-key-input">{t('Clé Anthropic')}</label>
      <div className="pc-inline-form">
        <input id="pc-key-input" className="input" type="password" autoComplete="off" placeholder={s.has_key ? t('Remplacer la clé (sk-ant-…)') : 'sk-ant-…'}
               value={key} onChange={e => setKey(e.target.value)} />
        <button className="btn btn-primary" type="button" disabled={!key.trim()}
                onClick={async () => { if (await save({ anthropic_key: key.trim() }, 'key', t('Clé enregistrée.'))) setKey('') }}>{t('Enregistrer')}</button>
      </div>
      <SaveNote note={note('key')} />
      {s.has_key && (
        <div className="row" style={{ gap: 8 }}>
          <button className="btn" type="button" onClick={check} disabled={testing}>{testing ? t('Test…') : t('Tester la clé')}</button>
          <button className="btn btn-ghost btn-danger" type="button" onClick={() => save({ anthropic_key: '' }, 'key', t('Clé retirée.'))}>{t('Retirer')}</button>
        </div>
      )}
      <SaveNote note={test} />
      {MODEL_TASKS.map(m => (
        <label key={m.key} className="field">{t(m.label)} <span className="field-hint">{t(m.hint)}</span>
          <select className="select" value={s[m.key]} onChange={e => save({ [m.key]: e.target.value } as Partial<Settings>, m.key)}>
            {s.models.map(x => <option key={x} value={x}>{modelShort(x)}</option>)}
          </select>
          <SaveNote note={note(m.key)} />
        </label>
      ))}
      <span className="tiny muted">{t('Prix en dollars par million de jetons : entrée / sortie.')}</span>
      <label className="pc-switch-row">
        <input type="checkbox" role="switch" className="nt-switch" checked={s.montage_auto} onChange={e => save({ montage_auto: e.target.checked }, 'montage_auto')} />
        <span className="small"><b>{t('Montage par l’IA pour chaque moment')}</b><br /><span className="muted">{s.montage_auto
          ? t('Les moments arrivent déjà montés en calques, modifiables dans l’éditeur. Un appel par moment.')
          : t('Cadrage simple par défaut ; le bouton « Proposer un montage » de l’éditeur reste là.')}</span></span>
      </label>
      <SaveNote note={note('montage_auto')} />
      <div className="field">{t('Réflexion pour la sélection')}
        <Seg label={t('Effort de Claude')} value={s.effort} options={[['low', t('Rapide')], ['medium', t('Normale')], ['high', t('Poussée')]]}
             onChange={effort => save({ effort }, 'effort')} />
        <SaveNote note={note('effort')} />
      </div>
    </SettingsCard>
  )
}

/** Dépenses de Claude : total, par modèle, par outil, 30 derniers jours, par personne, et les projets qui ont coûté. */
export function CostsSection({ costs }: { costs: Costs | null }) {
  if (!costs) return <SettingsCard id="costs" title={t('Dépenses IA')}><span className="small muted">{t('Chargement…')}</span></SettingsCard>
  const c = costs
  const days = Object.entries(c.days).sort(([a], [b]) => a.localeCompare(b))
  const max = Math.max(0.000001, ...days.map(([, v]) => v))
  const calls = (n: number) => (n > 1 ? t('{n} appels', { n }) : t('1 appel'))
  return (
    <SettingsCard id="costs" title={t('Dépenses IA')}>
      {!c.total.calls ? <span className="small muted">{t('Aucun appel à Claude pour l’instant.')}</span> : (
        <>
          <CostCard costs={c.total} tools={c.tools} title="Total" />
          {days.length > 1 && (
            <figure className="col" style={{ gap: 4, margin: 0 }}>
              <div className="pc-days" role="img" aria-label={t('Dépenses des 30 derniers jours, {usd} au plus par jour', { usd: fmtUsd(max) })}>
                {days.map(([d, v]) => <span key={d} title={`${d} : ${fmtUsd(v)}`} style={{ height: `${Math.max(4, (v / max) * 100)}%` }} />)}
              </div>
              <figcaption className="pc-days-axis tiny muted">
                <span>{days[0][0]}</span><span>{t('{usd} au plus par jour', { usd: fmtUsd(max) })}</span><span>{days.at(-1)?.[0]}</span>
              </figcaption>
            </figure>
          )}
          {c.users.length > 0 && (
            <div className="col" style={{ gap: 6 }}>
              <span className="pc-label" id="pc-cost-users">{t('Par personne')}</span>
              <ul className="pc-cost-jobs" aria-labelledby="pc-cost-users">
                {c.users.map(u => {
                  const l = costUserLabel(u)
                  return (
                    <li key={u.user_id ?? 'aucune'}><span className="ellipsis">{'name' in l ? l.name : t(l.text, l.vars)}</span>
                      <span className="tiny muted">{calls(u.calls)}</span><b className="small">{fmtUsd(u.usd)}</b></li>
                  )
                })}
              </ul>
            </div>
          )}
          {c.jobs.length > 0 && (
            <div className="col" style={{ gap: 6 }}>
              <span className="pc-label" id="pc-cost-jobs">{t('Par projet')}</span>
              <ul className="pc-cost-jobs" aria-labelledby="pc-cost-jobs">
                {c.jobs.map(j => (
                  <li key={j.id}><Link to={`${CLIP_ROOT}/${j.id}`} className="ellipsis">{j.title || j.id}</Link>
                    <span className="tiny muted">{costRows(j).filter(r => r.kind === 'model').map(r => r.label).join(', ')}</span><b className="small">{fmtUsd(j.usd)}</b></li>
                ))}
              </ul>
            </div>
          )}
          <span className="tiny muted">{t('Estimation aux prix publics de l’API (entrée, sortie, cache) ; la facture Anthropic fait foi.')}</span>
        </>
      )}
    </SettingsCard>
  )
}
