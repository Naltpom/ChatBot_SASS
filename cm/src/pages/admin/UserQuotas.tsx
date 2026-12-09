// Administration → profil d'une personne, onglet « Quotas » : grille des règles personnelles (réseau ouvert × nature,
// par compte et par 24 h ; vide = ce qui s'applique sans elle), un seul Enregistrer pour les cases changées, et
// l'utilisation sur 24 h de chaque compte connecté, en lecture seule. Le brouillon vit ici : il survit au changement
// d'onglet et au rechargement des réseaux.
// API : PUT /api/cm/admin/users/{id}/quotas (api/src/routers/cm_admin.py).
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL, type PostKind } from '../../api'
import { setUserQuotas, type AdminProfile, type QuotaAccount } from '../../api/admin'
import { KIND_LABEL } from '../../compose-kinds'
import { PlatformLogo } from '../../components/PlatformLogo'
import { Msg } from '../../components/ui'
import { t } from '../../i18n'
import { networkQuotaGrid, quotaRuleDraft } from '../../core/admin-profile.ts'
import { networkQuotaChanges, networkQuotaFallback, networkQuotaKey, type AdminNetwork } from '../../core/network-admin.ts'
import { Progress, errorText, useAdmin } from './shared'
import { NetworkLogo } from './UserNetworks'
import { parseLimit, quotaSourceText, quotaText, quotaTone } from './users-logic'

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)

/** `fallback` : chargement des réseaux, ou leur erreur avec « Réessayer » (au-dessus de la dernière grille reçue). */
export function UserQuotas({ p, networks, fallback, onSaved }: {
  p: AdminProfile; networks: AdminNetwork[] | null; fallback: ReactNode; onSaved: (next: AdminProfile) => void
}) {
  return (
    <div className="adm-pf-duo">
      <section className="card card-flush adm-pf-box" aria-labelledby="pf-q-rules">
        <div className="adm-pf-box-head">
          <h2 id="pf-q-rules">{t('Règles personnelles')}</h2>
          <p className="tiny muted">{t('Par compte, sur 24 h · vide =')} <Link to="/admin/quotas">{t('règle globale')}</Link></p>
        </div>
        {fallback && <div className="adm-pf-box-body">{fallback}</div>}
        {networks && <RulesGrid p={p} networks={networks} onSaved={onSaved} />}
      </section>
      <Usage accounts={p.accounts} />
    </div>
  )
}

