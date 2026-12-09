// Administration → profil d'une personne, onglet « Réseaux » (comme cm/src/pages/admin/UserNetworks.tsx) : accès à
// chaque réseau en liste dense (Défaut / Activé / Désactivé, exception de la fonctionnalité platform_<réseau>), puis
// les natures permises (fonctionnalités kind_*, réglées pour la personne et valables sur tous les réseaux). Les natures
// viennent du profil : elles restent réglables quand la liste des réseaux ne se charge pas. Règles :
// core/network-admin.ts et core/admin-profile.ts.
import { useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { setUserFeature, type ProfileApp, type UserFeature } from '../../lib/api-admin'
import { t } from '../../lib/i18n'
import { isPlatform } from '../../lib/platforms'
import { Card, Label, Msg, PlatformLogo, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { kindNetworkLabels, kindScopeText, networkAccessSource, overrideChoice, overrideValue, type AdminNetwork, type OverrideChoice } from '../../core/network-admin.ts'
import { kindFeatures } from '../../core/admin-profile.ts'
import { platformFeatureKey } from '../../core/networks.ts'
import { TwitchLogo } from '../accounts/TwitchLogo'
import { choiceOf, enabledOf, featureSource, kindLabel, type Choice } from './logic'
import { CompactChoice, hairline, type CompactOption } from './ui'
import { adminCall, adminError } from './stepup'

/** Nature sans fonctionnalité qui la règle : toujours permise. */
const ALWAYS_KIND = 'video'

/** `networks` null : réseaux pas encore chargés ou en erreur (la page l'affiche) ; les natures restent réglables. */
export function UserNetworks({ userId, apps, networks, onChanged }: {
  userId: number; apps: ProfileApp[]; networks: AdminNetwork[] | null; onChanged: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const put = async (key: string, enabled: boolean | null) => {
    if (busy) return
    setBusy(true); setErr('')
    try { await adminCall(() => setUserFeature(userId, key, enabled)); await onChanged() }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  return (
    <>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {networks?.length ? <NetworkAccess networks={networks} busy={busy} onPut={put} /> : null}
      <KindPermissions kinds={kindFeatures(apps)} networks={networks} busy={busy} onPut={put} />
    </>
  )
}

type OnPut = (key: string, enabled: boolean | null) => void

function NetworkAccess({ networks, busy, onPut }: { networks: AdminNetwork[]; busy: boolean; onPut: OnPut }) {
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
          return (
            <Line key={n.platform}>
              {n.platform === 'twitch' ? <TwitchLogo size={18} /> : isPlatform(n.platform) ? <PlatformLogo platform={n.platform} size={18} /> : null}
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt size={14} color={open ? c.text : c.muted}>{n.label}</Txt>
                <Txt size={12} muted>{[open ? t('Ouvert') : t('Fermé'), t(networkAccessSource(n.access))].join(' · ')}</Txt>
              </View>
              <CompactChoice label={t('Accès à {network}', { network: n.label })} value={overrideChoice(n.access.user_override)} disabled={busy}
                onChange={v => onPut(platformFeatureKey(n.platform), overrideValue(v))} options={options} />
            </Line>
          )
        })}
      </Card>
    </>
  )
}

function KindPermissions({ kinds, networks, busy, onPut }: { kinds: UserFeature[]; networks: AdminNetwork[] | null; busy: boolean; onPut: OnPut }) {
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
        {kinds.map(f => <KindLine key={f.key} f={f} networks={networks} busy={busy} onPut={onPut} options={options} />)}
      </Card>
    </>
  )
}

function KindLine({ f, networks, busy, onPut, options }: {
  f: UserFeature; networks: AdminNetwork[] | null; busy: boolean; onPut: OnPut; options: CompactOption<Choice>[]
}) {
  const s = featureSource(f)
  const scope = networks ? kindNetworkLabels(networks, f.key) : []
  return (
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
