// Liste d'attente (réservée au superadmin, onglet « Liste d'attente » de /admin/utilisateurs ; `embedded` : sans son
// en-tête), en deux vues gardées dans l'adresse (`?vue=stats`). « Inscrits » : exports, filtres, recherche, puis la
// liste en pleine largeur : cartes compactes sur téléphone, tableau dès que la zone est assez large, chaque personne
// dépliable pour son détail (message, pseudos, apps, relevé anti-fraude, « Marquer suspect », « Retirer » : compte et
// place supprimés sans e-mail). « Statistiques » : chiffres, lancement (ouverture, maintenance, e-mail d'ouverture,
// lien du test Android), étapes et temps du questionnaire, prix, parcours d'inscription. Les interrupteurs eux-mêmes
// sont dans le .env de l'API (CM_APP_AVAILABLE…) : la page les dit en clair, les noms des variables restent sous
// « Réglages serveur ». Pays et ville viennent de DB-IP Lite (CC BY 4.0) : attribution sous la liste.
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  ApiError, PLATFORM_LABEL, getBetaAdmin, notifyOpening, removeBetaUser, setBetaAccess, setBetaSuspect, type BetaAdmin as Data,
  type BetaNet, type BetaRisk, type BetaRow,
} from '../api'
import { PlatformLogo } from '../components/PlatformLogo'
import { waitlistFirstName } from '../waitlist-logic'
import JourneyFunnel from './JourneyFunnel'
import {
  authMethodBadge, captchaLabel, confirmationBadge, deviceLabel, filterCounts, originLabel, placeLabel, riskBadge,
  riskMethodLabel, removeRefusal, riskReasons, rowNetworks, rowStep, toggleId, withoutRow, withRisk, type Shown,
  type WaitlistFilter,
} from './beta-admin-logic'
import { Empty, Icon, Msg, Seg, Skeleton } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { useSession } from '../session'
import { getLang, t } from '../i18n'
import '../launch.css'

type View = 'list' | 'stats'
const FILTERS: [WaitlistFilter, string][] = [['', 'Tous'], ['waiting', 'En attente'], ['android', 'Android'], ['beta', 'Bêta'], ['suspect', 'Suspects']]
const ACCOUNTS: Record<string, string> = { '1': '1 compte', '2-5': '2 à 5 comptes', '6-20': '6 à 20 comptes', '20+': 'Plus de 20 comptes' }
const PRICE: Record<string, string> = { gratuit: 'Gratuit seulement', '0-5': 'Moins de 5 €', '5-10': '5 à 10 €', '10-20': '10 à 20 €', '20-50': '20 à 50 €', '50+': 'Plus de 50 €', nsp: 'Prix : ne sait pas' }
const ROLE: Record<string, string> = { cm: 'Community manager', createur: 'Créateur ou créatrice', agence: 'Agence', marque: 'Marque', autre: 'Autre' }
// Étapes du questionnaire de la liste d'attente (pages/waitlist-wizard.ts, cm_waitlist.step) : dernière franchie.
const STEPS = ['Compte créé', 'Bienvenue', 'Profil', 'Nombre de comptes', 'Réseaux', 'Budget', 'Tests des apps', 'Finalisé']
const LAST = STEPS.length - 1
// Écrans du questionnaire (waitlist-wizard.ts) et leur nom dans la carte « Temps de réponse ».
const SCREENS: [string, string][] = [['intro', 'Accueil'], ['role', 'Profil'], ['accounts', 'Nombre de comptes'], ['networks', 'Réseaux'],
  ['price', 'Budget'], ['tests', 'Tests des apps'], ['message', 'Message']]
