// Administration → profil d'une personne, section « Réseaux » : une carte par réseau, avec son accès en Défaut /
// Activé / Désactivé (exception de la fonctionnalité platform_<réseau>), puis, réseau ouvert, les natures qu'il accepte
// (fonctionnalités kind_*, réglées pour la personne et valables sur tous les réseaux) et ses quotas par compte et par 24 h (règle personnelle ; vide = ce qui s'applique sans elle).
// API : GET /api/cm/admin/users/{id}/platforms, PUT …/features/{key}, PUT …/quotas (api/src/routers/cm_admin.py).
import { useState } from 'react'
import { setUserFeature, setUserQuotas } from '../../api/admin'
import { KIND_LABEL } from '../../compose-kinds'
import { PlatformLogo } from '../../components/PlatformLogo'
import { TwitchLogo } from '../../components/TwitchLogo'
import { Msg } from '../../components/ui'
import { t } from '../../i18n'
import { isPlatform } from '../../core/platforms.ts'
import {
  kindScopeText, networkAccessSource, networkQuotaChanges, networkQuotaDraft, networkQuotaFallback, networkQuotaKey, overrideChoice, overrideValue,
  type AdminNetwork, type AdminNetworkKind, type OverrideChoice,
} from '../../core/network-admin.ts'
import { platformFeatureKey } from '../../core/networks.ts'
import type { PostKind } from '../../api'
import { errorText, useAdmin } from './shared'

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)
const CHOICES: [OverrideChoice, string][] = [['default', 'Défaut'], ['on', 'Activé'], ['off', 'Désactivé']]
const KIND_CHOICES: [OverrideChoice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]

export function UserNetworks({ userId, networks, onChanged }: { userId: number; networks: AdminNetwork[]; onChanged: () => Promise<void> }) {
  return (
    <section className="col" style={{ gap: 12 }} aria-labelledby="pf-networks">
      <div className="adm-pf-intro">
        <h2 id="pf-networks">{t('Réseaux')}</h2>
        <p className="small muted">{t('Un réseau fermé n’est plus proposé à la connexion ; ses comptes déjà connectés restent visibles avec leurs statistiques, sans publication.')}</p>
      </div>
      <div className="adm-pf-apps">
        {networks.map(n => <NetworkCard key={n.platform} userId={userId} n={n} networks={networks} onChanged={onChanged} />)}
      </div>
    </section>
  )
}

function NetworkLogo({ platform }: { platform: string }) {
  if (platform === 'twitch') return <TwitchLogo size={20} />
  return isPlatform(platform) ? <PlatformLogo platform={platform} size={20} /> : null
}

function NetworkCard({ userId, n, networks, onChanged }: {
  userId: number; n: AdminNetwork; networks: AdminNetwork[]; onChanged: () => Promise<void>
}) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const choice = overrideChoice(n.access.user_override)
  const put = async (key: string, enabled: boolean | null) => {
    setBusy(true); setErr('')
    try { await run(() => setUserFeature(userId, key, enabled)); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <section className="card adm-pf-app" aria-labelledby={`pf-net-${n.platform}`} aria-busy={busy || undefined}>
      <div className="adm-pf-app-head">
        <div className="row-nw" style={{ gap: 8, minWidth: 0 }}>
          <NetworkLogo platform={n.platform} />
          <div className="col" style={{ gap: 2, minWidth: 0 }}>
            <h3 id={`pf-net-${n.platform}`}>{n.label}</h3>
            <span className="tiny muted">{`${t(n.access.effective ? 'Activé' : 'Désactivé')} · ${t(networkAccessSource(n.access))}`}</span>
          </div>
        </div>
      </div>
      <div className="adm-tri" role="group" aria-label={t('Accès à {network}', { network: n.label })}>
        {CHOICES.map(([v, l]) => (
          <button key={v} type="button" aria-pressed={choice === v} disabled={busy}
                  onClick={() => { if (v !== choice) put(platformFeatureKey(n.platform), overrideValue(v)) }}>{t(l)}</button>
        ))}
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {!n.access.effective ? (
        <p className="small muted adm-pf-off">{t('Réseau fermé : ses natures et ses quotas ne servent pas tant qu’il reste fermé.')}</p>
      ) : (
        <>
          {n.kinds.length > 0 && (
            <ul className="adm-pf-feats" aria-label={t('Natures permises sur {network}', { network: n.label })}>
              {n.kinds.map(k => (
                <KindLine key={k.kind} k={k} networks={networks} disabled={busy}
                          onPick={c => { if (k.feature_key) put(k.feature_key, overrideValue(c)) }} />
              ))}
            </ul>
          )}
          {n.quotas.length > 0 && <NetworkQuotas userId={userId} n={n} onChanged={onChanged} />}
        </>
      )}
    </section>
  )
}

