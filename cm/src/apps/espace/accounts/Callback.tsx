// Retour de TikTok, Google, Instagram, Threads ou Facebook après l'autorisation : échange du code côté serveur,
// puis retour à la page Comptes (ou au groupe de Partage d'où la connexion est partie : ?groupe=).
// Facebook : l'échange rend les Pages de la personne ; elle coche celles à connecter (FacebookPagePicker), et les
// Pages refusées sont montrées ici avant de continuer.
// Le code n'est jamais gardé dans l'adresse.
// Reconnexion en lot en cours (core/apps/espace/accounts/reconnect.ts) : le résultat est noté dans la file, puis retour à la page
// Comptes, qui enchaîne avec le compte suivant.
// Compte déjà connecté chez quelqu'un d'autre : refusé. La personne qui vient de s'y connecter chez la
// plateforme peut le DEMANDER à celle qui le gère (comme dans l'app) : elle accepte ou refuse sur sa page
// Comptes ; en cas de refus ou sans réponse, le support de Chapote tranche (cm/apps/espace/account_requests/router.py).
// Instagram ou Threads refusé par Meta pendant la phase de test : étapes pour accepter l'invitation de testeur, pseudo
// à envoyer aux admins (TesterHelp) ; une erreur rendue par Meta au retour leur est signalée.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, exchangeFacebook, exchangeOAuth, PLATFORM_LABEL, startOAuth, type FacebookPageChoice, type FacebookRefused, type Platform } from '../../../lib/api'
import { FacebookPagePicker, RefusedPages, type FacebookConnected } from './FacebookPagePicker'
import { returnedAccount } from './facebook-logic'
import { reportTesterFailure, requestAccount } from './api'
import { TesterHelp } from './TesterHelp'
import { askTesterUsername, callbackReport, isTesterPlatform, testerHelpFor, type ConnectFailure } from '../../../core/apps/espace/accounts/meta-testers.ts'
import { takeGroupConnect } from '../sharing'
import { current, finished, recordFailure, recordReturn } from '../../../core/apps/espace/accounts/reconnect.ts'
import { loadQueue, saveQueue } from './reconnect-store'
import { Loading, Msg } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { CM_PLATFORMS, platformDef } from '../../../platforms'

