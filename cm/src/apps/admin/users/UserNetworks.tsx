// Administration → profil d'une personne, onglet « Réseaux et natures » : tableau des accès (Défaut / Activé /
// Désactivé, exception de la fonctionnalité platform_<réseau>, avec les natures que chaque réseau accepte) et tableau
// des natures (fonctionnalités kind_*, réglées pour la personne et valables sur chaque réseau qui les accepte). Les
// natures viennent du profil : elles restent réglables quand la liste des réseaux ne se charge pas. « MCP disponible »
// allumé : une colonne MCP de plus dans chaque tableau, réglée à part (McpCell).
// API : GET /api/cm/admin/users/{id}/platforms, PUT …/features/{key}[?channel=mcp] (api/src/cm/apps/admin/admin/router.py).
import { useState, type ReactNode } from 'react'
import { type ProfileApp, type ProfileFeature } from '../../../lib/admin-public-api'
import { setUserFeature, setUserMcpFeature } from '../api'
import { KIND_LABEL } from '../../../core/apps/content/composer/post-kinds.ts'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { TwitchLogo } from '../../espace/accounts'
import { Msg } from '../../../ui/ui'
import { getLang, t } from '../../../lib/i18n'
import { kindFeatures } from '../../../core/apps/admin/users/admin-profile.ts'
import { isPlatform } from '../../../core/socle/platforms.ts'
import {
  kindNetworkLabels, networkAccessSource, overrideChoice, overrideValue, type AdminNetwork, type OverrideChoice,
} from '../../../core/socle/network-admin.ts'
import { platformFeatureKey } from '../../../core/socle/networks.ts'
import type { PostKind } from '../../../lib/api'
import { errorText, useAdmin } from '../shared'
import { McpCell } from './McpCell'
import { featureLabel } from './users-logic'

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)
const ACCESS_CHOICES: [OverrideChoice, string][] = [['default', 'Défaut'], ['on', 'Activé'], ['off', 'Désactivé']]
const KIND_CHOICES: [OverrideChoice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]

/** `fallback` : chargement des réseaux, ou leur erreur avec « Réessayer » (au-dessus de la dernière liste reçue) ;
 *  `mcp` : « MCP disponible » allumé pour la personne. */
export function UserNetworks({ userId, apps, networks, mcp, fallback, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; mcp: boolean; fallback: ReactNode; onChanged: () => Promise<void>
}) {
  return (
    <div className="adm-pf-duo">
      <section className="card card-flush adm-pf-box" aria-labelledby="pf-net-access">
        <div className="adm-pf-box-head">
          <h2 id="pf-net-access">{t('Accès aux réseaux')}</h2>
          <p className="tiny muted">{t('Un réseau fermé n’est plus proposé à la connexion ; ses comptes déjà connectés restent visibles avec leurs statistiques, sans publication.')}</p>
        </div>
        {fallback && <div className="adm-pf-box-body">{fallback}</div>}
        {networks && (
          <div className="adm-pf-scroll">
            <table className="adm-pf-table">
              <thead>
                <tr>
                  <th scope="col">{t('Réseau')}</th><th scope="col">{mcp ? t('App (web + mobile)') : t('Réglage')}</th>
                  <th scope="col">{t('Effectif')}</th><th scope="col">{t('Source')}</th><th scope="col">{t('Natures acceptées')}</th>
                  {mcp && <th scope="col">{t('MCP')}</th>}
                </tr>
              </thead>
              <tbody>{networks.map(n => <NetworkRow key={n.platform} userId={userId} n={n} mcp={mcp} onChanged={onChanged} />)}</tbody>
            </table>
          </div>
        )}
      </section>
      <KindsTable userId={userId} apps={apps} networks={networks} mcp={mcp} onChanged={onChanged} />
    </div>
  )
}

export function NetworkLogo({ platform }: { platform: string }) {
  if (platform === 'twitch') return <TwitchLogo size={20} />
  return isPlatform(platform) ? <PlatformLogo platform={platform} size={20} /> : null
}

/** Met à jour une fonctionnalité de la personne, au canal de l'app (`put`) ou au canal mcp (`putMcp`), puis
 *  recharge ; erreur gardée pour la ligne. */
