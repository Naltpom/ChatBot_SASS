// Administration → profil d'une personne, onglet « Apps et fonctionnalités » : une ligne de groupe par app (Activer /
// Refuser), puis ses fonctionnalités en liste dense avec leur réglage ✓ / Déf. / ✕ et leur source. Les natures (kind_*)
// et les réseaux (platform_*) se règlent dans l'onglet Réseaux : ils n'apparaissent pas ici. « MCP disponible » allumé :
// sous chaque ligne, son réglage MCP (apps/admin/users/mcp.tsx), qui ne touche jamais le réglage App.
import { useState, type ReactNode } from 'react'
import { View, type StyleProp, type ViewStyle } from 'react-native'
import { setUserFeature, type ProfileApp, type UserFeature } from '../api'
import type { FeatureChannel } from '../../../core/socle/mcp-access.ts'
import { t } from '../../../lib/i18n'
import { Button, Card, Label, Msg, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { isNetworkFeatureKey } from '../../../core/socle/network-admin.ts'
import { appName, choiceOf, enabledOf, featureSource, type Choice } from '../logic'
import { CompactChoice, hairline, type CompactOption } from '../ui'
import { adminCall, adminError } from '../../espace/settings'
import { McpLine } from './mcp'

type OnPick = (f: UserFeature, enabled: boolean | null, channel?: FeatureChannel) => void

/** `mcp` : « MCP disponible » allumé pour la personne. */
export function UserApps({ userId, apps, mcp, onChanged }: {
  userId: number; apps: ProfileApp[]; mcp: boolean; onChanged: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const pick: OnPick = async (f, enabled, channel) => {
    if (busy) return
    setBusy(true); setErr('')
    try { await adminCall(() => setUserFeature(userId, f.key, enabled, channel)); await onChanged() }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Apps et fonctionnalités')}</Label>
        <Txt size={12} muted>{t('« Par défaut » suit le réglage global ; la source du réglage s’affiche sous chaque ligne.')}</Txt>
      </View>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        {apps.map(a => <AppGroup key={a.app} a={a} mcp={mcp} busy={busy} onPick={pick} />)}
      </Card>
    </>
  )
}

function AppGroup({ a, mcp, busy, onPick }: { a: ProfileApp; mcp: boolean; busy: boolean; onPick: OnPick }) {
  const { c } = useTheme()
  const access = a.access
  const open = access ? access.on : true
  const features = a.features.filter(f => !isNetworkFeatureKey(f.key))
  const name = appName(a.app)
  return (
    <>
      <Line style={{ backgroundColor: c.surface2 }}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold accessibilityRole="header">{open ? name : t('{app} · refusée', { app: name })}</Txt>
          {access ? <Source f={access} /> : null}
        </View>
        {access ? (
          <CompactChoice label={t('Accès à {app}', { app: name })} value={access.on ? 'on' : 'off'} disabled={busy}
            onChange={v => onPick(access, v === 'on')}
            options={[{ value: 'on', short: '✓', label: t('Activer') }, { value: 'off', short: '✕', label: t('Refuser'), danger: true }]} />
        ) : null}
      </Line>
      {access?.override != null ? (
        <Line>
          <Button small kind="ghost" title={t('Revenir au réglage par défaut')} onPress={() => onPick(access, null)} disabled={busy}
            style={{ minHeight: 44 }} />
        </Line>
      ) : null}
      {mcp && access ? <FeatureMcp f={access} label={t('Accès à {app}', { app: name })} busy={busy} onPick={onPick} /> : null}
      {open
        ? features.map(f => <FeatureLine key={f.key} f={f} mcp={mcp} busy={busy} onPick={onPick} />)
        : features.length ? <Line><Txt size={13} muted style={{ flex: 1 }}>{hiddenText(features)}</Txt></Line> : null}
    </>
  )
}

/** « 2 fonctionnalités masquées · 1 exception masquée » : les exceptions s'appliqueront si l'app est rouverte. */
function hiddenText(features: UserFeature[]): string {
  const n = features.length
  const x = features.filter(f => f.override != null).length
  const parts = [n > 1 ? t('{n} fonctionnalités masquées', { n }) : t('1 fonctionnalité masquée')]
  if (x) parts.push(x > 1 ? t('{n} exceptions masquées', { n: x }) : t('1 exception masquée'))
  return parts.join(' · ')
}

function FeatureLine({ f, mcp, busy, onPick }: { f: UserFeature; mcp: boolean; busy: boolean; onPick: OnPick }) {
  const options: CompactOption<Choice>[] = [
    { value: 'on', short: '✓', label: t('Activée') },
    { value: 'default', short: t('Déf.'), label: t('Par défaut') },
    { value: 'off', short: '✕', label: t('Désactivée'), danger: true },
  ]
  return (
    <>
      <Line>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt size={14}>{f.label}</Txt>
          <Source f={f} />
          {f.override != null && f.note ? <Txt size={12} muted>{t('Note : {note}', { note: f.note })}</Txt> : null}
        </View>
        <CompactChoice label={f.label} value={choiceOf(f)} disabled={busy} onChange={v => onPick(f, enabledOf(v))} options={options} />
      </Line>
      {mcp ? <FeatureMcp f={f} label={f.label} busy={busy} onPick={onPick} /> : null}
    </>
  )
}

function FeatureMcp({ f, label, busy, onPick }: { f: UserFeature; label: string; busy: boolean; onPick: OnPick }) {
  return f.mcp ? <McpLine s={f.mcp} label={label} busy={busy} onPick={enabled => onPick(f, enabled, 'mcp')} /> : null
}

function Source({ f }: { f: UserFeature }) {
  const s = featureSource(f)
  const text = t(s.text, s.vars)
  // Plan et règle automatique ne disent pas si la fonctionnalité est ouverte : l'état effectif suit la source.
  const shown = f.source === 'plan' || f.source === 'auto' ? `${text} · ${f.on ? t('activée') : t('désactivée')}` : text
  return <Txt size={12} muted>{shown}</Txt>
}

function Line({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { c } = useTheme()
  return (
    <View style={[{ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 48, paddingHorizontal: space.md, paddingVertical: 6,
      borderBottomWidth: hairline, borderColor: c.border }, style]}>
      {children}
    </View>
  )
}
