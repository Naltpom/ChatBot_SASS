// Retour de TikTok, Google ou Instagram après l'autorisation : échange du code côté serveur,
// puis retour à la page Comptes (ou au groupe de Partage d'où la connexion est partie : ?groupe=).
// Le code n'est jamais gardé dans l'adresse.
// Reconnexion en lot en cours (pages/reconnect-logic.ts) : le résultat est noté dans la file, puis retour à la page
// Comptes, qui enchaîne avec le compte suivant.
// Compte déjà connecté chez quelqu'un d'autre : refusé. La personne qui vient de s'y connecter chez la
// plateforme peut le DEMANDER à celle qui le gère (comme dans l'app) : elle accepte ou refuse sur sa page
// Comptes ; en cas de refus ou sans réponse, le support de Chapote tranche (routers/cm_account_requests.py).
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, exchangeOAuth, PLATFORM_LABEL, type Platform } from '../api'
import { requestAccount } from '../api/comptes'
import { takeGroupConnect } from '../components/groups-logic'
import { current, finished, recordFailure, recordReturn } from './reconnect-logic'
import { loadQueue, saveQueue } from './reconnect-store'
import { Loading, Msg } from '../components/ui'
import { useRole, useSession } from '../session'
import { t } from '../i18n'

export default function Callback({ platform }: { platform: Platform }) {
  const nav = useNavigate()
  const { setOrg, org, reloadGroups } = useSession()
  const { canAdmin } = useRole()
  const [err, setErr] = useState('')
  const [claim, setClaim] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [inQueue, setInQueue] = useState(false)
  const once = useRef(false)
  useEffect(() => {
    if (once.current) return
    once.current = true
    const p = new URLSearchParams(window.location.search)
    window.history.replaceState(null, '', window.location.pathname)
    const code = p.get('code'), state = p.get('state')
    const queue = loadQueue()
    setInQueue(queue != null && !finished(queue))
    const failed = () => { const q = loadQueue(); if (q && !finished(q)) saveQueue(recordFailure(q, Date.now())) }
    if (p.get('error') || !code || !state) {
      failed()
      setErr(p.get('error') === 'access_denied' || p.get('error_reason') === 'user_denied'
        ? t('Vous avez refusé l’accès : aucun compte n’a été connecté.')
        : t('Connexion {platform} interrompue ({reason}).', { platform: PLATFORM_LABEL[platform], reason: p.get('error_description') || p.get('error') || t('réponse incomplète') }))
      return
    }
    const group = takeGroupConnect()
    exchangeOAuth(platform, code, state)
      .then(async r => {
        setOrg(r.org_id); await reloadGroups()
        const q = group == null ? loadQueue() : null
        if (q && !finished(q)) {
          const expected = current(q)
          const next = recordReturn(q, platform, (r.account as { id?: number } | null)?.id, Date.now())
          saveQueue(next)
          nav('/comptes', { replace: true, state: { flash: next.note === 'other' && expected
            ? t('Compte {platform} connecté, mais ce n’est pas {name}.', { platform: PLATFORM_LABEL[platform], name: expected.name || PLATFORM_LABEL[expected.platform] })
            : t('Compte {platform} reconnecté.', { platform: PLATFORM_LABEL[platform] }) } })
          return
        }
        nav(group != null ? `/partage?groupe=${group}` : '/comptes', { replace: true, state: { flash: group != null
          ? t('Compte {platform} connecté et ajouté au groupe.', { platform: PLATFORM_LABEL[platform] })
          : t('Compte {platform} connecté.', { platform: PLATFORM_LABEL[platform] }) } })
      })
      .catch(e => {
        const ae = e as ApiError
        failed()
        setErr(ae.message)
        if (ae.data?.code === 'account_taken' && ae.data.claim_token) setClaim(ae.data.claim_token)
      })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async () => {
    if (!claim) return
    setBusy(true)
    try {
      const r = await requestAccount(claim, canAdmin ? org : null, note.trim())
      nav('/comptes', { replace: true, state: { flash: r.message } })
    } catch (e) { setErr((e as Error).message); setClaim(null) } finally { setBusy(false) }
  }

  return (
    <div className="col" style={{ maxWidth: 560, margin: '24px auto', width: '100%' }}>
      <h1>{t('Connexion {platform}', { platform: PLATFORM_LABEL[platform] })}</h1>
      {!err && <Loading label={t('Connexion du compte…')} />}
      {err && <Msg kind="err">{err}</Msg>}
      {claim && (
        <div className="card col" style={{ gap: 12 }}>
          <h2>{t('Ce compte est géré par quelqu’un d’autre')}</h2>
          <p className="small muted" style={{ margin: 0 }}>
            {t('Vous venez de vous connecter au compte {platform} lui-même : nous pouvons demander à la personne qui le gère dans Chapote de vous le céder. Il arrivera dans vos comptes avec ses publications à venir, seulement si elle accepte. En cas de refus ou sans réponse, vous pourrez faire une réclamation au support de Chapote.', { platform: PLATFORM_LABEL[platform] })}
          </p>
          <label className="field">{t('Un mot pour la personne (facultatif)')}
            <input className="input" value={note} onChange={e => setNote(e.target.value)} maxLength={500} placeholder={t('Ex. : je gère ce compte pour la marque depuis janvier')} />
          </label>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={ask}>{t('Envoyer la demande')}</button>
          <p className="tiny muted" style={{ margin: 0 }}>{t('Valable 15 minutes. Votre nom et votre e-mail seront montrés à la personne qui gère le compte.')}</p>
        </div>
      )}
      {err && <Link to="/comptes">{inQueue ? t('Continuer la reconnexion des comptes') : t('Retour aux comptes')}</Link>}
    </div>
  )
}
