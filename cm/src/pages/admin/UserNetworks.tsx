// Administration → profil d'une personne, onglet « Réseaux et natures » : tableau des accès (Défaut / Activé /
// Désactivé, exception de la fonctionnalité platform_<réseau>, avec les natures que chaque réseau accepte) et tableau
// des natures (fonctionnalités kind_*, réglées pour la personne et valables sur chaque réseau qui les accepte). Les
// natures viennent du profil : elles restent réglables quand la liste des réseaux ne se charge pas.
// API : GET /api/cm/admin/users/{id}/platforms, PUT …/features/{key} (api/src/routers/cm_admin.py).
import { useState, type ReactNode } from 'react'
import { setUserFeature, type ProfileApp, type ProfileFeature } from '../../api/admin'
import { KIND_LABEL } from '../../compose-kinds'
import { PlatformLogo } from '../../components/PlatformLogo'
import { TwitchLogo } from '../../components/TwitchLogo'
import { Msg } from '../../components/ui'
import { getLang, t } from '../../i18n'
import { kindFeatures } from '../../core/admin-profile.ts'
import { isPlatform } from '../../core/platforms.ts'
import {
  kindNetworkLabels, networkAccessSource, overrideChoice, overrideValue, type AdminNetwork, type OverrideChoice,
} from '../../core/network-admin.ts'
import { platformFeatureKey } from '../../core/networks.ts'
import type { PostKind } from '../../api'
import { errorText, useAdmin } from './shared'
import { featureLabel } from './users-logic'

const kindLabel = (k: string) => t(KIND_LABEL[k as PostKind] || k)
const ACCESS_CHOICES: [OverrideChoice, string][] = [['default', 'Défaut'], ['on', 'Activé'], ['off', 'Désactivé']]
const KIND_CHOICES: [OverrideChoice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]
const KIND_PREFIX = 'kind_'

/** `fallback` : chargement des réseaux, ou leur erreur avec « Réessayer » (au-dessus de la dernière liste reçue). */
export function UserNetworks({ userId, apps, networks, fallback, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; fallback: ReactNode; onChanged: () => Promise<void>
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
                  <th scope="col">{t('Réseau')}</th><th scope="col">{t('Réglage')}</th><th scope="col">{t('Effectif')}</th>
                  <th scope="col">{t('Source')}</th><th scope="col">{t('Natures acceptées')}</th>
                </tr>
              </thead>
              <tbody>{networks.map(n => <NetworkRow key={n.platform} userId={userId} n={n} onChanged={onChanged} />)}</tbody>
            </table>
          </div>
        )}
      </section>
      <KindsTable userId={userId} apps={apps} networks={networks} onChanged={onChanged} />
    </div>
  )
}

export function NetworkLogo({ platform }: { platform: string }) {
  if (platform === 'twitch') return <TwitchLogo size={20} />
  return isPlatform(platform) ? <PlatformLogo platform={platform} size={20} /> : null
}

/** Met à jour une fonctionnalité de la personne, puis recharge ; erreur gardée pour la ligne. */
function useFeaturePut(userId: number, onChanged: () => Promise<void>) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const put = async (key: string, enabled: boolean | null) => {
    setBusy(true); setErr('')
    try { await run(() => setUserFeature(userId, key, enabled)); await onChanged() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return { busy, err, put }
}

function NetworkRow({ userId, n, onChanged }: { userId: number; n: AdminNetwork; onChanged: () => Promise<void> }) {
  const { busy, err, put } = useFeaturePut(userId, onChanged)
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
      </tr>
      {err && <tr><td colSpan={5}><Msg kind="err">{err}</Msg></td></tr>}
    </>
  )
}

/** Natures réglables pour la personne, tous réseaux, et la vidéo, toujours permise. */
function KindsTable({ userId, apps, networks, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; onChanged: () => Promise<void>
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
            <tr><th scope="col">{t('Nature')}</th><th scope="col">{t('Réglage')}</th><th scope="col">{t('Effectif')}</th><th scope="col">{t('Valable sur')}</th></tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{t('Vidéo')}</th><td className="muted">{t('Toujours permise')}</td>
              <td><span className="adm-pf-state on">{t('Activée')}</span></td><td className="adm-pf-src">—</td>
            </tr>
            {kindFeatures(apps).map(f => <KindRow key={f.key} userId={userId} f={f} networks={networks} onChanged={onChanged} />)}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function KindRow({ userId, f, networks, onChanged }: {
  userId: number; f: ProfileFeature; networks: AdminNetwork[] | null; onChanged: () => Promise<void>
}) {
  const { busy, err, put } = useFeaturePut(userId, onChanged)
  const kind = f.key.slice(KIND_PREFIX.length)
  const name = KIND_LABEL[kind as PostKind] ? kindLabel(kind) : featureLabel(f, getLang())
  const c = overrideChoice(f.override)
  const scope = networks ? kindNetworkLabels(networks, f.key).join(', ') : ''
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
        <td className="adm-pf-src">{scope || '—'}</td>
      </tr>
      {err && <tr><td colSpan={4}><Msg kind="err">{err}</Msg></td></tr>}
    </>
  )
}
