// Secrets du tiroir, utilisés par l'action « Appeler une URL » (signature, en-tête Authorization) : noms et dates
// seulement ; une valeur s'ajoute ou se remplace, elle n’est jamais réaffichée (docs/CM_CHAIN_HOOKS.md).
import { useId, useState, type FormEvent } from 'react'
import { deleteChainSecret, getChainSecrets, putChainSecret } from '../api'
import { SECRET_VALUE_MAX, secretNameError, secretValueError } from '../../../core/apps/chain/rules/chain-hooks.ts'
import { SENSITIVE_ATTRS } from '../../../lib/analytics'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import { fmtDayTime } from '../../../lib/format'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { removeSecret, sortSecrets, upsertSecret } from './hooks-logic'

const loadSecrets = () => getChainSecrets().then(sortSecrets)

function SecretForm({ busy, onSave }: { busy: boolean; onSave: (name: string, value: string) => Promise<boolean> }) {
  const id = useId()
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const [touched, setTouched] = useState(false)
  const [valueTouched, setValueTouched] = useState(false)
  const nameError = touched ? secretNameError(name) : null
  const valueError = valueTouched ? secretValueError(value) : null
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    setValueTouched(true)
    if (secretNameError(name) || secretValueError(value)) return
    onSave(name, value).then(ok => { if (ok) { setName(''); setValue(''); setTouched(false); setValueTouched(false) } })
  }
  return (
    <form className="col" style={{ gap: 8 }} onSubmit={submit}>
      <div className="field">
        <label htmlFor={`${id}-name`}>{t('Nom')}</label>
        <input id={`${id}-name`} className="input" type="text" autoComplete="off" spellCheck={false} maxLength={40}
               value={name} aria-invalid={!!nameError} aria-describedby={nameError ? `${id}-name-error` : undefined}
               onChange={e => setName(e.target.value)} onBlur={() => setTouched(true)} />
        {nameError && <span id={`${id}-name-error`} className="field-err">{t(nameError)}</span>}
      </div>
      <div className="field">
        <label htmlFor={`${id}-value`}>{t('Valeur')}</label>
        <input {...SENSITIVE_ATTRS} id={`${id}-value`} className={`input ${SENSITIVE_ATTRS.className}`} type="password"
               autoComplete="new-password" spellCheck={false} maxLength={SECRET_VALUE_MAX} value={value}
               aria-invalid={!!valueError} aria-describedby={valueError ? `${id}-value-error` : undefined}
               onChange={e => setValue(e.target.value)} onBlur={() => setValueTouched(true)} />
        {valueError && <span id={`${id}-value-error`} className="field-err">{t(valueError.text, valueError.params)}</span>}
        <span className="field-hint">{t('Un nom déjà pris remplace sa valeur.')}</span>
      </div>
      <div>
        <button type="submit" className="btn btn-sm btn-primary" disabled={busy || !name || !value}>{t('Enregistrer le secret')}</button>
      </div>
    </form>
  )
}

export default function SecretsPanel() {
  const { data, error, setData } = useLoad(loadSecrets)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const save = (name: string, value: string) => {
    setBusy(true)
    setErr('')
    return putChainSecret(name, value)
      .then(s => { setData(d => upsertSecret(d ?? [], s)); return true })
      .catch(e => { setErr(e?.message || t('Erreur')); return false })
      .finally(() => setBusy(false))
  }
  const remove = async (name: string) => {
    if (!await confirmDialog({ message: t('Supprimer le secret « {name} » ? Les étapes qui l’utilisent échoueront.', { name }), confirmLabel: t('Supprimer'), danger: true })) return
    setBusy(true)
    setErr('')
    deleteChainSecret(name)
      .then(() => setData(d => removeSecret(d ?? [], name)))
      .catch(e => setErr(e?.message || t('Erreur')))
      .finally(() => setBusy(false))
  }

  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="chain-secrets">
      <h2 id="chain-secrets" style={{ margin: 0, fontSize: 16 }}>{t('Secrets')}</h2>
      <span className="small muted">{t('Clés gardées chiffrées pour l’action « Appeler une URL ». Leur valeur n’est jamais réaffichée.')}</span>
      {error && <Msg kind="err">{error}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !error && <Skeleton h={40} />}
      {data && data.length === 0 && <span className="small muted">{t('Aucun secret pour l’instant.')}</span>}
      {data && data.length > 0 && (
        <ul className="list col" style={{ gap: 6 }}>
          {data.map(s => (
            <li key={s.name} className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
              <code className="grow" style={{ overflowWrap: 'anywhere', minWidth: 0 }}>{s.name}</code>
              <span className="tiny muted">{t('modifié {at}', { at: fmtDayTime(s.updated_at) })}</span>
              <button type="button" className="btn btn-sm btn-danger" disabled={busy} aria-label={t('Supprimer le secret « {name} »', { name: s.name })}
                      onClick={() => remove(s.name)}><Icon name="trash" size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      <SecretForm busy={busy} onSave={save} />
    </section>
  )
}
