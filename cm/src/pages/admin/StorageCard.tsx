// Administration → Quotas, section « Stockage des médias » : quota par défaut, espace occupé face au plafond, courbe
// par jour, dépôts moyens par mois et exceptions par personne (api/src/routers/cm_admin_storage.py). La courbe et la
// taille lisible servent aussi au profil d'une personne.
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  getStorageMonthly, getStorageOverview, getStorageQuotaImpact, getStorageQuotas, getStorageSeries, setStorageDefault,
} from '../../api/admin'
import { confirmDialog } from '../../components/confirm'
import { Icon, Msg, Skeleton } from '../../components/ui'
import {
  STORAGE_DEFAULT_RANGE, STORAGE_RANGES, confirmLoweredQuota, curvePoints, gbInput, parseGb, sizeText, storageTone,
} from '../../core/socle/storage.ts'
import type { AdminStorageMonthly, AdminStorageOverview, AdminStorageQuotaPage, AdminStorageSeries } from '../../core/socle/types.ts'
import { fmtDateTime, num } from '../../format'
import { locale, t } from '../../lib/i18n'
import { Progress, errorText, useAdmin } from './shared'
import { MEDIA_TYPES, MEDIA_TYPE_LABEL, monthlyRows } from './users-logic'

/** Taille lisible et traduite (« 9,5 Go »). */
export const size = (bytes: number | null | undefined) => { const s = sizeText(bytes); return t(s.text, { n: num(s.n) }) }
/** Quota en clair : taille, ou « sans limite » (null ou 0). */
export const quotaSize = (bytes: number | null | undefined) => (bytes ? size(bytes) : t('sans limite'))
/** Avant d'enregistrer un quota de stockage (`userId` : exception d'une personne, sinon quota par défaut) : abaissé et
 *  dépassé par des tiroirs, il n'est enregistré que si la personne confirme. */
export const confirmStorageQuota = (run: ReturnType<typeof useAdmin>, current: number | null | undefined, next: number | null | undefined,
  userId?: number) =>
  confirmLoweredQuota(current, next, () => run(() => getStorageQuotaImpact(next ?? 0, userId)), q => confirmDialog({
    message: t(q.key, { n: num(q.n), over: size(q.bytesOver), days: q.days }),
    confirmLabel: t('Confirmer'), cancelLabel: t('Annuler'), danger: true,
  }))
const dayLabel = (day: string, opts: Intl.DateTimeFormatOptions) => new Date(`${day}T12:00:00`).toLocaleDateString(locale(), opts)

