// Administration → profil d'une personne, onglet « Réseaux » (comme cm/src/apps/admin/users/UserNetworks.tsx) : accès à
// chaque réseau en liste dense (Défaut / Activé / Désactivé, exception de la fonctionnalité platform_<réseau>), puis
// les natures permises (fonctionnalités kind_*, réglées pour la personne et valables sur tous les réseaux). Les natures
// viennent du profil : elles restent réglables quand la liste des réseaux ne se charge pas. Règles :
// core/socle/network-admin.ts et core/admin-profile.ts. « MCP disponible » allumé : sous chaque réseau et chaque nature, son
// réglage MCP (apps/admin/users/mcp.tsx), qui ne touche jamais le réglage App.
import { Fragment, useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { setUserFeature, type ProfileApp, type UserFeature } from '../api'
import type { FeatureChannel } from '../../../core/socle/mcp-access.ts'
import { t } from '../../../lib/i18n'
import { Card, Label, Msg, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { kindNetworkLabels, kindScopeText, networkAccessSource, overrideChoice, overrideValue, type AdminNetwork, type OverrideChoice } from '../../../core/socle/network-admin.ts'
import { kindFeatures } from '../../../core/apps/admin/users/admin-profile.ts'
import { platformFeatureKey } from '../../../core/socle/networks.ts'
import { choiceOf, enabledOf, featureSource, kindLabel, type Choice } from '../logic'
import { CompactChoice, NetworkLogo, hairline, type CompactOption } from '../ui'
import { adminCall, adminError } from '../../espace/settings'
import { McpLine } from './mcp'

/** Nature sans fonctionnalité qui la règle : toujours permise. */
const ALWAYS_KIND = 'video'

/** `networks` null : réseaux pas encore chargés ou en erreur (la page l'affiche) ; les natures restent réglables.
 *  `mcp` : « MCP disponible » allumé pour la personne. */
export function UserNetworks({ userId, apps, networks, mcp, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; mcp: boolean; onChanged: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const put = async (key: string, enabled: boolean | null, channel?: FeatureChannel) => {
    if (busy) return
    setBusy(true); setErr('')
    try { await adminCall(() => setUserFeature(userId, key, enabled, channel)); await onChanged() }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  return (
    <>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {networks?.length ? <NetworkAccess networks={networks} mcp={mcp} busy={busy} onPut={put} /> : null}
      <KindPermissions kinds={kindFeatures(apps)} networks={networks} mcp={mcp} busy={busy} onPut={put} />
    </>
  )
}

type OnPut = (key: string, enabled: boolean | null, channel?: FeatureChannel) => void

function NetworkAccess({ networks, mcp, busy, onPut }: { networks: AdminNetwork[]; mcp: boolean; busy: boolean; onPut: OnPut }) {
  const { c } = useTheme()
  const options: CompactOption<OverrideChoice>[] = [
    { value: 'default', short: t('Déf.'), label: t('Défaut') },
    { value: 'on', short: '✓', label: t('Activé') },
    { value: 'off', short: '✕', label: t('Désactivé'), danger: true },
  ]
  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Accès aux réseaux')}</Label>
        <Txt size={12} muted>{t('Un réseau fermé n’est plus proposé à la connexion ; ses comptes déjà connectés restent visibles avec leurs statistiques, sans publication.')}</Txt>
      </View>
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        {networks.map(n => {
          const open = n.access.effective
          const label = t('Accès à {network}', { network: n.label })
          const key = platformFeatureKey(n.platform)
          return (
            <Fragment key={n.platform}>
              <Line>
                <NetworkLogo platform={n.platform} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt size={14} color={open ? c.text : c.muted}>{n.label}</Txt>
                  <Txt size={12} muted>{[open ? t('Ouvert') : t('Fermé'), t(networkAccessSource(n.access))].join(' · ')}</Txt>
                </View>
                <CompactChoice label={label} value={overrideChoice(n.access.user_override)} disabled={busy}
                  onChange={v => onPut(key, overrideValue(v))} options={options} />
              </Line>
              {mcp && n.mcp ? <McpLine s={n.mcp} label={label} busy={busy} defaultFirst onPick={v => onPut(key, v, 'mcp')} /> : null}
            </Fragment>
          )
        })}
      </Card>
    </>
  )
}

function KindPermissions({ kinds, networks, mcp, busy, onPut }: {
  kinds: UserFeature[]; networks: AdminNetwork[] | null; mcp: boolean; busy: boolean; onPut: OnPut
}) {
  const options: CompactOption<Choice>[] = [
    { value: 'on', short: '✓', label: t('Activée') },
    { value: 'default', short: t('Déf.'), label: t('Par défaut') },
    { value: 'off', short: '✕', label: t('Désactivée'), danger: true },
  ]
  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Natures permises')}</Label>
        <Txt size={12} muted>{t('Réglées pour la personne, valables sur tous les réseaux qui les acceptent.')}</Txt>
      </View>
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        <Line>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Txt size={14}>{t(kindLabel(ALWAYS_KIND))}</Txt>
            <Txt size={12} muted>{t('Toujours permise')}</Txt>
          </View>
        </Line>
        {kinds.map(f => <KindLine key={f.key} f={f} networks={networks} mcp={mcp} busy={busy} onPut={onPut} options={options} />)}
      </Card>
    </>
  )
}

function KindLine({ f, networks, mcp, busy, onPut, options }: {
  f: UserFeature; networks: AdminNetwork[] | null; mcp: boolean; busy: boolean; onPut: OnPut; options: CompactOption<Choice>[]
}) {
  const s = featureSource(f)
  const scope = networks ? kindNetworkLabels(networks, f.key) : []
  return (
    <>
      <Line>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt size={14}>{f.label}</Txt>
          <Txt size={12} muted>{t(s.text, s.vars)}</Txt>
          {networks ? (
            <Txt size={12} muted>
              {scope.length ? t(...kindScopeText(networks, f.key)) : t('Aucun réseau ne l’accepte')}
            </Txt>
          ) : null}
        </View>
        <CompactChoice label={f.label} value={choiceOf(f)} disabled={busy} onChange={v => onPut(f.key, enabledOf(v))} options={options} />
      </Line>
      {mcp && f.mcp ? <McpLine s={f.mcp} label={f.label} busy={busy} onPick={v => onPut(f.key, v, 'mcp')} /> : null}
    </>
  )
}

function Line({ children }: { children: ReactNode }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 48, paddingHorizontal: space.md, paddingVertical: 6,
      borderBottomWidth: hairline, borderColor: c.border }}>
      {children}
    </View>
  )
}
