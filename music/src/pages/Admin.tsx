// Administration de la boutique : les membres de music.chapote.fr (une adhésion par site : être admin de chapote.fr
// ou de cm ne donne rien ici ; le propriétaire de la plateforme est admin partout, sans action possible sur sa ligne).
// Re-vérification d'un admin sur un appareil de confiance : même fenêtre que les fiches privées (StepUp).
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getAdminMembers, putAdminMember, type AdminMember } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { useMoney } from '../money'
import { StepUpDialog } from '../components/StepUp'
import { Center, Modal } from '../components/ui'
import { adminBlock, securityUrl } from '../stepup-logic'

type Change = { id: number; body: { status?: 'active' | 'blocked'; role?: 'member' | 'admin' } }
type PageError = 'auth' | 'reserved' | 'verify' | 'setup' | 'net'

function MemberAvatar({ m }: { m: AdminMember }) {
  const [ok, setOk] = useState(true)
  const label = (m.name || m.nickname || m.email || '?').slice(0, 1).toUpperCase()
  return m.avatar_url && ok
    ? <img className="adm-avatar" src={m.avatar_url} alt="" loading="lazy" onError={() => setOk(false)} />
    : <span className="adm-avatar" aria-hidden="true">{label}</span>
}

export default function AdminPage() {
  const { t, lang } = useI18n()
  const { eur } = useMoney()
  const { me, ready } = useAuth()
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const [onlyAdmins, setOnlyAdmins] = useState(false)
  const [data, setData] = useState<{ total: number; items: AdminMember[] } | null>(null)
  const [error, setError] = useState<PageError | null>(null)
  const [setupUrl, setSetupUrl] = useState('')
  const [reload, setReload] = useState(0)
  const [verifying, setVerifying] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [rowMsg, setRowMsg] = useState<{ id: number; text: string } | null>(null)
  const [confirmBlock, setConfirmBlock] = useState<AdminMember | null>(null)
  // modification interrompue par la re-vérification : refaite une fois la session vérifiée
  const pending = useRef<Change | null>(null)

  useEffect(() => { document.title = `${t.adminTitle} · Ghost Hands` }, [t])
  // recherche : petite pause après la frappe
  useEffect(() => {
    const id = setTimeout(() => setQuery(q.trim()), 300)
    return () => clearTimeout(id)
  }, [q])

  const fail = (e: unknown): boolean => {
    const ae = e as ApiError
    const block = adminBlock(ae)
    if (block === 'twofa_session_required') { setVerifying(true); return true }
    if (block === 'twofa_setup_required') { setSetupUrl(securityUrl(ae.detail)); setError('setup'); return true }
    if (ae?.status === 401) { setError('auth'); return true }
    if (ae?.status === 403) { setError('reserved'); return true }
    return false
  }

  useEffect(() => {
    if (!ready || !me?.is_superadmin) return
    let alive = true
    getAdminMembers({ q: query || undefined, role: onlyAdmins ? 'admin' : undefined }).then(d => {
      if (!alive) return
      setData(d); setError(null)
    }).catch(e => {
      if (!alive) return
      if ((e as ApiError).code === 'twofa_session_required') setError('verify')
      if (!fail(e)) setError('net')
    })
    return () => { alive = false }
  }, [ready, me, query, onlyAdmins, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  const apply = async (c: Change) => {
    setBusyId(c.id); setRowMsg(null)
    try {
      const m = await putAdminMember(c.id, c.body)
      setData(d => (d ? { ...d, items: d.items.map(x => (x.id === m.id ? m : x)) } : d))
    } catch (e) {
      const ae = e as ApiError
      if (adminBlock(ae) === 'twofa_session_required') { pending.current = c; setVerifying(true) }
      else if (ae.status === 409) setRowMsg({ id: c.id, text: ae.message || t.errGeneric })
      else if (!fail(e)) setRowMsg({ id: c.id, text: ae.status === 0 ? t.errNetwork : (ae.message || t.errGeneric) })
    } finally { setBusyId(null) }
  }

  const verified = () => {
    setVerifying(false)
    const c = pending.current
    pending.current = null
    if (error === 'verify' || !data) { setError(null); setReload(n => n + 1) }
    if (c) apply(c)
  }
  const stepUpDialog = (
    <StepUpDialog open={verifying} text={t.adminVerifyText} onDone={verified}
                  onClose={() => { setVerifying(false); pending.current = null; if (!data) setError('verify') }} />
  )

  if (!ready) return <Center>{t.loading}</Center>
  if (!me || error === 'auth') return (
    <Center><p>{t.adminSignIn}</p><Link to="/account?next=/admin" className="btn small">{t.signIn}</Link></Center>
  )
  if (!me.is_superadmin || error === 'reserved') return (
    <Center><p>{t.adminReserved}</p><Link to="/">{t.backHome}</Link></Center>
  )
  if (error === 'setup') return (
    <Center><p>{t.adminSetup2fa}</p><a href={setupUrl}>{t.setup2faLink}</a><Link to="/">{t.backHome}</Link></Center>
  )
  if (error === 'verify' && !data) return (
    <Center>
      <p>{t.adminVerifyText}</p>
      <button type="button" className="btn" onClick={() => setVerifying(true)}>{t.stepUpTitle}</button>
      {stepUpDialog}
    </Center>
  )

  const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(lang, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  const items = data?.items || []
  return (
    <main className="admin">
      <h1>{t.adminTitle}</h1>
      <p className="muted">{t.adminSub}</p>
      <div className="adm-tools">
        <input className="search" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t.adminSearch} aria-label={t.adminSearch} />
        <div className="chips" role="group">
          <button type="button" className="chip" aria-pressed={!onlyAdmins} onClick={() => setOnlyAdmins(false)}>{t.adminAll}</button>
          <button type="button" className="chip" aria-pressed={onlyAdmins} onClick={() => setOnlyAdmins(true)}>{t.adminOnlyAdmins}</button>
        </div>
      </div>
      {error === 'net' && <div className="msg err" role="alert">{t.errNetwork}{' '}
        <button type="button" className="linkish" onClick={() => setReload(n => n + 1)}>{t.adminRetry}</button></div>}
      {!data ? (error ? null : <Center>{t.loading}</Center>) : (
        <>
          <p className="adm-count">{t.adminCount(data.total)}{data.total > items.length ? ` · ${t.adminLimit(items.length)}` : ''}</p>
          {items.length === 0 ? <p className="empty">{t.adminEmpty}</p> : (
            <ul className="adm-list">
              {items.map(m => {
                const self = m.id === me.id
                const busy = busyId === m.id
                return (
                  <li key={m.id} className={`adm-row${m.status === 'blocked' ? ' blocked' : ''}`}>
                    <div className="adm-who">
                      <MemberAvatar m={m} />
                      <div>
                        <b>{m.name || m.email}</b>
                        {m.nickname && <small> @{m.nickname.replace(/^@/, '')}</small>}
                        <small className="adm-mail">{m.email}</small>
                      </div>
                    </div>
                    <div className="adm-tags">
                      {m.owner ? <span className="adm-tag owner">{t.adminOwner}</span>
                        : <span className={`adm-tag${m.role === 'admin' ? ' admin' : ''}`}>{m.role === 'admin' ? t.adminRole : t.adminMember}</span>}
                      <span className={`adm-tag${m.status === 'blocked' ? ' danger' : ' ok'}`}>{m.status === 'blocked' ? t.adminBlocked : t.adminActive}</span>
                      {self && <span className="adm-tag">{t.adminYou}</span>}
                    </div>
                    <div className="adm-facts">
                      <span>{t.adminOrders(m.orders)} · {eur(m.spent_cents)}</span>
                      <span>{t.adminSignup(m.signup_app || '—', day(m.created_at))}</span>
                      <span>{m.last_login ? t.adminLastLogin(day(m.last_login)) : t.adminNever}</span>
                    </div>
                    {!m.owner && !self && (
                      <div className="adm-actions">
                        <button type="button" className="btn ghost small" disabled={busy}
                                onClick={() => apply({ id: m.id, body: { role: m.role === 'admin' ? 'member' : 'admin' } })}>
                          {m.role === 'admin' ? t.adminRemoveAdmin : t.adminMakeAdmin}</button>
                        {m.status === 'blocked'
                          ? <button type="button" className="btn ghost small" disabled={busy}
                                    onClick={() => apply({ id: m.id, body: { status: 'active' } })}>{t.adminUnblock}</button>
                          : <button type="button" className="btn ghost small danger" disabled={busy}
                                    onClick={() => setConfirmBlock(m)}>{t.adminBlock}</button>}
                      </div>
                    )}
                    {rowMsg?.id === m.id && <div className="msg err" role="alert">{rowMsg.text}</div>}
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}
      <Modal open={!!confirmBlock} title={t.adminBlockTitle} onClose={() => setConfirmBlock(null)}>
        {confirmBlock && <p>{t.adminBlockText(confirmBlock.name || confirmBlock.email)}</p>}
        <div className="actions">
          <button type="button" className="btn block danger" onClick={() => {
            const m = confirmBlock
            setConfirmBlock(null)
            if (m) apply({ id: m.id, body: { status: 'blocked' } })
          }}>{t.adminBlockYes}</button>
          <button type="button" className="btn ghost block" onClick={() => setConfirmBlock(null)}>{t.adminCancel}</button>
        </div>
      </Modal>
      {stepUpDialog}
    </main>
  )
}
