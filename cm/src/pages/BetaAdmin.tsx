// Bêta et lancement (réservé au superadmin, /admin/beta) : la liste d'attente, l'accès bêta donné un par un
// (e-mail de bienvenue, lien du test Android), la liste des adresses à coller dans la Play Console, et
// l'e-mail d'ouverture. Les interrupteurs eux-mêmes sont dans le .env de l'API (CM_APP_AVAILABLE…) : la page
// les dit en clair, les noms des variables restent sous « Pour le développeur ».
import { useEffect, useState } from 'react'
import { ApiError, getBetaAdmin, notifyOpening, setBetaAccess, type BetaAdmin as Data, type BetaRow } from '../api'
import { PlatformLogo } from '../components/PlatformLogo'
import { waitlistFirstName } from '../waitlist-logic'
import JourneyFunnel from './JourneyFunnel'
import { Empty, Msg, Seg, Skeleton } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { useSession } from '../session'
import { getLang, t } from '../i18n'
import '../launch.css'

type Only = '' | 'waiting' | 'android' | 'beta'
const ACCOUNTS: Record<string, string> = { '1': '1 compte', '2-5': '2 à 5 comptes', '6-20': '6 à 20 comptes', '20+': 'Plus de 20 comptes' }
const PRICE: Record<string, string> = { gratuit: 'Gratuit seulement', '0-5': 'Moins de 5 €', '5-10': '5 à 10 €', '10-20': '10 à 20 €', '20-50': '20 à 50 €', '50+': 'Plus de 50 €', nsp: 'Prix : ne sait pas' }
const ROLE: Record<string, string> = { cm: 'Community manager', createur: 'Créateur ou créatrice', agence: 'Agence', marque: 'Marque', autre: 'Autre' }

const day = (iso: string | null) => {
  if (!iso) return ''
  try { return new Intl.DateTimeFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(iso)) } catch { return '' }
}

export default function BetaAdmin() {
  const { me } = useSession()
  const [data, setData] = useState<Data | null>(null)
  const [only, setOnly] = useState<Only>('')
  const [q, setQ] = useState('')
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState<number | 'notify' | null>(null)

  const load = async () => {
    try { setData(await getBetaAdmin({ q: q.trim() || undefined, only: only || undefined })); setErr('') }
    catch (e) { setErr((e as ApiError).message) }
  }
  useEffect(() => { const h = window.setTimeout(load, q ? 250 : 0); return () => window.clearTimeout(h) }, [only, q]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!me?.is_superadmin) return <Empty title={t('Réservé à l’administration')} icon="shield" />

  const grant = async (r: BetaRow, access: 'beta' | null) => {
    setBusy(r.user_id); setInfo('')
    try {
      await setBetaAccess(r.user_id, access)
      setInfo(access ? t('Accès bêta donné à {email} : e-mail de bienvenue envoyé.', { email: r.email }) : t('Accès retiré à {email}.', { email: r.email }))
      await load()
    } catch (e) { setErr((e as ApiError).message) } finally { setBusy(null) }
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
      <div className="page-head adm-head">
        <div className="adm-head-text">
          <h1>{t('Bêta et lancement')}</h1>
          <p>{t('Liste d’attente, accès bêta donnés un par un, ouverture au public et maintenance.')}</p>
        </div>
      </div>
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
          <div className="kpi"><div className="kpi-label">{t('Inscrits sur la liste')}</div><div className="kpi-value">{s.total}</div></div>
          {/* s.android : volontaires (accès bêta ou non) ; s.android_beta : ceux de « Adresses Google Play » à inviter. */}
          <div className="kpi"><div className="kpi-label">{t('Volontaires pour l’app Android')}</div><div className="kpi-value">{s.android}</div>
            <div className="kpi-sub">{t('{n} à inviter (12 minimum pour Google Play)', { n: s.android_beta ?? 0 })}</div></div>
          <div className="kpi"><div className="kpi-label">{t('Accès bêta donnés')}</div><div className="kpi-value">{s.beta}</div></div>
          <div className="kpi"><div className="kpi-label">{t('À prévenir à l’ouverture')}</div><div className="kpi-value">{s.to_notify}</div></div>
        </> : <Skeleton h={104} n={4} />}
      </div>

      <div className="adm-beta-grid">
      <JourneyFunnel />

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
             options={[['', t('Tous')], ['waiting', t('En attente')], ['android', t('Android')], ['beta', t('Bêta')]]} />
        <div className="adm-toolbar-search">
          <input className="input" style={{ minHeight: 44, fontSize: 15 }} type="search" value={q} onChange={e => setQ(e.target.value)}
                 placeholder={t('E-mail, nom ou pseudo')} aria-label={t('Rechercher')} />
        </div>
      </div>

      {err && <Msg kind="err">{err}</Msg>}
      {info && <Msg kind="ok">{info}</Msg>}

      {!data ? <Skeleton h={90} n={4} /> : data.rows.length === 0 ? (
        <Empty title={t('Personne pour l’instant')} icon="users">{t('Les inscrits apparaissent ici dès qu’ils remplissent leur profil bêta.')}</Empty>
      ) : (
        <ul className="col" style={{ listStyle: 'none', margin: 0, padding: 0, gap: 10 }}>
          {data.rows.map(r => {
            const granted = r.cm_access === 'beta' || r.cm_access === 'actif'
            return (
              <li key={r.user_id} className="card col adm-person" style={{ gap: 10 }}>
                <div className="adm-person-head">
                  <span className="adm-avatar" aria-hidden="true">{(waitlistFirstName(r, null) || r.email).slice(0, 1).toUpperCase()}</span>
                  <div className="col" style={{ gap: 2, flex: 1, minWidth: 0 }}>
                    <strong className="ellipsis">{waitlistFirstName(r, null) || <span className="muted">{t('Sans prénom')}</span>}</strong>
                    <span className="small muted ellipsis">{r.email}</span>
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
                <div className="lw-handles small">
                  {r.instagram && <a href={`https://www.instagram.com/${r.instagram}/`} target="_blank" rel="noopener"><span><PlatformLogo platform="instagram" size={16} />@{r.instagram}</span></a>}
                  {r.tiktok && <a href={`https://www.tiktok.com/@${r.tiktok}`} target="_blank" rel="noopener"><span><PlatformLogo platform="tiktok" size={16} />@{r.tiktok}</span></a>}
                  {r.youtube && <a href={r.youtube.startsWith('@') ? `https://www.youtube.com/${r.youtube}` : (r.youtube.startsWith('http') ? r.youtube : `https://${r.youtube}`)} target="_blank" rel="noopener"><span><PlatformLogo platform="youtube" size={16} />{r.youtube}</span></a>}
                  {r.android && <span className="chip chip-sm" style={{ background: 'color-mix(in srgb, #34A853 16%, transparent)' }}>{t('Android')} · {r.play_email}</span>}
                  {r.price && <span className="chip chip-sm">{t(PRICE[r.price] || r.price)}{r.price !== 'gratuit' && r.price !== 'nsp' ? ` ${t('/ mois')}` : ''}</span>}
                  {granted && <span className="chip chip-sm">{r.cm_access === 'beta' ? t('Bêta') : t('Actif')}</span>}
                  {!r.filled_at && <span className="chip chip-sm">{t('Profil non rempli')}</span>}
                  {r.notify && <span className="chip chip-sm">{t('À prévenir')}{r.notified_at ? ` ✓` : ''}</span>}
                </div>
                {r.message && <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>« {r.message} »</p>}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
