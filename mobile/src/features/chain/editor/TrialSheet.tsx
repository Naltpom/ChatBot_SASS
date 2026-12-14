// Essai de la version enregistrée sur les 7 derniers jours : nombre de passages et exemples, sans aucun effet.
import { useState } from 'react'
import { trialChainRule } from '../../../lib/chain-api'
import { locale, t } from '../../../lib/i18n'
import { Button, Card, Msg, Sheet, Txt } from '../../../ui/kit'
import { jsonText } from '../../../core/apps/chain/rules/chain-form.ts'
import type { Rule, Trial } from '../../../core/apps/chain/rules/chain.ts'

const currentTrial = (rule: Rule | null) => (rule?.last_trial?.version === rule?.version ? rule?.last_trial ?? null : null)

export function TrialSheet({ rule, onClose, onTried }: {
  rule: Rule | null
  onClose: () => void
  onTried: (trial: Trial) => void
}) {
  const [trial, setTrial] = useState(() => currentTrial(rule))
  const [err, setErr] = useState('')
  const [shown, setShown] = useState(rule)
  if (shown !== rule) { setShown(rule); setTrial(currentTrial(rule)); setErr('') }
  const run = async () => {
    if (!rule) return
    try {
      const r = await trialChainRule(rule.id)
      setTrial(r)
      setErr('')
      onTried(r)
    } catch (e) { setErr((e as Error)?.message || t('Erreur')) }
  }
  return (
    <Sheet visible={!!rule} title={t('Tester sur 7 jours')} onClose={onClose}
      footer={<Button kind="primary" icon="refresh" title={trial ? t('Relancer l’essai') : t('Lancer l’essai')} onPress={run} />}>
      <Txt small muted>{t('Rejoue les 7 derniers jours sans rien publier, envoyer ni notifier.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {trial ? (
        <>
          <Txt bold>{t('Essai : {n} fois en 7 jours (version {v})', { n: trial.count, v: trial.version })}</Txt>
          <Txt size={12} muted>{new Date(trial.at).toLocaleString(locale())}</Txt>
          {trial.examples.length ? <Txt small bold>{t('Exemples')}</Txt> : null}
          {trial.examples.map((ex, i) => (
            <Card key={i}><Txt size={12} selectable numberOfLines={12}>{jsonText(ex)}</Txt></Card>
          ))}
        </>
      ) : null}
    </Sheet>
  )
}
