// Administration → Quotas des comptes (/admin/quotas) : tous les comptes connectés, les plus proches de leur quota
// d'abord, avec une pastille par nature (utilisé / quota sur 24 h glissantes) et un lien vers le profil du
// propriétaire, où se règlent ses quotas personnels. Recherche et filtres dans l'adresse. « Règles globales » ouvre
// les réglages : limites connues des plateformes, puis une règle par nature × plateforme (tableau sur ordinateur,
// sections dépliables sur téléphone). API : GET et PUT /api/cm/admin/quotas (api/src/cm/apps/admin/admin/router.py).
// Sous les comptes, le stockage des médias (StorageCard.tsx).
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { PLATFORM_LABEL, type Platform, type PostKind } from '../../../lib/api'
import { type AdminQuotas, type QuotaAccount, type QuotaSettings } from '../../../lib/admin-public-api'
import { getAdminQuotas, setGlobalQuotas } from '../api'
import { KIND_LABEL } from '../../../core/apps/content/composer/post-kinds.ts'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { AdminHead, errorText, useAdmin } from '../shared'
import { UsersTabs } from './Users'
import { StorageSection } from './StorageCard'
import {
  globalDraft, parseQuotasQuery, quotaKey, quotaSourceText, quotaText, quotaTone, quotasQueryString, rulesDiff,
} from './users-logic'

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)
const platformLabel = (p: string) => PLATFORM_LABEL[p as Platform] || p

