// « Tester sur 7 jours » : rejoue la version enregistrée sans aucun effet ; nombre de passages et 10 exemples au plus.
import { useState } from 'react'
import { runTrial } from '../../api/chain'
import type { Trial } from '../../core/apps/chain/rules/chain.ts'
import { Msg } from '../../components/ui'
import { t } from '../../lib/i18n'
import { trialExamples } from './editor-logic'

export default function TrialPanel({ ruleId, last, dirty, onDone }: {
  ruleId: number | null; last: Trial | null; dirty: boolean; onDone: (trial: Trial) => void
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = () => {
    if (ruleId === null) return
    setBusy(true)
    setErr('')
    runTrial(ruleId).then(onDone).catch(e => setErr(e?.message || t('Erreur'))).finally(() => setBusy(false))
  }
  const examples = last ? trialExamples(last.examples) : []
  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="chain-trial">
      <h2 id="chain-trial" className="section-title">{t('Essai sur 7 jours')}</h2>
      <p className="small muted" style={{ margin: 0 }}>
        {t('Rejoue les 7 derniers jours sans rien publier ni prévenir personne.')}
      </p>
      {ruleId === null && <span className="small">{t('Enregistrez l’automatisation pour la tester.')}</span>}
      {ruleId !== null && dirty && <span className="small">{t('L’essai porte sur la version enregistrée : enregistrez d’abord vos changements.')}</span>}
      <div>
        <button type="button" className="btn btn-sm" disabled={ruleId === null || dirty || busy} onClick={run}>
          {busy ? t('Essai en cours…') : t('Tester sur 7 jours')}
        </button>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {last && (
        <div className="col" style={{ gap: 6 }}>
          <span className="strong">{t('Essai : {n} fois en 7 jours (version {v})', { n: last.count, v: last.version })}</span>
          {examples.length > 0 && (
            <ol className="small" style={{ margin: 0, paddingLeft: 20 }}>
              {examples.map((x, i) => <li key={i} style={{ wordBreak: 'break-word' }}><code>{x}</code></li>)}
            </ol>
          )}
        </div>
      )}
    </section>
  )
}
