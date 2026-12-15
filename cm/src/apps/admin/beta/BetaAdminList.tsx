// Inscrits de la liste d'attente (BetaAdmin.tsx) : cartes compactes sur téléphone, tableau dès que la zone est assez
// large, chaque personne dépliable pour son détail (message, pseudos, apps, relevé anti-fraude, « Marquer suspect »,
// « Retirer »). Le détail n'est rendu que déplié : la liste peut compter des centaines de lignes, relues à chaque frappe.
import type { CSSProperties } from 'react'
import { PLATFORM_LABEL, type BetaNet } from '../../../lib/api'
import { type BetaRisk, type BetaRow } from '../api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { waitlistFirstName } from '../../../lib/waitlist-logic'
import {
  ACCOUNTS, LAST, PRICE, ROLE, STEPS, authMethodBadge, captchaLabel, cardAuthLabel, confirmationBadge, dateLabel, deviceLabel,
  originLabel, placeLabel, riskBadge, riskMethodLabel, riskReasons, rowNetworks, rowStep, secs, stepPct, type Shown,
} from './beta-admin-logic'
import { Icon, Msg } from '../../../ui/ui'
import { getLang, t } from '../../../lib/i18n'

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
const priceText = (p: string | null) => !p ? '' : p === 'gratuit' || p === 'nsp' ? t(PRICE[p]) : t('{prix} / mois', { prix: t(PRICE[p] || p) })

export interface RowActions {
  busy: number | 'notify' | null
  rowErr: { id: number; text: string } | null
  grant: (r: BetaRow, access: 'beta' | null) => void
  markSuspect: (r: BetaRow, suspect: boolean) => void
  remove: (r: BetaRow) => void
}

/** Barre de progression ; `pct` de 0 à 100, passé en variable CSS (la largeur est dans admin.css). */
export function Bar({ pct, done = false }: { pct: number; done?: boolean }) {
  return <span className={`adm-wl-bar${done ? ' done' : ''}`} style={{ '--pct': `${pct}%` } as CSSProperties} aria-hidden="true"><span /></span>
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

/** Pseudos, apps, accès et « À prévenir » d'une personne. */
function Handles({ r }: { r: BetaRow }) {
  const nets = rowNetworks(r)
  const ok = granted(r)
  if (!nets.length && !r.android && !r.ios && !ok && !r.notify) return null
  return (
    <div className="lw-handles small adm-wl-handles">
      {nets.map((n, i) => (
        <a key={`${n.p}-${i}`} href={netUrl(n.p, n.h)} target="_blank" rel="noopener"><span><PlatformLogo platform={n.p} size={16} />{netHandle(n)}</span></a>
      ))}
      {r.android && <span className="chip chip-sm adm-wl-android">{t('Android')}{r.play_email ? ` · ${r.play_email}` : ''}</span>}
      {r.ios && <span className="chip chip-sm adm-wl-ios">{t('iPhone')}</span>}
      {ok && <span className="chip chip-sm">{r.cm_access === 'beta' ? t('Bêta') : t('Actif')}</span>}
      {r.notify && <span className="chip chip-sm">{t('À prévenir')}{r.notified_at ? ' ✓' : ''}</span>}
    </div>
  )
}

/** Détail d'une personne : message, profil, avancement, pseudos, apps, relevé anti-fraude et actions ; `access` : bouton
 *  d'accès en tête des actions (téléphone, où la carte ne l'a pas). */
function Detail({ r, act, access = false }: { r: BetaRow; act: RowActions; access?: boolean }) {
  const step = rowStep(r, LAST)
  const ok = granted(r)
  const profile = [r.role && t(ROLE[r.role] || r.role), r.accounts && t(ACCOUNTS[r.accounts] || r.accounts), priceText(r.price),
    t('inscrit le {d}', { d: dateLabel(r.created_at, getLang()) })].filter(Boolean).join(' · ')
  return (
    <div className="adm-wl-detail">
      {r.message && <p className="small adm-wl-msg">« {r.message} »</p>}
      <p className="small muted">{profile}</p>
      <p className="small"><b>{stepPct(step)} %</b> <span className="muted">· {step}/{LAST} · {t(STEPS[step])}
        {r.active_ms != null && <> · {t('Bouclé en {t}', { t: secs(r.active_ms) })}</>}</span></p>
      <Handles r={r} />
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
  const auth = cardAuthLabel(r)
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
        {auth && (auth.tone === 'warn'
          ? <span className="adm-wl-unconfirmed">{t(auth.label)}</span>
          : <span className="muted" title={t('Méthode d’inscription')}>{t(auth.label)}</span>)}
        {r.role && <span className="muted">{t(ROLE[r.role] || r.role)}</span>}
        {nets && <span className="muted">{nets}</span>}
      </div>
      <div id={id} hidden={!open}>{open && <Detail r={r} act={act} access />}</div>
    </li>
  )
}

/** Ligne du tableau et sa ligne de détail, pleine largeur. */
function PersonRow({ r, open, onToggle, act }: { r: BetaRow; open: boolean; onToggle: () => void; act: RowActions }) {
  const id = `wl-t-${r.user_id}`
  const role = r.role ? t(ROLE[r.role] || r.role) : '—'
  const more = [r.accounts && t(ACCOUNTS[r.accounts] || r.accounts), priceText(r.price)].filter(Boolean).join(' · ')
  return (
    <>
      <tr className={open ? 'open' : undefined}>
        <th scope="row"><Who r={r} /></th>
        <td className="adm-wl-c-profile">
          <span className="adm-wl-profile" title={more ? `${role} · ${more}` : role}><span className="tiny">{role}</span><span className="tiny muted">{more}</span></span>
        </td>
        <td className="adm-wl-c-nets"><NetLinks r={r} /></td>
        <td className="adm-wl-c-apps"><AppsCell r={r} /></td>
        <td><StepCell r={r} /></td>
        <td><RiskPill r={r} /></td>
        <td className="adm-wl-c-date tiny muted" title={dateLabel(r.created_at, getLang())}>{dateLabel(r.created_at, getLang(), true)}</td>
        <td><span className="adm-wl-acts"><AccessButton r={r} act={act} /><ToggleButton r={r} open={open} controls={id} onToggle={onToggle} /></span></td>
      </tr>
      <tr id={id} className="adm-wl-detail-row" hidden={!open}>
        <td colSpan={8}>{open && <Detail r={r} act={act} />}</td>
      </tr>
    </>
  )
}

/** Tableau (zone assez large) ; les colonnes secondaires n'apparaissent qu'avec la place (admin.css). */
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
          {rows.map(r => <PersonRow key={r.user_id} r={r} open={open.has(r.user_id)} onToggle={() => onToggle(r.user_id)} act={act} />)}
        </tbody>
      </table>
    </div>
  )
}

/** Inscrits : cartes (téléphone) et tableau, l'un ou l'autre affiché selon la largeur. */
export default function BetaAdminList({ rows, open, onToggle, act }: { rows: BetaRow[]; open: ReadonlySet<number>; onToggle: (id: number) => void; act: RowActions }) {
  return <>
    <ul className="adm-wl-cards">
      {rows.map(r => <PersonCard key={r.user_id} r={r} open={open.has(r.user_id)} onToggle={() => onToggle(r.user_id)} act={act} />)}
    </ul>
    <PeopleTable rows={rows} open={open} onToggle={onToggle} act={act} />
  </>
}
