// Bêta et lancement (réservé au superadmin, onglet « Liste d'attente » de /admin/utilisateurs ; `embedded` : sans son en-tête) : la liste d'attente, l'accès bêta donné un par un
// (e-mail de bienvenue, lien du test Android), la liste des adresses à coller dans la Play Console, et
// l'e-mail d'ouverture. Les interrupteurs eux-mêmes sont dans le .env de l'API (CM_APP_AVAILABLE…) : la page
// les dit en clair, les noms des variables restent sous « Pour le développeur ».
// Relevé anti-fraude de chaque inscrit : pastille de risque, détail dépliable, « Marquer suspect » et « Retirer »
// (compte et place supprimés sans e-mail). Pays et ville viennent de DB-IP Lite (CC BY 4.0) : attribution sous la liste.
import { useEffect, useState } from 'react'
import {
  ApiError, getBetaAdmin, notifyOpening, removeBetaUser, setBetaAccess, setBetaSuspect, type BetaAdmin as Data, type BetaRisk,
  type BetaRow,
} from '../api'
import { PlatformLogo } from '../components/PlatformLogo'
import { waitlistFirstName } from '../waitlist-logic'
import JourneyFunnel from './JourneyFunnel'
import {
  authMethodBadge, captchaLabel, confirmationBadge, deviceLabel, originLabel, placeLabel, riskBadge, riskMethodLabel,
  removeRefusal, riskReasons, withoutRow, withRisk, type Shown,
} from './beta-admin-logic'
import { Empty, Msg, Seg, Skeleton } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { useSession } from '../session'
import { getLang, t } from '../i18n'
import '../launch.css'

type Only = '' | 'waiting' | 'android' | 'beta' | 'suspect'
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

const METHOD_CLASS = { method: 'chip chip-sm strong', neutral: 'chip chip-sm muted' } as const
const CONFIRM_CLASS = { ok: 'chip chip-sm status-ok', warn: 'chip chip-sm status-warn' } as const
const RISK_CLASS = { low: 'chip chip-sm muted', neutral: 'chip chip-sm muted', watch: 'chip chip-sm status-warn', suspect: 'chip chip-sm status-danger' } as const

function RowBadges({ r }: { r: BetaRow }) {
  const method = authMethodBadge(r.auth_source)
  const confirmed = confirmationBadge(r.email_confirmed)
  const risk = riskBadge(r.risk)
  return (
    <span className="row" style={{ gap: 6 }}>
      {method && <span className={METHOD_CLASS[method.tone]} title={t('Méthode d’inscription')}>{t(method.label)}</span>}
      {confirmed && <span className={CONFIRM_CLASS[confirmed.tone]} title={t('Adresse e-mail')}>{t(confirmed.label)}</span>}
      {risk && r.risk
        ? <span className={RISK_CLASS[risk.tone]} title={t('Score {n}', { n: r.risk.score })}>{t(risk.label)}</span>
        : <span className="chip chip-sm muted">{t('Pas de relevé')}</span>}
      {r.risk?.suspect_source === 'admin' && <span className="tiny muted">{t('marqué par l’admin')}</span>}
    </span>
  )
}

const show = (v: Shown | null) => v ? (v.known ? t(v.label) : v.label) : '—'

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
    <details className="small">
      <summary>{t('Relevé à l’inscription · score {n}', { n: risk.score })}</summary>
      <dl className="col" style={{ gap: 4, margin: '8px 0 0' }}>
        {facts.map(([k, v]) => <div key={k} className="row" style={{ gap: 6 }}><dt className="muted">{k}</dt><dd style={{ margin: 0 }}>{v}</dd></div>)}
      </dl>
      {reasons.length > 0
        ? <ul style={{ margin: '8px 0 0', paddingInlineStart: 18 }}>
            {reasons.map((x, i) => <li key={i}>{x.known ? t(x.label) : x.label} <span className="muted">(+{x.points})</span></li>)}
          </ul>
        : <p className="muted" style={{ margin: '8px 0 0' }}>{t('Aucune raison de se méfier.')}</p>}
    </details>
  )
}