export default function Callback({ platform }: { platform: Platform }) {
  const nav = useNavigate()
  const { reloadGroups } = useSession()
  const [err, setErr] = useState(() => {
    const p = new URLSearchParams(window.location.search)
    if (!p.get('error') && p.get('code') && p.get('state')) return ''
    return p.get('error') === 'access_denied' || p.get('error_reason') === 'user_denied'
      ? t('Vous avez refusé l’accès : aucun compte n’a été connecté.')
      : t('Connexion {platform} interrompue ({reason}).', { platform: PLATFORM_LABEL[platform], reason: p.get('error_description') || p.get('error') || t('réponse incomplète') })
  })
  const [failure, setFailure] = useState<ConnectFailure>(() => {
    const p = new URLSearchParams(window.location.search)
    return { callbackError: p.get('error'), callbackErrorCode: p.get('error_code') }
  })
  const [claim, setClaim] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [inQueue] = useState(() => { const queue = loadQueue(); return queue != null && !finished(queue) })
  const [picker, setPicker] = useState<{ selection: string; pages: FacebookPageChoice[]; missing: string[] } | null>(null)
  const [refused, setRefused] = useState<{ list: FacebookRefused[]; to: string; flash: string } | null>(null)
  const group = useRef<number | null>(null)
  const once = useRef(false)
  const cm = CM_PLATFORMS[platform]

  // Compte(s) connecté(s) : file de reconnexion, groupe de Partage d'où l'on vient, ou page Comptes. Le compte est
  // dans le tiroir de son propriétaire (le mien, ou celui du propriétaire du groupe) : rien à choisir ici.
  const finish = async (accountId: number | null | undefined, count = 1, refusedList: FacebookRefused[] = []) => {
    await reloadGroups()
    const g = group.current
    const q = g == null ? loadQueue() : null
    let to: string, flash: string
    if (q && !finished(q)) {
      const expected = current(q)
      const next = recordReturn(q, platform, accountId, Date.now())
      saveQueue(next)
      to = '/comptes'
      flash = next.note === 'other' && expected
        ? t('Compte {platform} connecté, mais ce n’est pas {name}.', { platform: PLATFORM_LABEL[platform], name: expected.name || PLATFORM_LABEL[expected.platform] })
        : t('Compte {platform} reconnecté.', { platform: PLATFORM_LABEL[platform] })
    } else {
      to = g != null ? `/partage?groupe=${g}` : '/comptes'
      flash = cm.manyConnected && count > 1
        ? cm.manyConnected(count, g != null)
        : g != null
          ? t('Compte {platform} connecté et ajouté au groupe.', { platform: PLATFORM_LABEL[platform] })
          : t('Compte {platform} connecté.', { platform: PLATFORM_LABEL[platform] })
    }
    // Pages refusées : on les montre ici, la personne continue quand elle a lu.
    if (refusedList.length) { setPicker(null); setRefused({ list: refusedList, to, flash }); return }
    nav(to, { replace: true, state: { flash } })
  }
  const pagesConnected = (r: FacebookConnected) => {
    const q = loadQueue()
    const expected = group.current == null && q && !finished(q) ? current(q) : null
    finish(returnedAccount(r.accounts, expected), r.accounts.length, r.refused).catch(e => setErr((e as Error).message))
  }
  useEffect(() => {
    if (once.current) return
    once.current = true
    const p = new URLSearchParams(window.location.search)
    window.history.replaceState(null, '', window.location.pathname)
    const code = p.get('code'), state = p.get('state')
    const failed = () => { const q = loadQueue(); if (q && !finished(q)) saveQueue(recordFailure(q, Date.now())) }
    if (err || !code || !state) {
      failed()
      const report = callbackReport(platform, failure)
      if (report && isTesterPlatform(platform)) reportTesterFailure(platform, { error: report }).catch(() => {})
      return
    }
    group.current = takeGroupConnect()
    // Connexion par choix de Pages (Facebook) : l'échange rend les Pages à cocher.
    const exchange = platformDef(platform).pagePicker
      ? exchangeFacebook(code, state).then(r => setPicker({ selection: r.selection, pages: r.pages, missing: r.missing_scopes || [] }))
      : exchangeOAuth(platform, code, state).then(r => finish((r.account as { id?: number } | null)?.id))
    exchange
      .catch(e => {
        const ae = e as ApiError
        failed()
        setErr(ae.message)
        if (ae.data?.code === 'account_taken' && ae.data.claim_token) setClaim(ae.data.claim_token)
        if (ae.data?.code) setFailure({ apiCode: ae.data.code, usernameKnown: ae.data.username_known === true })
      })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- échange du code une seule fois au montage, l'adresse est vidée aussitôt ; platform, err, failure et finish sont lus à ce moment

  const tester = testerHelpFor(platform, failure)
  const retry = async () => {
    try { window.location.assign((await startOAuth(platform, null)).authorize_url) } catch (e) { setErr((e as Error).message) }
  }

  const ask = async () => {
    if (!claim) return
    setBusy(true)
    try {
      const r = await requestAccount(claim, null, note.trim())   // le compte demandé arrive avec mes comptes
      nav('/comptes', { replace: true, state: { flash: r.message } })
    } catch (e) { setErr((e as Error).message); setClaim(null) } finally { setBusy(false) }
  }

  return (
    <div className="col" style={{ maxWidth: 560, margin: '24px auto', width: '100%' }}>
      <h1>{cm.connectTitle?.() ?? t('Connexion {platform}', { platform: PLATFORM_LABEL[platform] })}</h1>
      {!err && !picker && !refused && <Loading label={t('Connexion du compte…')} />}
      {!err && picker && <FacebookPagePicker selection={picker.selection} pages={picker.pages} missingScopes={picker.missing} onDone={pagesConnected} />}
      {refused && (
        <>
          <Msg kind="ok">{refused.flash}</Msg>
          <RefusedPages refused={refused.list} />
          <button type="button" className="btn btn-primary" style={{ alignSelf: 'flex-start' }}
                  onClick={() => nav(refused.to, { replace: true, state: { flash: refused.flash } })}>{t('Continuer')}</button>
        </>
      )}
      {err && !tester && <Msg kind="err">{err}</Msg>}
      {err && tester && <TesterHelp platform={tester} askUsername={askTesterUsername(tester, failure)} onRetry={retry} />}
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
