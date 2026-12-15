// Liste d'attente (réservée au superadmin, onglet « Liste d'attente » de /admin/utilisateurs ; `embedded` : sans son
// en-tête), en deux vues gardées dans l'adresse (`?vue=stats`) : « Inscrits » (exports, filtres, recherche, puis la
// liste de BetaAdminList.tsx) et « Statistiques » (BetaAdminStats.tsx). Ce fichier tient l'état, les appels et les
// actions : accès bêta, « Marquer suspect », « Retirer » (compte et place supprimés sans e-mail), e-mail d'ouverture.
// Pays et ville du relevé viennent de DB-IP Lite (CC BY 4.0) : attribution sous la liste.
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError } from '../../../lib/api'
import { getBetaAdmin, notifyOpening, removeBetaUser, setBetaAccess, setBetaSuspect, type BetaAdmin as Data, type BetaRow } from '../api'
import BetaAdminList, { type RowActions } from './BetaAdminList'
import BetaAdminStats from './BetaAdminStats'
import {
  filterCounts, removeRefusal, toggleId, viewFromParams, withoutRow, withRisk, type WaitlistFilter, type WaitlistView,
} from './beta-admin-logic'
import { Empty, Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import '../../../ui/launch.css'

const FILTERS: [WaitlistFilter, string][] = [['', 'Tous'], ['waiting', 'En attente'], ['android', 'Android'], ['beta', 'Bêta'], ['suspect', 'Suspects']]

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
  const view = viewFromParams(params)
  const setView = (v: WaitlistView) => setParams(p => { const n = new URLSearchParams(p); if (v === 'stats') n.set('vue', 'stats'); else n.delete('vue'); return n }, { replace: true })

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
        <Seg<WaitlistView> label={t('Liste d’attente')} value={view} onChange={setView}
                           options={[['list', counts?.[''] != null ? t('Inscrits · {n}', { n: counts[''] }) : t('Inscrits')], ['stats', t('Statistiques')]]} />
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
            <div className="chips adm-users-chips" role="group" aria-label={t('Filtre')}>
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
          ) : <BetaAdminList rows={data.rows} open={open} onToggle={toggle} act={act} />}
          {data && <p className="tiny muted adm-wl-credit">IP Geolocation by <a href="https://db-ip.com" target="_blank" rel="noopener">DB-IP</a></p>}
        </section>
      ) : <BetaAdminStats data={data} notifying={busy === 'notify'} onNotify={notify} />}
    </div>
  )
}