const day = (iso: string | null) => {
  if (!iso) return ''
  try { return new Intl.DateTimeFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(iso)) } catch { return '' }
}

export default function BetaAdmin({ embedded = false }: { embedded?: boolean } = {}) {
  const { me } = useSession()
  const [data, setData] = useState<Data | null>(null)
  const [only, setOnly] = useState<Only>('')
  const [q, setQ] = useState('')
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState<number | 'notify' | null>(null)
  const [rowErr, setRowErr] = useState<{ id: number; text: string } | null>(null)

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

  const s = data?.stats
  return (
    <div className="col adm-beta" style={{ gap: 18 }}>
      {!embedded && (
        <div className="page-head adm-head">
          <div className="adm-head-text">
            <h1>{t('Bêta et lancement')}</h1>
            <p>{t('Liste d’attente, accès bêta donnés un par un, ouverture au public et maintenance.')}</p>
          </div>
        </div>
      )}
      {data && (
        <div className="col" style={{ gap: 8 }}>
          {/* L'état en clair ; les réglages eux-mêmes sont sur le serveur (nommés plus bas pour le développeur). */}
          <div className="adm-states">
            <div className={`adm-state ${data.available ? 'ok' : 'warn'}`}>
              <span className="tiny muted">{t('Ouverture au public')}</span>
              <span className="strong">{data.available ? t('Ouverte') : t('Fermée (bêta privée)')}</span>
              {!data.available && data.opens_at && <span className="tiny muted">{t('prévue le {d}', { d: day(data.opens_at) })}</span>}
            </div>
            <div className={`adm-state ${data.maintenance ? 'danger' : 'ok'}`}>
              <span className="tiny muted">{t('Maintenance')}</span>
              <span className="strong">{data.maintenance ? t('En cours') : t('Non')}</span>
              {data.maintenance && data.maintenance_end && <span className="tiny muted">{t('fin prévue le {d}', { d: day(data.maintenance_end) })}</span>}
            </div>
            <div className="adm-state muted">
              <span className="tiny muted">{t('Accès direct, sans liste d’attente')}</span>
              <span className="strong">{t('Administration et adresses autorisées')}</span>
            </div>
          </div>
          <details className="muted small">
            <summary>{t('Réglages serveur, pour le développeur')}</summary>
            {t('Fichier .env de l’API : CM_APP_AVAILABLE (ouverture), CM_APP_MAINTENANCE et CM_APP_MAINTENANCE_FIN (maintenance), CM_ACCESS_EMAILS (accès direct), CM_PLAY_TEST_URL (lien du test Android), puis redémarrer l’API.')}
          </details>
        </div>
      )}

      <div className="kpis">
        {s ? <>
          <div className="kpi"><div className="kpi-label">{t('Inscrits sur la liste')}</div><div className="kpi-value">{s.total}</div>
            {s.finished != null && <div className="kpi-sub">{t('{n} questionnaires finalisés', { n: s.finished })}</div>}</div>
          {/* s.android : volontaires (accès bêta ou non) ; s.android_beta : ceux de « Adresses Google Play » à inviter. */}
          <div className="kpi"><div className="kpi-label">{t('Volontaires pour l’app Android')}</div><div className="kpi-value">{s.android}</div>
            <div className="kpi-sub">{t('{n} à inviter (12 minimum pour Google Play)', { n: s.android_beta ?? 0 })}</div></div>
          {s.ios != null && <div className="kpi"><div className="kpi-label">{t('Volontaires pour l’app iPhone')}</div><div className="kpi-value">{s.ios}</div></div>}
          <div className="kpi"><div className="kpi-label">{t('Accès bêta donnés')}</div><div className="kpi-value">{s.beta}</div></div>
          <div className="kpi"><div className="kpi-label">{t('À prévenir à l’ouverture')}</div><div className="kpi-value">{s.to_notify}</div></div>
          {s.unconfirmed != null && <div className="kpi"><div className="kpi-label">{t('Adresses e-mail non confirmées')}</div><div className="kpi-value">{s.unconfirmed}</div>
            <div className="kpi-sub">{t('Comptées à part : les autres chiffres ne comptent que les adresses confirmées.')}</div></div>}
          {s.suspect != null && <div className="kpi"><div className="kpi-label">{t('Suspects')}</div><div className="kpi-value">{s.suspect}</div>
            <div className="kpi-sub">{t('Marqués par l’admin ou score de 4 et plus, adresses confirmées ou non.')}</div></div>}
        </> : <Skeleton h={104} n={4} />}
      </div>

      <div className="adm-beta-grid">
      <JourneyFunnel />

      {s?.steps && s.total > 0 && (
        <div className="card col" style={{ gap: 10 }}>
          <h2 style={{ fontSize: 17, margin: 0 }}>{t('Où en sont les inscrits dans le questionnaire')}</h2>
          <p className="muted small" style={{ margin: 0 }}>{t('Dernière étape franchie par chaque personne. Sans finalisation, une relance part une semaine après l’inscription.')}</p>
          {(() => {
            const max = Math.max(...s.steps)
            return s.steps.map((n, i) => (
              <div key={i} className="row-nw" style={{ gap: 10 }}>
                <span className="small" style={{ width: 190, flex: 'none' }}><b>{i}</b> · {t(STEPS[i])} <span className="muted">({stepPct(i)} %)</span></span>
                <span style={{ flex: 1, height: 10, borderRadius: 99, background: 'var(--surface-2)', overflow: 'hidden' }}>
                  <span style={{ display: 'block', height: '100%', width: `${max ? (n / max) * 100 : 0}%`, background: i === LAST ? 'var(--ok)' : 'var(--primary)', borderRadius: 99 }} />
                </span>
                <span className="small strong" style={{ width: 28, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{n}</span>
              </div>
            ))
          })()}
        </div>
      )}

      {s?.timing && SCREENS.some(([k]) => s.timing?.steps[k as keyof typeof s.timing.steps]?.n) && (
        <div className="card col" style={{ gap: 10 }}>
          <h2 style={{ fontSize: 17, margin: 0 }}>{t('Temps de réponse')}</h2>
          <p className="muted small" style={{ margin: 0 }}>{t('Médiane par question, et avant le premier geste (hésitation). Une question qui fait traîner ou hésiter mérite d’être raccourcie.')}</p>
          {(() => {
            const tm = s.timing
            const rows = SCREENS.map(([k, l]) => [l, tm.steps[k as keyof typeof tm.steps]] as const)
            const max = Math.max(1, ...rows.map(([, v]) => v?.median_ms || 0))
            return rows.map(([l, v]) => (
              <div key={l} className="row-nw" style={{ gap: 10 }}>
                <span className="small" style={{ width: 150, flex: 'none' }}>{t(l)}</span>
                <span style={{ flex: 1, height: 10, borderRadius: 99, background: 'var(--surface-2)', overflow: 'hidden' }}>
                  <span style={{ display: 'block', height: '100%', width: `${((v?.median_ms || 0) / max) * 100}%`, background: 'var(--primary)', borderRadius: 99 }} />
                </span>
                <span className="small" style={{ width: 150, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                  <b>{secs(v?.median_ms)}</b>{v?.first_ms != null && <span className="muted"> · {t('hésitation {s}', { s: secs(v.first_ms) })}</span>}
                </span>
              </div>
            ))
          })()}
          <p className="small" style={{ margin: 0 }}>
            <span className="strong">{t('Questionnaire complet (médiane)')}</span> {secs(s.timing.total_median_ms)} <span className="muted">({s.timing.finished})</span>
            {s.timing.backs_avg != null && <> · <span className="strong">{t('Retours en arrière (moyenne)')}</span> {s.timing.backs_avg}</>}
          </p>
        </div>
      )}

      {s && Object.values(s.prices).some(Boolean) && (
        <div className="card col" style={{ gap: 10 }}>
          <h2 style={{ fontSize: 17, margin: 0 }}>{t('Prix prêt à payer par mois')}</h2>
          {(() => {
            const max = Math.max(...Object.values(s.prices))
            return (Object.entries(s.prices) as [string, number][]).map(([k, n]) => (
              <div key={k} className="row-nw" style={{ gap: 10 }}>
                <span className="small" style={{ width: 150, flex: 'none' }}>{t(PRICE[k])}</span>
                <span style={{ flex: 1, height: 10, borderRadius: 99, background: 'var(--surface-2)', overflow: 'hidden' }}>
                  <span style={{ display: 'block', height: '100%', width: `${max ? (n / max) * 100 : 0}%`, background: 'var(--primary)', borderRadius: 99 }} />
                </span>
                <span className="small strong" style={{ width: 28, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{n}</span>
              </div>
            ))
          })()}
        </div>
      )}
      </div>

      <div className="card col" style={{ gap: 12 }}>
        <div className="row" style={{ gap: 8 }}>
          <a className="btn btn-sm" href="/api/cm/launch/admin/export.csv" download>{t('Exporter la liste (CSV)')}</a>
          <a className="btn btn-sm" href="/api/cm/launch/admin/play.csv" download>{t('Adresses Google Play (testeurs acceptés)')}</a>
          <button type="button" className="btn btn-sm btn-primary" onClick={notify} disabled={!data?.available || !s?.to_notify || busy === 'notify'}
                  title={!data?.available ? t('Ouvrez d’abord au public (réglage serveur).') : undefined}>
            {t('Prévenir l’ouverture ({n})', { n: s?.to_notify ?? 0 })}
          </button>
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          {data?.play_test_url
            ? <>{t('Lien du test Android envoyé aux testeurs :')} <a href={data.play_test_url} target="_blank" rel="noopener">{data.play_test_url}</a></>
            : t('Pas encore de lien de test Android (réglage serveur) : les testeurs reçoivent l’e-mail sans lien.')}
        </p>
      </div>

      <div className="adm-toolbar">
        <Seg<Only> label={t('Filtre')} value={only} onChange={setOnly}
             options={[['', t('Tous')], ['waiting', t('En attente')], ['android', t('Android')], ['beta', t('Bêta')], ['suspect', t('Suspects')]]} />
        <div className="adm-toolbar-search">
          <input className="input" style={{ minHeight: 44, fontSize: 15 }} type="search" value={q} onChange={e => setQ(e.target.value)}
                 placeholder={t('E-mail, nom ou pseudo')} aria-label={t('Rechercher')} />
        </div>
      </div>

      {err && <Msg kind="err">{err}</Msg>}
      {info && <Msg kind="ok">{info}</Msg>}

      {!data ? <Skeleton h={90} n={4} /> : data.rows.length === 0 ? (
        <Empty title={t('Personne pour l’instant')} icon="users">{t('Les inscrits apparaissent ici dès leur arrivée sur la liste d’attente.')}</Empty>
      ) : (
        <ul className="col" style={{ listStyle: 'none', margin: 0, padding: 0, gap: 10 }}>
          {data.rows.map(r => {
            const granted = r.cm_access === 'beta' || r.cm_access === 'actif'
            const step = Math.min(LAST, r.step ?? (r.filled_at ? LAST : 0))
            // Anciennes réponses : champs fixes du formulaire de la bêta (BetaNetwork), pas la liste des plateformes.
            const nets = r.networks?.length ? r.networks
              : (['instagram', 'tiktok', 'youtube'] as const).filter(p => r[p]).map(p => ({ p, h: r[p] as string }))
            return (
              <li key={r.user_id} className="card col adm-person" style={{ gap: 10 }}>
                <div className="adm-person-head">
                  <span className="adm-avatar" aria-hidden="true">{(waitlistFirstName(r, null) || r.email).slice(0, 1).toUpperCase()}</span>
                  <div className="col" style={{ gap: 2, flex: 1, minWidth: 0 }}>
                    <strong className="ellipsis">{waitlistFirstName(r, null) || <span className="muted">{t('Sans prénom')}</span>}</strong>
                    <span className="small muted ellipsis">{r.email}</span>
                    <RowBadges r={r} />
                    <span className="muted small">
                      {[r.role && t(ROLE[r.role] || r.role), r.accounts && t(ACCOUNTS[r.accounts] || r.accounts), t('inscrit le {d}', { d: day(r.created_at) })].filter(Boolean).join(' · ')}
                    </span>
                  </div>
                  {granted
                    ? <button type="button" className="btn btn-sm" disabled={busy === r.user_id || r.cm_access === 'actif'} onClick={() => grant(r, null)}>
                        {r.cm_access === 'actif' ? t('Accès complet') : t('Retirer l’accès')}
                      </button>
                    : <button type="button" className="btn btn-sm btn-primary" disabled={busy === r.user_id} onClick={() => grant(r, 'beta')}>{t('Donner l’accès bêta')}</button>}
                </div>
                <div className="row-nw small" style={{ gap: 10 }} title={t('Étape {i} sur {n} : {label}', { i: step, n: LAST, label: t(STEPS[step]) })}>
                  <span style={{ flex: 'none', width: 120, height: 8, borderRadius: 99, background: 'var(--surface-2)', overflow: 'hidden' }}>
                    <span style={{ display: 'block', height: '100%', width: `${stepPct(step)}%`, background: step === LAST ? 'var(--ok)' : 'var(--primary)', borderRadius: 99 }} />
                  </span>
                  <span><b>{stepPct(step)} %</b> <span className="muted">· {step}/{LAST} · {t(STEPS[step])}</span>
                    {r.active_ms != null && <span className="muted"> · {t('Bouclé en {t}', { t: secs(r.active_ms) })}</span>}</span>
                </div>
                <div className="lw-handles small">
                  {nets.map((n, i) => (
                    <a key={`${n.p}-${i}`} href={netUrl(n.p, n.h)} target="_blank" rel="noopener">
                      <span><PlatformLogo platform={n.p} size={16} />{n.p === 'youtube' || n.p === 'facebook' ? n.h : `@${n.h}`}</span>
                    </a>
                  ))}
                  {r.android && <span className="chip chip-sm" style={{ background: 'color-mix(in srgb, #34A853 16%, transparent)' }}>{t('Android')}{r.play_email ? ` · ${r.play_email}` : ''}</span>}
                  {r.ios && <span className="chip chip-sm" style={{ background: 'color-mix(in srgb, #0071e3 16%, transparent)' }}>{t('iPhone')}</span>}
                  {r.price && <span className="chip chip-sm">{t(PRICE[r.price] || r.price)}{r.price !== 'gratuit' && r.price !== 'nsp' ? ` ${t('/ mois')}` : ''}</span>}
                  {granted && <span className="chip chip-sm">{r.cm_access === 'beta' ? t('Bêta') : t('Actif')}</span>}
                  {r.notify && <span className="chip chip-sm">{t('À prévenir')}{r.notified_at ? ` ✓` : ''}</span>}
                </div>
                {r.message && <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>« {r.message} »</p>}
                {r.risk && <RiskDetail risk={r.risk} />}
                {(r.risk || !granted) && <div className="row" style={{ gap: 8 }}>
                  {r.risk && (
                    <button type="button" className="btn btn-sm" disabled={busy === r.user_id} onClick={() => markSuspect(r, !r.risk?.suspect)}>
                      {r.risk.suspect ? t('Pas suspect') : t('Marquer suspect')}
                    </button>
                  )}
                  {!granted && <button type="button" className="btn btn-sm btn-danger" disabled={busy === r.user_id} onClick={() => remove(r)}>{t('Retirer')}</button>}
                </div>}
                {rowErr?.id === r.user_id && <Msg kind="err">{rowErr.text}</Msg>}
              </li>
            )
          })}
        </ul>
      )}
      {data && <p className="tiny muted" style={{ margin: 0 }}>IP Geolocation by <a href="https://db-ip.com" target="_blank" rel="noopener">DB-IP</a></p>}
    </div>
  )
}
