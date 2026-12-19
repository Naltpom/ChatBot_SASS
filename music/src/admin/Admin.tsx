// Administration de music.chapote.fr (admins de music seulement : être admin de chapote.fr ou de cm ne donne rien
// ici). Un onglet par sujet, dans l'URL (/admin/:tab). Toute session non re-vérifiée (appareil de confiance) ouvre
// la fenêtre du second facteur au premier appel refusé, puis l'appel est refait.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { ApiError } from '../api'
import { useAuth } from '../auth'
import { useI18n } from '../i18n'
import { StepUpDialog } from '../components/StepUp'
import { Center } from '../components/ui'
import { adminBlock, securityUrl } from '../stepup-logic'
import { Ctx, type AdminCtx } from './shared'
import { adminText } from './text'
import Overview from './Overview'
import Sheets from './Sheets'
import Orders from './Orders'
import Prices from './Prices'
import Reviews from './Reviews'
import Links from './Links'
import Members from './Members'
import Beta from './Beta'
import Submissions from './Submissions'
import Reports from './social/Reports'
import Daily from './social/Daily'
import Checks from './social/Checks'
import Appeals from './social/Appeals'
import Health from './Health'

const TABS = { overview: Overview, sheets: Sheets, orders: Orders, prices: Prices, reviews: Reviews, links: Links,
  members: Members, beta: Beta, submissions: Submissions, daily: Daily, reports: Reports, checks: Checks, appeals: Appeals, health: Health } as const
type Tab = keyof typeof TABS
type Gate = { kind: 'auth' } | { kind: 'reserved' } | { kind: 'setup'; url: string }

export default function AdminPage() {
  const { lang } = useI18n()
  const t = adminText(lang)
  const { me, ready } = useAuth()
  const { tab: param = 'overview', memberId } = useParams()
  const tab = memberId ? 'members' : param
  const [gate, setGate] = useState<Gate | null>(null)
  const [verifying, setVerifying] = useState(false)
  const waiting = useRef<((ok: boolean) => void)[]>([])

  const nav = useRef<HTMLElement>(null)
  useEffect(() => { document.title = `${t.title} · Ghost Hands` }, [t])
  useEffect(() => {
    nav.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [tab, me])

  const settle = (ok: boolean) => {
    setVerifying(false)
    const w = waiting.current
    waiting.current = []
    w.forEach(r => r(ok))
  }

  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T> => {
    try {
      return await fn()
    } catch (e) {
      const ae = e as ApiError
      const block = adminBlock(ae)
      if (block === 'twofa_session_required') {
        setVerifying(true)
        if (await new Promise<boolean>(r => waiting.current.push(r))) return fn()
      } else if (block === 'twofa_setup_required') setGate({ kind: 'setup', url: securityUrl(ae.detail) })
      else if (ae?.status === 401) setGate({ kind: 'auth' })
      else if (ae?.status === 403) setGate({ kind: 'reserved' })
      throw e
    }
  }, [])

  const day = useCallback((iso: string | null | undefined) =>
    (iso ? new Date(iso).toLocaleDateString(lang, { day: 'numeric', month: 'short', year: 'numeric' }) : '—'), [lang])
  const ctx = useMemo<AdminCtx>(() => ({ t, run, day }), [t, run, day])

  if (!(tab in TABS)) return <Navigate to="/admin" replace />
  if (!ready) return <main className="admin" aria-busy="true" />
  if (!me || gate?.kind === 'auth') return (
    <Center><p>{t.signInFirst}</p><Link to={`/account?next=/admin/${memberId ? `members/${memberId}` : tab}`} className="btn small">{t.signIn}</Link></Center>
  )
  if (!me.is_superadmin || gate?.kind === 'reserved') return <Center><p>{t.reserved}</p><Link to="/">{t.backHome}</Link></Center>
  if (gate?.kind === 'setup') return (
    <Center><p>{t.setup2fa}</p><a href={gate.url}>{t.setup2faLink}</a><Link to="/">{t.backHome}</Link></Center>
  )

  const Body = TABS[tab as Tab]
  return (
    <Ctx.Provider value={ctx}>
      <main className="admin">
        <h1>{t.title}</h1>
        <nav ref={nav} className="chips adm-tabs" aria-label={t.title}>
          {(Object.keys(TABS) as Tab[]).map(k => (
            <Link key={k} to={k === 'overview' ? '/admin' : `/admin/${k}`} className="chip" aria-current={k === tab ? 'page' : undefined}>{t.tabs[k]}</Link>
          ))}
        </nav>
        <Body />
      </main>
      <StepUpDialog open={verifying} text={t.verifyText} onDone={() => settle(true)} onClose={() => settle(false)} />
    </Ctx.Provider>
  )
}