export default function AdminQuotas() {
  const run = useAdmin()
  const [sp, setSp] = useSearchParams()
  const qy = useMemo(() => parseQuotasQuery(sp), [sp])
  const [q, setQ] = useState(qy.q)
  const [data, setData] = useState<AdminQuotas | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const [open, setOpen] = useState(false)

  const go = (next: Partial<typeof qy>) => setSp(quotasQueryString({ ...qy, ...next }), { replace: true })
  useEffect(() => {
    if (q.trim() === qy.q) return
    const h = window.setTimeout(() => setSp(quotasQueryString({ ...qy, q }), { replace: true }), 250)
    return () => window.clearTimeout(h)
  }, [q, qy, setSp])
  useEffect(() => {
    let alive = true
    run(() => getAdminQuotas({ ...qy, q: qy.q || undefined }))
      .then(d => { if (alive) { setData(d); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [qy, run])

  const loadMore = async () => {
    if (!data) return
    setMore(true)
    try {
      const d = await run(() => getAdminQuotas({ ...qy, q: qy.q || undefined, offset: data.accounts.items.length }))
      setData({ ...d, accounts: { ...d.accounts, items: [...data.accounts.items, ...d.accounts.items] } })
    } catch (e) { setErr(errorText(e)) } finally { setMore(false) }
  }
  const reload = () => run(() => getAdminQuotas({ ...qy, q: qy.q || undefined })).then(setData).catch(e => setErr(errorText(e)))

  const accounts = data?.accounts
  return (
    <div className="col" style={{ gap: 18 }}>
      <AdminHead title={t('Quotas des comptes')} action={
        <button type="button" className="btn" aria-expanded={open} aria-controls="quota-rules" onClick={() => setOpen(o => !o)}>
          <Icon name="settings" size={18} />{t('Règles globales')}
        </button>
      } />
      <UsersTabs tab="quotas" />
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !err && <Skeleton h={120} n={3} />}
      {data && open && <Rules settings={data} onClose={() => setOpen(false)} onSaved={reload} />}
      {data && accounts && (
        <section className="card card-flush" aria-labelledby="quota-head">
          <h2 id="quota-head" className="adm-cat-head">{t('Comptes connectés')}<span className="adm-count">{accounts.total}</span></h2>
          <p className="small muted adm-users-intro">{t('Utilisé / quota sur 24 h glissantes, par type de contenu.')}</p>
          <div className="adm-users-tools">
            <label className="adm-users-search">
              <Icon name="search" size={16} />
              <input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Compte ou personne')} aria-label={t('Rechercher un compte')} />
            </label>
            <div className="chips adm-users-chips" role="group" aria-label={t('Filtres')}>
              {data.platforms.map(p => (
                <button key={p.platform} type="button" className="chip" aria-pressed={qy.platform === p.platform}
                        onClick={() => go({ platform: qy.platform === p.platform ? null : p.platform })}>{p.label}</button>
              ))}
              <button type="button" className="chip" aria-pressed={qy.near} onClick={() => go({ near: !qy.near })}>{t('80 % et plus')}</button>
              <button type="button" className="chip" aria-pressed={qy.personal} onClick={() => go({ personal: !qy.personal })}>{t('Règle personnelle')}</button>
            </div>
          </div>
          {accounts.items.length === 0 && <p className="muted small adm-users-empty">{t('Aucun compte ne correspond.')}</p>}
          <ul className="adm-qaccs">
            {accounts.items.map(a => <li key={`${a.platform}-${a.id}`}><AccountRow a={a} /></li>)}
          </ul>
          {accounts.items.length < accounts.total && (
            <div className="adm-users-more">
              <button type="button" className="btn btn-sm" disabled={more} onClick={loadMore}>
                {more ? t('Chargement…') : t('Afficher plus ({n} restants)', { n: accounts.total - accounts.items.length })}
              </button>
            </div>
          )}
          <p className="tiny muted adm-qlegend">
            {t('Vert : sous 80 % · orange : 80 % et plus · rouge : atteint · gris : sans limite. Clic sur la personne : son profil, où se règlent ses quotas personnels.')}
          </p>
        </section>
      )}
      <StorageSection />
    </div>
  )
}

/** Un compte : plateforme, nom, propriétaire (lien vers son profil) et une pastille par nature. */
function AccountRow({ a }: { a: QuotaAccount }) {
  const { pathname, search } = useLocation()
  return (
    <div className="adm-qacc">
      <span className="adm-qacc-id">
        <span className="adm-qacc-logo"><PlatformLogo platform={a.platform} size={22} title /></span>
        <span className="col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{a.name}</span>
          {a.owner
            ? <Link to={`/admin/utilisateurs/${a.owner.id}`} state={{ back: pathname + search }} className="small ellipsis">{a.owner.name || a.owner.email}</Link>
            : <span className="small muted">{t('Sans propriétaire')}</span>}
        </span>
      </span>
      <span className="adm-qkinds">
        {a.kinds.map(k => {
          const [text, vars] = quotaText(k)
          return (
            <span key={k.kind} className={`adm-qkind ${quotaTone(k)}`} title={`${kindLabel(k.kind)} : ${t(quotaSourceText(k))}`}>
              <span>{kindLabel(k.kind)}</span><b>{t(text, vars)}</b>
            </span>
          )
        })}
      </span>
    </div>
  )
}

/** Limites propres aux plateformes, en une ligne chacune. */
function knownLimits(s: QuotaSettings): string[] {
  const out = [t('cm : {n} publications / 24 h par espace', { n: s.cm_daily_posts.max })]
  for (const p of s.platforms) {
    if (p.known_limit?.per === 'space' && p.known_limit.max != null) out.push(t('{platform} : {n} envois / 24 h par espace', { platform: p.label, n: p.known_limit.max }))
  }
  const checked = s.platforms.filter(p => p.known_limit?.per === 'checked_on_send').map(p => p.label)
  if (checked.length) out.push(t('{platforms} : quota de la plateforme vérifié à l’envoi', { platforms: checked.join(', ') }))
  return out
}

/** Réglages des règles globales : une par nature × plateforme ; vide = sans limite. */
function Rules({ settings, onClose, onSaved }: { settings: QuotaSettings; onClose: () => void; onSaved: () => void }) {
  const run = useAdmin()
  const [before, setBefore] = useState(() => globalDraft(settings.rules))
  const [draft, setDraft] = useState(before)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const diff = rulesDiff(before, draft)
  const kinds = settings.kinds.filter(k => settings.platforms.some(p => p.kinds.includes(k)))
  const set = (key: string, v: string) => { setOk(false); setDraft(d => ({ ...d, [key]: v })) }

  const save = async () => {
    if (!diff?.length) return
    setBusy(true); setErr(''); setOk(false)
    try {
      const next = await run(() => setGlobalQuotas(diff))
      const fresh = globalDraft(next.rules)
      setBefore(fresh); setDraft(fresh); setOk(true); onSaved()
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const field = (platform: string, kind: string, label: string) => {
    const key = quotaKey(platform, kind)
    return (
      <input type="number" min={0} step={1} inputMode="numeric" className="input adm-qrule-input" value={draft[key] ?? ''}
             placeholder="—" aria-label={label} onChange={e => set(key, e.target.value)} />
    )
  }

  return (
    <section id="quota-rules" className="card adm-qrules" aria-labelledby="quota-rules-head">
      <div className="col" style={{ gap: 4 }}>
        <h2 id="quota-rules-head" className="adm-qrules-title">{t('Réglages : règles globales par compte et par 24 h')}</h2>
        <span className="small muted">{t('Vide = sans limite · s’applique à tout le monde · une règle personnelle ne peut que baisser la limite')}</span>
      </div>
      <div className="adm-qlimits">
        {knownLimits(settings).map(l => <span key={l} className="adm-qlimit small">{l}</span>)}
      </div>
      <div className="adm-qrules-phone">
        {settings.platforms.map(p => (
          <details key={p.platform} className="adm-qrules-pf">
            <summary><PlatformLogo platform={p.platform} size={18} />{p.label}</summary>
            {p.kinds.map(k => (
              <label key={k} className="adm-qrules-row small">
                <span>{kindLabel(k)}</span>
                {field(p.platform, k, t('{kind} sur {platform}', { kind: kindLabel(k), platform: p.label }))}
              </label>
            ))}
          </details>
        ))}
      </div>
      <div className="adm-qrules-desk">
        <table>
          <thead>
            <tr>
              <th scope="col">{t('Nature')}</th>
              {settings.platforms.map(p => (
                <th key={p.platform} scope="col"><span className="row-nw" style={{ gap: 6 }}><PlatformLogo platform={p.platform} size={16} />{p.label}</span></th>
              ))}
            </tr>
          </thead>
          <tbody>
            {kinds.map(k => (
              <tr key={k}>
                <th scope="row">{kindLabel(k)}</th>
                {settings.platforms.map(p => (
                  <td key={p.platform}>
                    {p.kinds.includes(k)
                      ? field(p.platform, k, t('{kind} sur {platform}', { kind: kindLabel(k), platform: platformLabel(p.platform) }))
                      : <span className="muted"><span aria-hidden="true">—</span><span className="sr-only">{t('Non disponible')}</span></span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {diff === null && <Msg kind="err">{t('Une règle doit être un nombre entier positif, ou vide.')}</Msg>}
      {ok && <Msg kind="ok">{t('Règles globales enregistrées.')}</Msg>}
      <div className="adm-qrules-btns">
        <button type="button" className="btn" onClick={onClose}>{t('Fermer')}</button>
        <button type="button" className="btn btn-primary" disabled={busy || !diff?.length} onClick={save}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
    </section>
  )
}
