// Connexion Instagram ou Threads refusée pendant la phase de test de l'app Meta : étapes pour accepter l'invitation
// de testeur, lien vers la page d'invitation, nouvel essai, et pseudo à envoyer aux admins quand Chapote ne le
// connaît pas (règles : core/apps/espace/accounts/meta-testers.ts).
import { useState } from 'react'
import { PLATFORM_LABEL } from '../../../lib/api'
import { reportTesterFailure } from './api'
import { cleanTesterUsername, TESTER_INVITE_URL, TESTER_USERNAME_MAX, type TesterPlatform } from '../../../core/apps/espace/accounts/meta-testers.ts'
import { t } from '../../../lib/i18n'
import { Msg } from '../../../ui/ui'

function Steps({ platform }: { platform: TesterPlatform }) {
  return platform === 'instagram' ? (
    <ol className="small" style={{ margin: 0, paddingInlineStart: 20 }}>
      <li>{t('Ouvrez la page « Applications et sites web » d’Instagram, connecté au compte à relier.')}</li>
      <li>{t('Onglet « Invitations de testeur » : touchez « Accepter » en face de Chapote Publisher.')}</li>
      <li>{t('Revenez ici et touchez « J’ai accepté, réessayer ». L’invitation peut mettre quelques minutes à apparaître.')}</li>
    </ol>
  ) : (
    <ol className="small" style={{ margin: 0, paddingInlineStart: 20 }}>
      <li>{t('Ouvrez les paramètres du compte Threads, connecté au profil à relier.')}</li>
      <li>{t('« Autorisations du site web » puis « Invitations » : acceptez celle de Chapote Publisher.')}</li>
      <li>{t('Revenez ici et touchez « J’ai accepté, réessayer ». L’invitation peut mettre quelques minutes à apparaître.')}</li>
    </ol>
  )
}

function UsernameForm({ platform }: { platform: TesterPlatform }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const [err, setErr] = useState('')
  const name = cleanTesterUsername(value)
  const send = async () => {
    if (!name) { setErr(t('Pseudo invalide : lettres, chiffres, points et tirets bas, 30 caractères au plus.')); return }
    setBusy(true); setErr('')
    try {
      await reportTesterFailure(platform, { username: name })
      setDone(t('Pseudo envoyé : l’équipe de Chapote vous invite comme testeur, puis vous pourrez accepter l’invitation.'))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  if (done) return <Msg kind="ok">{done}</Msg>
  return (
    <form className="col" style={{ gap: 8 }} onSubmit={e => { e.preventDefault(); send() }}>
      <label className="field">
        {platform === 'instagram' ? t('Votre pseudo Instagram (facultatif)') : t('Votre pseudo Threads (facultatif)')}
        <input className="input" value={value} onChange={e => setValue(e.target.value)} maxLength={TESTER_USERNAME_MAX + 1}
               autoComplete="username" autoCapitalize="none" spellCheck={false} placeholder="@pseudo" aria-invalid={err ? true : undefined} />
      </label>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Envoyé à l’équipe de Chapote pour qu’elle invite ce compte comme testeur.')}</p>
      {err && <Msg kind="err">{err}</Msg>}
      <button type="submit" className="btn" style={{ alignSelf: 'flex-start' }} disabled={busy || !value.trim()}>{t('Envoyer mon pseudo')}</button>
    </form>
  )
}

export function TesterHelp({ platform, askUsername, onRetry }: { platform: TesterPlatform; askUsername: boolean; onRetry: () => void }) {
  return (
    <div className="card col" style={{ gap: 12 }}>
      <h2>{t('Accepter l’invitation de testeur')}</h2>
      <p className="small muted" style={{ margin: 0 }}>
        {t('{platform} est en phase de test chez Meta : seuls les comptes invités comme testeurs, invitation acceptée, peuvent se connecter.', { platform: PLATFORM_LABEL[platform] })}
      </p>
      <Steps platform={platform} />
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <a className="btn btn-primary" href={TESTER_INVITE_URL[platform]} target="_blank" rel="noopener noreferrer">
          {t('Ouvrir la page d’invitation')}
        </a>
        <button type="button" className="btn" onClick={onRetry}>{t('J’ai accepté, réessayer')}</button>
      </div>
      {askUsername && <UsernameForm platform={platform} />}
    </div>
  )
}