const secs = (ms: number | null | undefined) => ms == null ? '—' : ms < 60_000 ? `${Math.round(ms / 1000)} s` : `${Math.floor(ms / 60_000)} min ${String(Math.round((ms % 60_000) / 1000)).padStart(2, '0')}`
const stepPct = (n: number) => Math.round((Math.min(LAST, Math.max(0, n)) / LAST) * 100)
// Réseaux du formulaire de la bêta (contrat de l'API waitlist, BetaNetwork) et non plateformes connectées : ils ne
// suivent pas le registre. Les pseudos y sont saisis tels quels (YouTube : @chaîne ou lien complet ; Facebook : nom ou
// lien de Page), d'où ce lien à part plutôt que profileUrl du registre (qui encode un compte connecté).
const netUrl = (p: string, h: string) => p === 'instagram' ? `https://www.instagram.com/${h}/` : p === 'tiktok' ? `https://www.tiktok.com/@${h}`
  : p === 'threads' ? `https://www.threads.com/@${h}`
  : h.startsWith('http') ? h : /^(www\.|m\.|web\.|facebook\.|youtube\.)/.test(h) ? `https://${h}`
  : p === 'facebook' ? `https://www.facebook.com/${h}` : `https://www.youtube.com/${h}`
// Noms courts des réseaux sur la carte du téléphone.
const NET_SHORT: Record<string, string> = { instagram: 'IG', tiktok: 'TikTok', youtube: 'YT', threads: 'Threads', facebook: 'FB' }
const netHandle = (n: BetaNet) => n.p === 'youtube' || n.p === 'facebook' ? n.h : `@${n.h}`

const RISK_CLASS = { low: 'chip chip-sm muted', neutral: 'chip chip-sm muted', watch: 'chip chip-sm status-warn', suspect: 'chip chip-sm status-danger' } as const