function RulesGrid({ p, networks, onSaved }: { p: AdminProfile; networks: AdminNetwork[]; onSaved: (next: AdminProfile) => void }) {
  const run = useAdmin()
  const before = quotaRuleDraft(p.quota_rules)
  const [draft, setDraft] = useState(before)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const grid = networkQuotaGrid(networks)
  // Seules les cases affichées partent : une case d'un réseau fermé depuis la saisie ne s'enverrait pas à l'aveugle.
  const shown = new Set(grid.rows.flatMap(r => r.cells.flatMap(c => (c ? [networkQuotaKey(r.network.platform, c.kind)] : []))))
  const changes = networkQuotaChanges(before, Object.fromEntries(Object.entries(draft).filter(([k]) => shown.has(k))))

  const save = async () => {
    if (!changes?.length) return
    setBusy(true); setErr(''); setOk(false)
    try {
      const next = await run(() => setUserQuotas(p.id, changes))
      setDraft(quotaRuleDraft(next.quota_rules)); setOk(true); onSaved(next)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }

  if (!grid.rows.length) return <p className="small muted adm-pf-box-body">{t('Aucun réseau ouvert.')}</p>
  return (
    <>
      <div className="adm-pf-scroll">
        <table className="adm-pf-table adm-pf-grid">
          <thead>
            <tr><th scope="col">{t('Réseau')}</th>{grid.columns.map(k => <th key={k} scope="col">{kindLabel(k)}</th>)}</tr>
          </thead>
          <tbody>
            {grid.rows.map(({ network: n, cells }) => (
              <tr key={n.platform}>
                <th scope="row"><span className="adm-pf-net"><NetworkLogo platform={n.platform} />{n.label}</span></th>
                {cells.map((q, i) => {
                  if (!q) return <td key={grid.columns[i]} className="muted">—</td>
                  const key = networkQuotaKey(n.platform, q.kind)
                  const [fallback, vars] = networkQuotaFallback(q)
                  return (
                    <td key={q.kind}>
                      <input type="text" inputMode="numeric" autoComplete="off" className="input adm-pf-qin" value={draft[key] ?? ''}
                             placeholder={t(fallback, vars)} aria-invalid={parseLimit(draft[key]) === undefined}
                             aria-label={t('Règle personnelle : {network}, {kind}', { network: n.label, kind: kindLabel(q.kind) })}
                             onChange={e => { setOk(false); setDraft(d => ({ ...d, [key]: e.target.value })) }} />
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="adm-pf-box-foot">
        <span className="tiny muted">{t('— : nature non acceptée par le réseau')}</span>
        <button type="button" className="btn btn-primary" disabled={busy || !changes?.length} onClick={save}>
          {busy ? t('Enregistrement…') : t('Enregistrer')}
        </button>
      </div>
      {(changes === null || err || ok) && (
        <div className="adm-pf-box-body">
          {changes === null && <Msg kind="err">{t('Une règle doit être un nombre entier positif, ou vide.')}</Msg>}
          {err && <Msg kind="err">{err}</Msg>}
          {ok && <Msg kind="ok">{t('Quotas enregistrés.')}</Msg>}
        </div>
      )}
    </>
  )
}

/** Utilisation sur 24 h de chaque compte connecté : lecture seule, une ligne par nature. */
function Usage({ accounts }: { accounts: QuotaAccount[] }) {
  const n = accounts.length
  return (
    <section className="card card-flush adm-pf-box" aria-labelledby="pf-q-usage">
      <div className="adm-pf-box-head">
        <h2 id="pf-q-usage">{t('Utilisation sur 24 h')}</h2>
        {n > 0 && <p className="tiny muted">{n > 1 ? t('{n} comptes connectés', { n }) : t('1 compte connecté')}</p>}
      </div>
      {n === 0 ? <p className="small muted adm-pf-box-body">{t('Aucun compte connecté.')}</p> : (
        <div className="adm-pf-scroll">
          <table className="adm-pf-table">
            <thead>
              <tr><th scope="col">{t('Compte')}</th><th scope="col">{t('Nature')}</th><th scope="col">{t('Utilisé / quota')}</th><th scope="col">{t('Source')}</th></tr>
            </thead>
            {accounts.map(a => <AccountUsage key={`${a.platform}-${a.id}`} a={a} />)}
          </table>
        </div>
      )}
    </section>
  )
}

function AccountUsage({ a }: { a: QuotaAccount }) {
  const account = (
    <th scope="rowgroup" rowSpan={Math.max(1, a.kinds.length)}>
      <span className="adm-pf-net"><PlatformLogo platform={a.platform} size={20} /><span className="ellipsis">{a.name}</span></span>
      <span className="sr-only"> · {PLATFORM_LABEL[a.platform] || a.platform}</span>
    </th>
  )
  if (!a.kinds.length) return <tbody><tr>{account}<td colSpan={3} className="muted">—</td></tr></tbody>
  return (
    <tbody>
      {a.kinds.map((k, i) => {
        const [text, vars] = quotaText(k)
        return (
          <tr key={k.kind}>
            {i === 0 && account}
            <td>{kindLabel(k.kind)}</td>
            <td>
              <span className="adm-pf-used">
                <Progress value={k.limit ? Math.min(k.used, k.limit) : k.limit === 0 ? 1 : 0} max={k.limit || 1} tone={quotaTone(k)}
                          label={t('{kind} : {used} utilisés', { kind: kindLabel(k.kind), used: k.used })} />
                <span className="small">{t(text, vars)}</span>
              </span>
            </td>
            <td className="adm-pf-src">{t(quotaSourceText(k))}</td>
          </tr>
        )
      })}
    </tbody>
  )
}