function useFeaturePut(userId: number, onChanged: () => Promise<void>) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const save = async (write: () => Promise<unknown>) => {
    setBusy(true); setErr('')
    try { await run(write); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const put = (key: string, enabled: boolean | null) => save(() => setUserFeature(userId, key, enabled))
  const putMcp = (key: string, enabled: boolean | null, note?: string | null) => save(() => setUserMcpFeature(userId, key, enabled, note))
  return { busy, err, put, putMcp }
}

function NetworkRow({ userId, n, mcp, onChanged }: { userId: number; n: AdminNetwork; mcp: boolean; onChanged: () => Promise<void> }) {
  const { busy, err, put, putMcp } = useFeaturePut(userId, onChanged)
  const choice = overrideChoice(n.access.user_override)
  const open = n.access.effective
  return (
    <>
      <tr className={open ? undefined : 'adm-pf-closed'} aria-busy={busy || undefined}>
        <th scope="row"><span className="adm-pf-net"><NetworkLogo platform={n.platform} />{n.label}</span></th>
        <td>
          <div className="adm-seg" role="group" aria-label={t('Accès à {network}', { network: n.label })}>
            {ACCESS_CHOICES.map(([v, l]) => (
              <button key={v} type="button" className={v === 'off' ? 'deny' : undefined} aria-pressed={choice === v} disabled={busy}
                      onClick={() => { if (v !== choice) put(platformFeatureKey(n.platform), overrideValue(v)) }}>{t(l)}</button>
            ))}
          </div>
        </td>
        <td><span className={`adm-pf-state${open ? ' on' : ''}`}>{t(open ? 'Ouvert' : 'Fermé')}</span></td>
        <td className="adm-pf-src">{t(networkAccessSource(n.access))}</td>
        <td className="adm-pf-kinds">
          {open ? n.kinds.map(k => (
            <span key={k.kind} className={`adm-pf-chip${k.effective ? '' : ' off'}`}>
              {kindLabel(k.kind)}{!k.effective && <span className="sr-only"> ({t('désactivée')})</span>}
            </span>
          )) : <span className="tiny muted">{t('Réseau fermé : ses natures et ses quotas ne servent pas tant qu’il reste fermé.')}</span>}
        </td>
        {mcp && <McpCell s={n.mcp} name={n.label} disabled={busy} onPut={(v, note) => putMcp(platformFeatureKey(n.platform), v, note)} />}
      </tr>
      {err && <tr><td colSpan={mcp ? 6 : 5}><Msg kind="err">{err}</Msg></td></tr>}
    </>
  )
}

/** Natures réglables pour la personne, tous réseaux, et la vidéo, toujours permise. */
function KindsTable({ userId, apps, networks, mcp, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; mcp: boolean; onChanged: () => Promise<void>
}) {
  return (
    <section className="card card-flush adm-pf-box" aria-labelledby="pf-net-kinds">
      <div className="adm-pf-box-head">
        <h2 id="pf-net-kinds">{t('Natures permises')}</h2>
        <p className="tiny muted">{t('Tous réseaux')}</p>
      </div>
      <div className="adm-pf-scroll">
        <table className="adm-pf-table">
          <thead>
            <tr>
              <th scope="col">{t('Nature')}</th><th scope="col">{mcp ? t('App (web + mobile)') : t('Réglage')}</th>
              <th scope="col">{t('Effectif')}</th><th scope="col">{t('Valable sur')}</th>{mcp && <th scope="col">{t('MCP')}</th>}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{t('Vidéo')}</th><td className="muted">{t('Toujours permise')}</td>
              <td><span className="adm-pf-state on">{t('Activée')}</span></td><td className="adm-pf-src">—</td>
              {mcp && <td className="muted">{t('Toujours permise')}</td>}
            </tr>
            {kindFeatures(apps).map(f => <KindRow key={f.key} userId={userId} f={f} networks={networks} mcp={mcp} onChanged={onChanged} />)}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function KindRow({ userId, f, networks, mcp, onChanged }: {
  userId: number; f: ProfileFeature; networks: AdminNetwork[] | null; mcp: boolean; onChanged: () => Promise<void>
}) {
  const { busy, err, put, putMcp } = useFeaturePut(userId, onChanged)
  const name = featureLabel(f, getLang())
  const c = overrideChoice(f.override)
  const scope = networks && kindNetworkLabels(networks, f.key)
  return (
    <>
      <tr aria-busy={busy || undefined}>
        <th scope="row">{name}</th>
        <td>
          <div className="adm-seg" role="group" aria-label={name}>
            {KIND_CHOICES.map(([v, l]) => (
              <button key={v} type="button" className={v === 'off' ? 'deny' : undefined} aria-pressed={c === v} disabled={busy}
                      onClick={() => { if (v !== c) put(f.key, overrideValue(v)) }}>{t(l)}</button>
            ))}
          </div>
        </td>
        <td><span className={`adm-pf-state${f.on ? ' on' : ''}`}>{t(f.on ? 'Activée' : 'Désactivée')}</span></td>
        <td className="adm-pf-src">{!scope ? '—' : scope.length ? scope.join(', ') : t('Aucun réseau ne l’accepte')}</td>
        {mcp && <McpCell s={f.mcp} name={name} disabled={busy} onPut={(v, note) => putMcp(f.key, v, note)} />}
      </tr>
      {err && <tr><td colSpan={mcp ? 5 : 4}><Msg kind="err">{err}</Msg></td></tr>}
    </>
  )
}