const granted = (r: BetaRow) => r.cm_access === 'beta' || r.cm_access === 'actif'
const show = (v: Shown | null) => v ? (v.known ? t(v.label) : v.label) : '—'
const dateText = (iso: string | null, o: Intl.DateTimeFormatOptions) => {
  if (!iso) return ''
  try { return new Intl.DateTimeFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR', o).format(new Date(iso)) } catch { return '' }
}
const day = (iso: string | null) => dateText(iso, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const dayShort = (iso: string | null) => dateText(iso, { day: 'numeric', month: 'short' })
const priceText = (p: string | null) => p ? `${t(PRICE[p] || p)}${p !== 'gratuit' && p !== 'nsp' ? ` ${t('/ mois')}` : ''}` : ''

/** Barre de progression ; `pct` de 0 à 100, passé en variable CSS (la largeur est dans admin.css). */
function Bar({ pct, done = false }: { pct: number; done?: boolean }) {
  return <span className={`adm-wl-bar${done ? ' done' : ''}`} style={{ '--pct': `${pct}%` } as CSSProperties} aria-hidden="true"><span /></span>
}

/** Ligne d'une liste à barres : libellé, barre, valeur. */
function BarRow({ label, pct, done, children }: { label: ReactNode; pct: number; done?: boolean; children: ReactNode }) {
  return <li className="adm-wl-barrow"><span className="adm-wl-barlabel">{label}</span><Bar pct={pct} done={done} /><span className="adm-wl-barval">{children}</span></li>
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

/** Détail du relevé anti-fraude, déplié à la demande. */
function RiskDetail({ risk }: { risk: BetaRisk }) {
  const reasons = riskReasons(risk.reasons)
  const ua = [risk.ua.browser, risk.ua.os, risk.ua.device && show(deviceLabel(risk.ua.device))].filter(Boolean).join(' · ')
  const facts: [string, string][] = [
    [t('Méthode'), `${show(riskMethodLabel(risk.method))}${risk.kind === 'join' ? ` · ${t('relevé à l’arrivée sur la liste d’attente')}` : ''}`],
    [t('Pays et ville'), placeLabel(risk.country, risk.city, getLang()) || '—'],
    [t('Préfixe IP'), risk.ip_prefix || '—'],
    [t('Navigateur, système, appareil'), ua || '—'],
    [t('Langues'), risk.langs.join(', ') || '—'],
    [t('Fuseau horaire'), risk.tz || '—'],
    [t('Page d’origine'), show(originLabel(risk.origin))],
    [t('Choix Google (select_by)'), risk.select_by || '—'],
    [t('Anti-robot'), show(captchaLabel(risk.captcha))],
    [t('Délai de saisie'), secs(risk.elapsed_ms)],
    [t('Comptes du même sous-réseau en 24 h'), String(risk.same_subnet_24h)],
  ]
  return (
    <details className="small adm-wl-risk">
      <summary>{t('Relevé à l’inscription · score {n}', { n: risk.score })}</summary>
      <dl>
        {facts.map(([k, v]) => <div key={k}><dt className="muted">{k}</dt><dd>{v}</dd></div>)}
      </dl>
      {reasons.length > 0
        ? <ul>{reasons.map((x, i) => <li key={i}>{x.known ? t(x.label) : x.label} <span className="muted">(+{x.points})</span></li>)}</ul>
        : <p className="muted">{t('Aucune raison de se méfier.')}</p>}
    </details>
  )
}

interface RowActions {
  busy: number | 'notify' | null
  rowErr: { id: number; text: string } | null
  grant: (r: BetaRow, access: 'beta' | null) => void
  markSuspect: (r: BetaRow, suspect: boolean) => void
  remove: (r: BetaRow) => void
}

function RiskPill({ r }: { r: BetaRow }) {
  const risk = riskBadge(r.risk)
  return risk && r.risk
    ? <span className={RISK_CLASS[risk.tone]} title={t('Score {n}', { n: r.risk.score })}>{t(risk.label)}</span>
    : <span className="chip chip-sm muted">{t('Pas de relevé')}</span>
}

function MessageHint() {
  return <span className="adm-wl-hint" title={t('A laissé un message')}><Icon name="comment" size={14} /><span className="sr-only">{t('A laissé un message')}</span></span>
}

/** Initiale, prénom, e-mail ; avec `meta`, méthode d'inscription et adresse non confirmée après l'e-mail. */
function Who({ r, meta = true }: { r: BetaRow; meta?: boolean }) {
  const name = waitlistFirstName(r, null)
  const method = authMethodBadge(r.auth_source)
  const confirmed = confirmationBadge(r.email_confirmed)
  return (
    <span className="adm-wl-who">
      <span className="adm-wl-avatar" aria-hidden="true">{(name || r.email).slice(0, 1).toUpperCase()}</span>
      <span className="adm-wl-who-text">
        <span className="adm-wl-who-line">
          <strong className="ellipsis">{name || <span className="muted">{t('Sans prénom')}</span>}</strong>
          {r.message && <MessageHint />}
        </span>
        <span className="adm-wl-who-line tiny muted">
          <span className="ellipsis">{r.email}</span>
          {meta && method && <span title={t('Méthode d’inscription')}>· {t(method.label)}</span>}
          {meta && confirmed?.tone === 'warn' && <span className="adm-wl-unconfirmed">· {t(confirmed.label)}</span>}
        </span>
      </span>
    </span>
  )
}

function AccessButton({ r, act }: { r: BetaRow; act: RowActions }) {
  return granted(r)
    ? <button type="button" className="btn btn-sm adm-wl-access" disabled={act.busy === r.user_id || r.cm_access === 'actif'} onClick={() => act.grant(r, null)}>
        {r.cm_access === 'actif' ? t('Accès complet') : t('Retirer l’accès')}
      </button>
    : <button type="button" className="btn btn-sm btn-primary adm-wl-access" disabled={act.busy === r.user_id} onClick={() => act.grant(r, 'beta')}>{t('Donner l’accès bêta')}</button>
}

function ToggleButton({ r, open, controls, onToggle }: { r: BetaRow; open: boolean; controls: string; onToggle: () => void }) {
  return (
    <button type="button" className="btn btn-sm icon-btn adm-wl-toggle" aria-expanded={open} aria-controls={controls} onClick={onToggle}
            aria-label={t('Détail de {nom}', { nom: waitlistFirstName(r, null) || r.email })}>
      <Icon name="down" size={16} />
    </button>
  )
}

/** Logos des réseaux, chacun lié au profil, pseudo en nom accessible. */
function NetLinks({ r }: { r: BetaRow }) {
  return (
    <span className="adm-wl-nets">
      {rowNetworks(r).map((n, i) => {
        const label = `${PLATFORM_LABEL[n.p] ?? n.p} ${netHandle(n)}`
        return <a key={`${n.p}-${i}`} href={netUrl(n.p, n.h)} target="_blank" rel="noopener" aria-label={label} title={label}><PlatformLogo platform={n.p} size={16} /></a>
      })}
    </span>
  )
}

function StepCell({ r }: { r: BetaRow }) {
  const step = rowStep(r, LAST)
  return (
    <span className="adm-wl-step" title={t('Étape {i} sur {n} : {label}', { i: step, n: LAST, label: t(STEPS[step]) })}>
      <Bar pct={stepPct(step)} done={step === LAST} /><b>{stepPct(step)} %</b>
    </span>
  )
}

function AppsCell({ r }: { r: BetaRow }) {
  if (!r.android && !r.ios) return <span className="muted">—</span>
  return (
    <span className="adm-wl-apps">
      {r.android && <span className="adm-tag adm-wl-android">{t('Android')}</span>}
      {r.ios && <span className="adm-tag adm-wl-ios">{t('iPhone')}</span>}
    </span>
  )
}

/** Détail d'une personne : message, profil, avancement, pseudos, apps, relevé anti-fraude et actions ; `access` : bouton
 *  d'accès en tête des actions (téléphone, où la carte ne l'a pas). */
function Detail({ r, act, access = false }: { r: BetaRow; act: RowActions; access?: boolean }) {
  const step = rowStep(r, LAST)
  const nets = rowNetworks(r)
  const ok = granted(r)
  const profile = [r.role && t(ROLE[r.role] || r.role), r.accounts && t(ACCOUNTS[r.accounts] || r.accounts), priceText(r.price),
    t('inscrit le {d}', { d: day(r.created_at) })].filter(Boolean).join(' · ')
  return (
    <div className="adm-wl-detail">
      {r.message && <p className="small adm-wl-msg">« {r.message} »</p>}
      <p className="small muted">{profile}</p>
      <p className="small"><b>{stepPct(step)} %</b> <span className="muted">· {step}/{LAST} · {t(STEPS[step])}
        {r.active_ms != null && <> · {t('Bouclé en {t}', { t: secs(r.active_ms) })}</>}</span></p>
      {(nets.length > 0 || r.android || r.ios || ok || r.notify) && (
        <div className="lw-handles small adm-wl-handles">
          {nets.map((n, i) => (
            <a key={`${n.p}-${i}`} href={netUrl(n.p, n.h)} target="_blank" rel="noopener"><span><PlatformLogo platform={n.p} size={16} />{netHandle(n)}</span></a>
          ))}
          {r.android && <span className="chip chip-sm adm-wl-android">{t('Android')}{r.play_email ? ` · ${r.play_email}` : ''}</span>}
          {r.ios && <span className="chip chip-sm adm-wl-ios">{t('iPhone')}</span>}
          {ok && <span className="chip chip-sm">{r.cm_access === 'beta' ? t('Bêta') : t('Actif')}</span>}
          {r.notify && <span className="chip chip-sm">{t('À prévenir')}{r.notified_at ? ' ✓' : ''}</span>}
        </div>
      )}
      {r.risk?.suspect_source === 'admin' && <p className="tiny muted">{t('marqué par l’admin')}</p>}
      {r.risk && <RiskDetail risk={r.risk} />}
      {(access || r.risk || !ok) && <div className="adm-wl-detail-actions">
        {access && <AccessButton r={r} act={act} />}
        {r.risk && (
          <button type="button" className="btn btn-sm" disabled={act.busy === r.user_id} onClick={() => act.markSuspect(r, !r.risk?.suspect)}>
            {r.risk.suspect ? t('Pas suspect') : t('Marquer suspect')}
          </button>
        )}
        {!ok && <button type="button" className="btn btn-sm btn-danger" disabled={act.busy === r.user_id} onClick={() => act.remove(r)}>{t('Retirer')}</button>}
      </div>}
      {act.rowErr?.id === r.user_id && <Msg kind="err">{act.rowErr.text}</Msg>}
    </div>
  )
}

/** Carte d'une personne (téléphone) : identité, risque et bouton de dépliage ; dessous, avancement, méthode ou adresse
 *  non confirmée, rôle et réseaux. Le bouton d'accès est dans le détail. */
function PersonCard({ r, open, onToggle, act }: { r: BetaRow; open: boolean; onToggle: () => void; act: RowActions }) {
  const id = `wl-c-${r.user_id}`
  const method = authMethodBadge(r.auth_source)
  const confirmed = confirmationBadge(r.email_confirmed)
  const nets = rowNetworks(r).map(n => NET_SHORT[n.p] ?? n.p).join(' · ')
  return (
    <li className="adm-wl-card">
      <div className="adm-wl-card-top">
        <Who r={r} meta={false} />
        <RiskPill r={r} />
        <ToggleButton r={r} open={open} controls={id} onToggle={onToggle} />
      </div>
      <div className="adm-wl-card-meta tiny">
        <StepCell r={r} />
        {confirmed?.tone === 'warn'
          ? <span className="adm-wl-unconfirmed">{t(confirmed.label)}</span>
          : method && <span className="muted" title={t('Méthode d’inscription')}>{t(method.label)}</span>}
        {r.role && <span className="muted">{t(ROLE[r.role] || r.role)}</span>}
        {nets && <span className="muted">{nets}</span>}
      </div>
      <div id={id} hidden={!open}><Detail r={r} act={act} access /></div>
    </li>
  )
}

/** Tableau (zone assez large) : une ligne par personne, son détail dans une ligne pleine largeur dessous. Les colonnes
 *  secondaires n'apparaissent qu'avec la place (admin.css). */
function PeopleTable({ rows, open, onToggle, act }: { rows: BetaRow[]; open: ReadonlySet<number>; onToggle: (id: number) => void; act: RowActions }) {
  return (
    <div className="adm-wl-table">
      <table>
        <thead>
          <tr>
            <th scope="col">{t('Personne')}</th>
            <th scope="col" className="adm-wl-c-profile">{t('Profil')}</th>
            <th scope="col" className="adm-wl-c-nets">{t('Réseaux')}</th>
            <th scope="col" className="adm-wl-c-apps">{t('Apps')}</th>
            <th scope="col">{t('Questionnaire')}</th>
            <th scope="col">{t('Risque')}</th>
            <th scope="col" className="adm-wl-c-date">{t('Inscrit le')}</th>
            <th scope="col"><span className="sr-only">{t('Accès')}</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => {
            const id = `wl-t-${r.user_id}`
            const isOpen = open.has(r.user_id)
            const role = r.role ? t(ROLE[r.role] || r.role) : '—'
            const more = [r.accounts && t(ACCOUNTS[r.accounts] || r.accounts), priceText(r.price)].filter(Boolean).join(' · ')
            return [
              <tr key={r.user_id} className={isOpen ? 'open' : undefined}>
                <td><Who r={r} /></td>
                <td className="adm-wl-c-profile">
                  <span className="adm-wl-profile" title={more ? `${role} · ${more}` : role}><span className="tiny">{role}</span><span className="tiny muted">{more}</span></span>
                </td>
                <td className="adm-wl-c-nets"><NetLinks r={r} /></td>
                <td className="adm-wl-c-apps"><AppsCell r={r} /></td>
                <td><StepCell r={r} /></td>
                <td><RiskPill r={r} /></td>
                <td className="adm-wl-c-date tiny muted" title={day(r.created_at)}>{dayShort(r.created_at)}</td>
                <td><span className="adm-wl-acts"><AccessButton r={r} act={act} /><ToggleButton r={r} open={isOpen} controls={id} onToggle={() => onToggle(r.user_id)} /></span></td>
              </tr>,
              <tr key={`${r.user_id}-d`} id={id} className="adm-wl-detail-row" hidden={!isOpen}>
                <td colSpan={8}><Detail r={r} act={act} /></td>
              </tr>,
            ]
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Petite tuile de chiffre de la vue Statistiques. */
function Tile({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return <div className="adm-wl-tile"><span className="adm-wl-tile-label">{label}</span><b>{value}</b>{sub && <span className="adm-wl-tile-sub">{sub}</span>}</div>
}

export default function BetaAdmin({ embedded = false }: { embedded?: boolean } = {}) {
  const { me } = useSession()
  const [data, setData] = useState<Data | null>(null)
  const [only, setOnly] = useState<WaitlistFilter>('')
  const [q, setQ] = useState('')
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState<number | 'notify' | null>(null)
  const [rowErr, setRowErr] = useState<{ id: number; text: string } | null>(null)
  const [open, setOpen] = useState<Set<number>>(() => new Set())
  const [params, setParams] = useSearchParams()
  const view: View = params.get('vue') === 'stats' ? 'stats' : 'list'
  const setView = (v: View) => setParams(p => { const n = new URLSearchParams(p); if (v === 'stats') n.set('vue', 'stats'); else n.delete('vue'); return n }, { replace: true })

  const load = async () => {
    try { setData(await getBetaAdmin({ q: q.trim() || undefined, only: only || undefined })); setErr('') }
    catch (e) { setErr((e as ApiError).message) }
  }
  useEffect(() => { const h = window.setTimeout(load, q ? 250 : 0); return () => window.clearTimeout(h) }, [only, q]) // eslint-disable-line react-hooks/exhaustive-deps -- load, recréée à chaque rendu : relue (avec délai à la frappe) quand only ou q change

  if (!me?.is_superadmin) return <Empty title={t('Réservé à l’administration')} icon="shield" />

  const grant = async (r: BetaRow, access: 'beta' | null) => {
    setBusy(r.user_id); setInfo('')
    try {
      await setBetaAccess(r.user_id, access)
      setInfo(access ? t('Accès bêta donné à {email} : e-mail de bienvenue envoyé.', { email: r.email }) : t('Accès retiré à {email}.', { email: r.email }))
      await load()
    } catch (e) { setErr((e as ApiError).message) } finally { setBusy(null) }
  }
  const markSuspect = async (r: BetaRow, suspect: boolean) => {
    setBusy(r.user_id); setRowErr(null); setInfo('')
    try { const res = await setBetaSuspect(r.user_id, suspect); setData(d => d && withRisk(d, r.user_id, res.risk)) }
    catch (e) { setRowErr({ id: r.user_id, text: (e as ApiError).message }) } finally { setBusy(null) }
  }
  const remove = async (r: BetaRow) => {
    if (!await confirmDialog({
      title: t('Retirer {email} ?', { email: r.email }),
      message: t('Son compte Chapote et sa place sur la liste d’attente seront supprimés, sans e-mail.'),
      confirmLabel: t('Retirer'), danger: true,
    })) return
    setBusy(r.user_id); setRowErr(null); setInfo('')
    try { await removeBetaUser(r.user_id); setData(d => d && withoutRow(d, r.user_id)); setInfo(t('{email} retiré de la liste.', { email: r.email })) }
    catch (e) {
      const refusal = removeRefusal(e)
      if (refusal === 'already_removed') {
        setData(d => d && withoutRow(d, r.user_id)); setInfo(t('Ce compte est déjà retiré, il sera supprimé dans l’heure.'))
      } else {
        setRowErr({ id: r.user_id, text: refusal ? t('Ce compte a d’autres activités : à traiter dans Utilisateurs.') : (e as ApiError).message })
      }
    } finally { setBusy(null) }
  }
  const notify = async () => {
    if (!data || !await confirmDialog({ message: t('Envoyer l’e-mail d’ouverture à {n} personnes ?', { n: data.stats.to_notify }), confirmLabel: t('Envoyer') })) return
    setBusy('notify'); setInfo('')
    try { const r = await notifyOpening(); setInfo(t('{n} e-mails d’ouverture envoyés.', { n: r.sent })); await load() }
    catch (e) { setErr((e as ApiError).message) } finally { setBusy(null) }
  }

  const act: RowActions = { busy, rowErr, grant, markSuspect, remove }
  const toggle = (id: number) => setOpen(o => toggleId(o, id))
  const s = data?.stats
  const counts = s ? filterCounts(s) : null
  return (
    <div className="col adm-wl-page">
      {!embedded && (
        <div className="page-head adm-head">
          <div className="adm-head-text">
            <h1>{t('Bêta et lancement')}</h1>
            <p>{t('Liste d’attente, accès bêta donnés un par un, ouverture au public et maintenance.')}</p>
          </div>
        </div>
      )}
      <div className="adm-wl-tabs">
        <Seg<View> label={t('Liste d’attente')} value={view} onChange={setView}
                   options={[['list', counts?.[''] != null ? `${t('Inscrits')} · ${counts['']}` : t('Inscrits')], ['stats', t('Statistiques')]]} />
      </div>
      {/* Après la liste sur téléphone, à droite des onglets sur ordinateur (ordre et grille dans admin.css). */}
      {view === 'list' && (
        <div className="adm-wl-exports">
          <a className="btn btn-sm" href="/api/cm/launch/admin/export.csv" download><Icon name="download" size={16} />{t('Exporter la liste (CSV)')}</a>
          <a className="btn btn-sm" href="/api/cm/launch/admin/play.csv" download><Icon name="download" size={16} />{t('Adresses Google Play (testeurs acceptés)')}</a>
        </div>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {info && <Msg kind="ok">{info}</Msg>}

      {view === 'list' ? (
        <section className="card card-flush adm-wl-main" aria-label={t('Inscrits')}>
          <div className="adm-wl-tools">
            <div className="chips adm-wl-chips" role="group" aria-label={t('Filtre')}>
              {FILTERS.map(([v, l]) => {
                const n = counts?.[v]
                return (
                  <button key={v} type="button" className="chip" aria-pressed={only === v} onClick={() => setOnly(v)}>
                    {t(l)}{n != null && <span className="adm-count">{n}</span>}
                  </button>
                )
              })}
            </div>
            <label className="adm-users-search adm-wl-search">
              <Icon name="search" size={16} />
              <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('E-mail, nom ou pseudo')} aria-label={t('Rechercher')} />
            </label>
          </div>
          {!data ? <div className="adm-wl-pad"><Skeleton h={44} n={8} /></div> : data.rows.length === 0 ? (
            <Empty title={t('Personne pour l’instant')} icon="users">{t('Les inscrits apparaissent ici dès leur arrivée sur la liste d’attente.')}</Empty>
          ) : <>
            <ul className="adm-wl-cards">
              {data.rows.map(r => <PersonCard key={r.user_id} r={r} open={open.has(r.user_id)} onToggle={() => toggle(r.user_id)} act={act} />)}
            </ul>
            <PeopleTable rows={data.rows} open={open} onToggle={toggle} act={act} />
          </>}
          {data && <p className="tiny muted adm-wl-credit">IP Geolocation by <a href="https://db-ip.com" target="_blank" rel="noopener">DB-IP</a></p>}
        </section>
      ) : (
        <section className="col adm-wl-stats" aria-label={t('Statistiques')}>
          {s ? (
            <div className="adm-wl-tiles">
              <Tile label={t('Inscrits sur la liste')} value={s.total} sub={s.finished != null && t('{n} questionnaires finalisés', { n: s.finished })} />
              {/* s.android : volontaires (accès bêta ou non) ; s.android_beta : ceux de « Adresses Google Play » à inviter. */}
              <Tile label={t('Volontaires pour l’app Android')} value={s.android} sub={t('{n} à inviter (12 minimum pour Google Play)', { n: s.android_beta ?? 0 })} />
              {s.ios != null && <Tile label={t('Volontaires pour l’app iPhone')} value={s.ios} />}
              <Tile label={t('Accès bêta donnés')} value={s.beta} />
              <Tile label={t('À prévenir à l’ouverture')} value={s.to_notify} />
              {s.unconfirmed != null && <Tile label={t('Adresses e-mail non confirmées')} value={s.unconfirmed}
                                              sub={t('Comptées à part des autres chiffres')} />}
              {s.suspect != null && <Tile label={t('Suspects')} value={s.suspect} sub={t('Admin ou score ≥ 4')} />}
            </div>
          ) : <Skeleton h={72} n={4} />}

          <div className="adm-wl-cardgrid">
            <section className="card adm-wl-panel adm-wl-launch" aria-labelledby="wl-launch">
              <h2 id="wl-launch" className="adm-side-title">{t('Lancement')}</h2>
              {data && (
                // L'état en clair ; les réglages eux-mêmes sont sur le serveur (nommés plus bas pour le développeur).
                <dl className="adm-wl-facts">
                  <Fact dot={data.available ? 'ok' : 'warn'} label={t('Ouverture au public')}
                        value={data.available ? t('Ouverte') : t('Fermée (bêta privée)')}
                        sub={!data.available && data.opens_at && t('prévue le {d}', { d: day(data.opens_at) })} />
                  <Fact dot={data.maintenance ? 'danger' : 'ok'} label={t('Maintenance')} value={data.maintenance ? t('En cours') : t('Non')}
                        sub={data.maintenance && data.maintenance_end && t('fin prévue le {d}', { d: day(data.maintenance_end) })} />
                  <Fact dot="muted" label={t('Accès direct, sans liste d’attente')} value={t('Administration et adresses autorisées')} />
                </dl>
              )}
              <button type="button" className="btn btn-sm btn-primary adm-wl-notify" onClick={notify} disabled={!data?.available || !s?.to_notify || busy === 'notify'}
                      title={!data?.available ? t('Ouvrez d’abord au public (réglage serveur).') : undefined}>
                {t('Prévenir l’ouverture ({n})', { n: s?.to_notify ?? 0 })}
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
            {s?.steps && s.total > 0 && (() => {
              const steps = s.steps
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
            })()}

            {s && Object.values(s.prices).some(Boolean) && (() => {
              const max = Math.max(...Object.values(s.prices))
              return (
                <section className="card adm-wl-panel adm-wl-prices" aria-labelledby="wl-prices">
                  <h2 id="wl-prices" className="adm-side-title">{t('Prix prêt à payer par mois')}</h2>
                  <ul className="adm-wl-bars">
                    {(Object.entries(s.prices) as [string, number][]).map(([k, n]) => (
                      <BarRow key={k} label={t(PRICE[k])} pct={max ? (n / max) * 100 : 0}><b>{n}</b></BarRow>
                    ))}
                  </ul>
                </section>
              )
            })()}

            {s?.timing && SCREENS.some(([k]) => s.timing?.steps[k as keyof typeof s.timing.steps]?.n) && (() => {
              const tm = s.timing
              const rows = SCREENS.map(([k, l]) => [l, tm.steps[k as keyof typeof tm.steps]] as const)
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
            })()}
          </div>
          <JourneyFunnel />
        </section>
      )}
    </div>
  )
}