/** Stockage des médias : état global et quota par défaut, courbe, dépôts par mois, exceptions. */
export function StorageSection() {
  const run = useAdmin()
  const [o, setO] = useState<AdminStorageOverview | null>(null)
  const [err, setErr] = useState('')
  const series = useStorageSeries()
  useEffect(() => {
    let alive = true
    run(getStorageOverview).then(d => { if (alive) { setO(d); setErr('') } }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [run])

  return (
    <section className="col" style={{ gap: 12 }} aria-labelledby="storage-head">
      <div className="adm-pf-intro">
        <h2 id="storage-head">{t('Stockage des médias')}</h2>
        <p className="small muted">{t('Fichiers déposés dans cm, en unités binaires : 1 Go = 1024³ octets.')}</p>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {!o && !err && <Skeleton h={120} />}
      {o && <StorageState o={o} onSaved={setO} />}
      <section className="card adm-storage-card" aria-labelledby="storage-curve-head">
        <h3 id="storage-curve-head">{t('Espace occupé par jour')}</h3>
        <StorageCurve {...series} title={t('Espace occupé par jour, tous les tiroirs')} />
      </section>
      <StorageMonthly />
      {o && <StorageExceptions total={o.exceptions} />}
    </section>
  )
}

/** Espace utilisé face au plafond, tiroirs presque pleins et pleins, exceptions, puis le quota par défaut. */
function StorageState({ o, onSaved }: { o: AdminStorageOverview; onSaved: (o: AdminStorageOverview) => void }) {
  const run = useAdmin()
  const [draft, setDraft] = useState(() => gbInput(o.default_quota_bytes))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const bytes = parseGb(draft)
  const changed = bytes !== undefined && (bytes || null) !== (o.default_quota_bytes || null)
  const tone = storageTone(o.percent)

  const save = async () => {
    if (bytes === undefined || !changed) return
    setBusy(true); setErr(''); setOk(false)
    try {
      if (!await confirmStorageQuota(run, o.default_quota_bytes, bytes)) return
      const next = await run(() => setStorageDefault(bytes || null))
      setDraft(gbInput(next.default_quota_bytes)); setOk(true); onSaved(next)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const by = o.default_updated_by

  return (
    <section className="card adm-storage-card" aria-labelledby="storage-state-head">
      <h3 id="storage-state-head" className="sr-only">{t('État du stockage')}</h3>
      <div className="adm-storage-used">
        <span className="small muted">{t('Espace utilisé')}</span>
        <span className="adm-storage-big">
          {o.ceiling_bytes
            ? t('{used} sur {ceiling} ({percent} %)', { used: size(o.used_bytes), ceiling: size(o.ceiling_bytes), percent: o.percent ?? 0 })
            : t('{used} · sans plafond', { used: size(o.used_bytes) })}
        </span>
        {o.ceiling_bytes ? <Progress value={Math.min(o.used_bytes, o.ceiling_bytes)} max={o.ceiling_bytes} tone={tone}
                                     label={t('Espace utilisé : {percent} % du plafond', { percent: o.percent ?? 0 })} /> : null}
        <span className="tiny muted">
          {[o.objects > 1 ? t('{n} fichiers', { n: num(o.objects) }) : t('{n} fichier', { n: o.objects }),
            o.store === 's3' ? t('stockage objet') : t('disque du serveur')].join(' · ')}
        </span>
      </div>
      <dl className="adm-storage-facts">
        <StorageFact label={t('Tiroirs presque pleins')} value={o.drawers_almost_full} warn={o.drawers_almost_full > 0} />
        <StorageFact label={t('Tiroirs pleins')} value={o.drawers_full} warn={o.drawers_full > 0} />
        <StorageFact label={t('Exceptions au quota')} value={o.exceptions} />
      </dl>
      <div className="adm-storage-default">
        <label className="col small" style={{ gap: 6 }}>
          <span className="strong">{t('Quota par défaut d’un tiroir')}</span>
          <span className="adm-storage-gb">
            <input type="text" inputMode="decimal" autoComplete="off" className="input" value={draft} placeholder={t('sans limite')}
                   aria-invalid={bytes === undefined || undefined} aria-describedby="storage-default-hint"
                   onChange={e => { setOk(false); setDraft(e.target.value) }} />
            <span aria-hidden="true">{t('Go')}</span>
          </span>
        </label>
        <button type="button" className="btn btn-primary" disabled={busy || !changed} onClick={save}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
      <p id="storage-default-hint" className="tiny muted">
        {t('En Go ; vide ou 0 = sans limite. Une exception par personne passe avant ce quota.')}
        {o.default_updated_at && ` ${t('Modifié le {date}', { date: fmtDateTime(o.default_updated_at) })}`}
        {by && ` ${t('par {name}', { name: by.name || by.email })}`}
      </p>
      {bytes === undefined && <Msg kind="err">{t('Saisissez un nombre de Go positif (100 000 au plus), ou laissez vide.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {ok && <Msg kind="ok">{t('Quota par défaut enregistré.')}</Msg>}
    </section>
  )
}

function StorageFact({ label, value, warn }: { label: string; value: number; warn?: boolean }) {
  return <div className={warn ? 'warn' : undefined}><dt className="tiny muted">{label}</dt><dd className="strong">{num(value)}</dd></div>
}

/** Série du journal par jour pour la période choisie (90 jours d'abord) ; `userId` : les tiroirs de la personne. */
export function useStorageSeries(userId?: number) {
  const run = useAdmin()
  const [days, setDays] = useState<number>(STORAGE_DEFAULT_RANGE)
  const [data, setData] = useState<AdminStorageSeries | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let alive = true
    run(() => getStorageSeries({ days, user_id: userId }))
      .then(d => { if (alive) { setData(d); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [days, userId, run])
  return { days, setDays, data, err }
}

const W = 600, H = 160

/** Courbe de l'espace occupé (SVG), périodes au choix, et les valeurs de chaque jour dans un tableau dépliable. */
export function StorageCurve({ days, setDays, data, err, title }: ReturnType<typeof useStorageSeries> & { title: string }) {
  const curve = useMemo(() => curvePoints(data?.days ?? [], W, H), [data])
  const list = data?.days ?? []
  const first = list[0], last = list.at(-1)
  const short: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' }
  return (
    <div className="col adm-storage-curve" style={{ gap: 10 }}>
      <div className="chips" role="group" aria-label={t('Période')}>
        {STORAGE_RANGES.map(n => (
          <button key={n} type="button" className="chip" aria-pressed={days === n} onClick={() => setDays(n)}>{t('{n} jours', { n })}</button>
        ))}
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={H} />}
      {data && (
        <>
          <figure className="adm-storage-fig">
            <span className="adm-storage-axis tiny muted" aria-hidden="true"><span>{size(curve.max)}</span><span>{size(0)}</span></span>
            <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={
              last ? t('{title} : {last} le {day}, {max} au plus haut', { title, last: size(last.total_bytes), day: dayLabel(last.day, short), max: size(curve.max) }) : title
            }>
              {curve.points && <polygon points={`0,${H} ${curve.points} ${W},${H}`} className="area" />}
              {curve.points && <polyline points={curve.points} className="line" vectorEffect="non-scaling-stroke" />}
            </svg>
            {first && last && (
              <figcaption className="adm-storage-dates tiny muted"><span>{dayLabel(first.day, short)}</span><span>{dayLabel(last.day, short)}</span></figcaption>
            )}
          </figure>
          <details className="adm-storage-values">
            <summary className="small">{t('Voir les valeurs par jour')}</summary>
            <div className="adm-storage-table">
              <table>
                <caption className="sr-only">{title}</caption>
                <thead>
                  <tr><th scope="col">{t('Jour')}</th><th scope="col">{t('Espace occupé')}</th><th scope="col">{t('Ajouté')}</th><th scope="col">{t('Retiré')}</th></tr>
                </thead>
                <tbody>
                  {[...list].reverse().map(d => (
                    <tr key={d.day}>
                      <th scope="row">{dayLabel(d.day, { day: 'numeric', month: 'short', year: 'numeric' })}</th>
                      <td>{size(d.total_bytes)}</td><td>{d.added_bytes ? size(d.added_bytes) : '—'}</td><td>{d.removed_bytes ? size(d.removed_bytes) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </div>
  )
}

/** Moyenne mensuelle des dépôts par personne qui a déposé, par type de média, sur 12 mois. */
function StorageMonthly() {
  const run = useAdmin()
  const [data, setData] = useState<AdminStorageMonthly | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let alive = true
    run(() => getStorageMonthly({ months: 12 })).then(d => { if (alive) setData(d) }).catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [run])
  const rows = useMemo(() => monthlyRows(data?.items ?? []), [data])
  return (
    <section className="card adm-storage-card" aria-labelledby="storage-month-head">
      <h3 id="storage-month-head">{t('Dépôts moyens par mois')}</h3>
      <p className="tiny muted">{t('Par personne qui a déposé, par type de média ; entre parenthèses, le nombre de personnes.')}</p>
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={80} />}
      {data && rows.length === 0 && <p className="small muted">{t('Aucun dépôt sur la période.')}</p>}
      {rows.length > 0 && (
        <div className="adm-storage-table">
          <table>
            <thead>
              <tr><th scope="col">{t('Mois')}</th>{MEDIA_TYPES.map(m => <th key={m} scope="col">{t(MEDIA_TYPE_LABEL[m])}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r.month}>
                  <th scope="row">{dayLabel(`${r.month}-01`, { month: 'long', year: 'numeric' })}</th>
                  {MEDIA_TYPES.map(m => {
                    const c = r.byType[m]
                    return <td key={m}>{c ? <>{size(c.average_bytes)} <span className="muted">({c.persons})</span></> : '—'}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

/** Exceptions au quota par défaut, recherche et pages de 50 ; chaque personne ouvre son profil, où l'exception se règle. */
function StorageExceptions({ total }: { total: number }) {
  const run = useAdmin()
  const { pathname, search } = useLocation()
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState<AdminStorageQuotaPage | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  useEffect(() => {
    const h = window.setTimeout(() => setQuery(q.trim()), 250)
    return () => window.clearTimeout(h)
  }, [q])
  useEffect(() => {
    let alive = true
    run(() => getStorageQuotas({ q: query || undefined }))
      .then(d => { if (alive) { setPage(d); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [query, total, run])
  const loadMore = async () => {
    if (!page) return
    setMore(true)
    try {
      const d = await run(() => getStorageQuotas({ q: query || undefined, offset: page.items.length }))
      setPage({ ...d, items: [...page.items, ...d.items.filter(x => !page.items.some(y => y.user_id === x.user_id))] })
    } catch (e) { setErr(errorText(e)) } finally { setMore(false) }
  }

  return (
    <section className="card card-flush" aria-labelledby="storage-exc-head">
      <h3 id="storage-exc-head" className="adm-cat-head">{t('Exceptions au quota de stockage')}<span className="adm-count">{page?.total ?? total}</span></h3>
      <div className="adm-users-tools">
        <label className="adm-users-search">
          <Icon name="search" size={16} />
          <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Nom ou e-mail')} aria-label={t('Rechercher une exception')} />
        </label>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {page && page.items.length === 0 && <p className="muted small adm-users-empty">{query ? t('Aucune exception ne correspond.') : t('Aucune exception : le quota par défaut vaut pour tout le monde.')}</p>}
      <ul className="adm-qaccs">
        {page?.items.map(x => (
          <li key={x.user_id} className="adm-storage-exc">
            <span className="col" style={{ gap: 2, minWidth: 0 }}>
              <Link to={`/admin/utilisateurs/${x.user_id}`} state={{ back: pathname + search }} className="strong ellipsis">{x.name || x.email}</Link>
              {x.name && <span className="small muted ellipsis">{x.email}</span>}
              {x.note && <span className="small ellipsis">{x.note}</span>}
            </span>
            <span className="col adm-storage-exc-q" style={{ gap: 2 }}>
              <span className="strong">{quotaSize(x.quota_bytes)}</span>
              <span className="small muted">{t('{used} utilisés', { used: size(x.used_bytes) })}</span>
              {x.set_by && <span className="tiny muted">{t('par {name}', { name: x.set_by.name || x.set_by.email })}</span>}
            </span>
          </li>
        ))}
      </ul>
      {page && page.items.length < page.total && (
        <div className="adm-users-more">
          <button type="button" className="btn btn-sm" disabled={more} onClick={loadMore}>
            {more ? t('Chargement…') : t('Afficher plus ({n} restants)', { n: page.total - page.items.length })}
          </button>
        </div>
      )}
    </section>
  )
}

