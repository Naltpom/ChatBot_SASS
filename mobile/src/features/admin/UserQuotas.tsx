// Administration → profil d'une personne, onglet « Quotas » : grille des règles personnelles (réseau ouvert × nature,
// par compte et par 24 h, une seule saisie sur la fiche), puis l'utilisation des comptes connectés en lecture seule.
// Règles : core/admin-profile.ts et core/network-admin.ts.
import { useState, type ReactNode } from 'react'
import { ScrollView, StyleSheet, TextInput, View } from 'react-native'
import { setUserQuotas, type AdminProfile, type QuotaAccount } from '../../lib/api-admin'
import { t } from '../../lib/i18n'
import { isPlatform } from '../../lib/platforms'
import { PLATFORM_LABEL } from '../../lib/api'
import { Button, Card, Label, Msg, PlatformLogo, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { networkQuotaChanges, networkQuotaFallback, networkQuotaKey, type AdminNetwork, type AdminNetworkQuota } from '../../core/network-admin.ts'
import { networkQuotaGrid, quotaRuleDraft } from '../../core/admin-profile.ts'
import { TwitchLogo } from '../accounts/TwitchLogo'
import { kindLabel, quotaSource, quotaTone, quotaValue } from './logic'
import { hairline, useToneColor } from './ui'
import { adminCall, adminError } from './stepup'

const CELL_W = 64
const NETWORK_W = 44

/** `networks` null : réseaux pas encore chargés ou en erreur (la page l'affiche) ; l'utilisation reste lisible. */
export function UserQuotas({ p, networks, onSaved }: { p: AdminProfile; networks: AdminNetwork[] | null; onSaved: (p: AdminProfile) => void }) {
  return (
    <>
      {networks ? <RuleGrid p={p} networks={networks} onSaved={onSaved} /> : null}
      <Usage accounts={p.accounts} />
    </>
  )
}

function RuleGrid({ p, networks, onSaved }: { p: AdminProfile; networks: AdminNetwork[]; onSaved: (p: AdminProfile) => void }) {
  const { c } = useTheme()
  // Seules les cases touchées sont gardées : les autres suivent les règles du profil, rechargé à chaque changement.
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const before = quotaRuleDraft(p.quota_rules)
  const grid = networkQuotaGrid(networks)
  // Une case d'un réseau fermé depuis la saisie ne part pas : seules les cases de la grille comptent.
  const draft: Record<string, string> = {}
  for (const { network, cells } of grid.rows) for (const q of cells) {
    if (!q) continue
    const key = networkQuotaKey(network.platform, q.kind)
    draft[key] = edits[key] ?? before[key] ?? ''
  }
  const changes = networkQuotaChanges(before, draft)
  const save = async () => {
    if (!changes?.length) return
    setErr(''); setOk(false)
    try {
      const next = await adminCall(() => setUserQuotas(p.id, changes))
      setEdits({}); setOk(true)
      onSaved(next)
    } catch (e) { setErr(adminError(e)) }
  }
  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Règles personnelles')}</Label>
        <Txt size={12} muted>{t('Par compte, sur 24 h. Case vide : la valeur grisée s’applique (∞ : sans limite).')}</Txt>
      </View>
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        {grid.rows.length && grid.columns.length ? (
          <ScrollView horizontal contentContainerStyle={{ padding: space.sm }}>
            <View accessibilityRole="grid" accessibilityLabel={t('Règles personnelles')}>
              <View style={{ flexDirection: 'row', alignItems: 'center', minHeight: 32 }}>
                <Txt size={11} muted style={{ width: NETWORK_W }}>{t('Réseau')}</Txt>
                {grid.columns.map(k => <Txt key={k} size={11} muted numberOfLines={1} style={{ width: CELL_W, textAlign: 'center' }}>{t(kindLabel(k))}</Txt>)}
              </View>
              {grid.rows.map(({ network, cells }) => (
                <View key={network.platform} style={{ flexDirection: 'row', alignItems: 'center', minHeight: 52, borderTopWidth: hairline, borderColor: c.border }}>
                  <View style={{ width: NETWORK_W }} accessible accessibilityLabel={network.label}><NetworkLogo n={network} /></View>
                  {cells.map((q, i) => {
                    const kind = grid.columns[i]
                    const key = networkQuotaKey(network.platform, kind)
                    return q ? (
                      <RuleCell key={kind} q={q} value={draft[key] ?? ''}
                        label={t('{network}, {kind}', { network: network.label, kind: t(kindLabel(kind)) })}
                        onChange={v => { setOk(false); setEdits(e => ({ ...e, [key]: v })) }} />
                    ) : (
                      <View key={kind} style={{ width: CELL_W, alignItems: 'center' }} accessible
                        accessibilityLabel={t('{network}, {kind} : nature non acceptée', { network: network.label, kind: t(kindLabel(kind)) })}>
                        <Txt muted>—</Txt>
                      </View>
                    )
                  })}
                </View>
              ))}
            </View>
          </ScrollView>
        ) : <View style={{ padding: space.md }}><Txt small muted>{t('Aucun réseau ouvert.')}</Txt></View>}
      </Card>
      {changes === null ? <Msg kind="err">{t('Un quota est un nombre entier, ou vide pour la règle globale.')}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {ok ? <Msg kind="ok">{t('Quotas enregistrés.')}</Msg> : null}
      {grid.rows.length ? (
        <Button kind="primary" icon="check" title={t('Enregistrer les quotas')} onPress={save} disabled={!changes?.length} />
      ) : null}
    </>
  )
}

function RuleCell({ q, value, label, onChange }: { q: AdminNetworkQuota; value: string; label: string; onChange: (v: string) => void }) {
  const { c } = useTheme()
  const [fallback, vars] = networkQuotaFallback(q)
  return (
    <View style={{ width: CELL_W, alignItems: 'center' }}>
      <TextInput value={value} onChangeText={onChange} keyboardType="number-pad" inputMode="numeric" maxLength={6}
        placeholder={vars.n != null ? String(vars.n) : '∞'} placeholderTextColor={c.faint} maxFontSizeMultiplier={1.4}
        accessibilityLabel={label} accessibilityHint={t(fallback, vars)}
        style={{ width: CELL_W - 8, minHeight: 44, borderRadius: radius.sm, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
          backgroundColor: c.surface, color: c.text, fontSize: 15, textAlign: 'center', paddingHorizontal: 4 }} />
    </View>
  )
}

function NetworkLogo({ n }: { n: Pick<AdminNetwork, 'platform'> }) {
  if (n.platform === 'twitch') return <TwitchLogo size={20} />
  return isPlatform(n.platform) ? <PlatformLogo platform={n.platform} size={20} /> : null
}

function Usage({ accounts }: { accounts: QuotaAccount[] }) {
  const color = useToneColor()
  return (
    <>
      <View style={{ gap: 2 }}>
        <Label>{t('Utilisation sur 24 h')}</Label>
        <Txt size={12} muted>{t('Par compte connecté, sur 24 h glissantes.')}</Txt>
      </View>
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        {!accounts.length ? <Line><Txt small muted>{t('Aucun compte connecté.')}</Txt></Line> : null}
        {accounts.map(a => (
          <View key={`${a.platform}${a.id}`}>
            <Line group>
              <NetworkLogo n={a} />
              <Txt bold numberOfLines={1} style={{ flex: 1 }} accessibilityRole="header">{a.name}</Txt>
              <Txt size={12} muted>{PLATFORM_LABEL[a.platform]}</Txt>
            </Line>
            {a.kinds.map(k => {
              const v = quotaValue(k)
              return (
                <Line key={k.kind}>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Txt size={14}>{t(kindLabel(k.kind))}</Txt>
                    <Txt size={12} muted>{t(quotaSource(k))}</Txt>
                  </View>
                  <Txt size={14} bold color={color(quotaTone(k))}>{t(v.text, v.vars)}</Txt>
                </Line>
              )
            })}
          </View>
        ))}
      </Card>
    </>
  )
}

function Line({ children, group }: { children: ReactNode; group?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: group ? 40 : 48, paddingHorizontal: space.md,
      paddingVertical: 6, borderBottomWidth: hairline, borderColor: c.border, backgroundColor: group ? c.surface2 : undefined }}>
      {children}
    </View>
  )
}