function KindLine({ k, networks, disabled, onPick }: {
  k: AdminNetworkKind; networks: AdminNetwork[]; disabled: boolean; onPick: (c: OverrideChoice) => void
}) {
  const name = kindLabel(k.kind)
  const c = overrideChoice(k.user_override)
  const [scope, scopeVars] = k.feature_key ? kindScopeText(networks, k.feature_key) : ['', {}]
  return (
    <li className="adm-pf-feat">
      <span className="adm-pf-feat-top">
        <span className="strong">{name}</span>
        <span className={`adm-pf-state${k.effective ? ' on' : ''}`}>{t(k.effective ? 'Activée' : 'Désactivée')}</span>
      </span>
      {k.feature_key ? (
        <>
          <div className="adm-tri" role="group" aria-label={name}>
            {KIND_CHOICES.map(([v, l]) => (
              <button key={v} type="button" aria-pressed={c === v} disabled={disabled} onClick={() => { if (v !== c) onPick(v) }}>{t(l)}</button>
            ))}
          </div>
          <span className="tiny muted">{t(scope, scopeVars)}</span>
        </>
      ) : <span className="tiny muted">{t('Toujours permise')}</span>}
    </li>
  )
}

/** Quotas du réseau : règle personnelle par nature, enregistrées ensemble. */
function NetworkQuotas({ userId, n, onChanged }: { userId: number; n: AdminNetwork; onChanged: () => Promise<void> }) {
  const run = useAdmin()
  const before = networkQuotaDraft([n])
  const [draft, setDraft] = useState(before)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const changes = networkQuotaChanges(before, draft)
  const save = async () => {
    if (!changes?.length) return
    setBusy(true); setErr('')
    try { await run(() => setUserQuotas(userId, changes)); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      <h4 className="small strong" style={{ margin: 0 }}>{t('Quotas par compte, sur 24 h')}</h4>
      <ul className="adm-pf-qrows">
        {n.quotas.map(q => {
          const key = networkQuotaKey(n.platform, q.kind)
          const [fallback, vars] = networkQuotaFallback(q)
          return (
            <li key={q.kind} className="adm-pf-q-mine small" style={{ padding: '6px 0' }}>
              <span className="strong" style={{ color: 'var(--text)' }}>{kindLabel(q.kind)}</span>
              <input type="number" min={0} step={1} inputMode="numeric" className="input" value={draft[key] ?? ''}
                     placeholder={t(fallback, vars)} aria-label={t('Règle personnelle : {kind}', { kind: kindLabel(q.kind) })}
                     onChange={e => setDraft(d => ({ ...d, [key]: e.target.value }))} />
              <span className="muted">{t('/ 24 h')}</span>
            </li>
          )
        })}
      </ul>
      {changes === null && <Msg kind="err">{t('Une règle doit être un nombre entier positif, ou vide.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-pf-save">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || !changes?.length} onClick={save}>
          {busy ? t('Enregistrement…') : t('Enregistrer les quotas')}
        </button>
      </div>
    </div>
  )
}
