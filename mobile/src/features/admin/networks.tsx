// Administration → profil d'une personne, section « Réseaux » (comme cm/src/pages/admin/UserNetworks.tsx) : une carte par
// réseau, avec son accès en Défaut / Activé / Désactivé (exception de la fonctionnalité platform_<réseau>), puis, réseau
// ouvert, les natures qu'il accepte (fonctionnalités kind_*, réglées pour la personne et valables sur tous les réseaux)
// et ses quotas par compte et par 24 h (règle personnelle ; vide = ce qui s'applique sans elle). Règles :
// core/network-admin.ts.
import { useState } from 'react'
import { View } from 'react-native'
import { setUserFeature, setUserQuotas } from '../../lib/api-admin'
import { t } from '../../lib/i18n'
import { isPlatform } from '../../lib/platforms'
import { Button, Card, Field, Label, Msg, PlatformLogo, Row, Seg, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import {
  kindScopeText, networkAccessSource, networkQuotaChanges, networkQuotaDraft, networkQuotaFallback, networkQuotaKey, overrideChoice, overrideValue,
  type AdminNetwork, type AdminNetworkKind, type OverrideChoice,
} from '../../core/network-admin.ts'
import { platformFeatureKey } from '../../core/networks.ts'
import { TwitchLogo } from '../accounts/TwitchLogo'
import { kindLabel } from './logic'
import { Pill } from './ui'
import { adminCall, adminError } from './stepup'

const CHOICES: [OverrideChoice, string][] = [['default', 'Défaut'], ['on', 'Activé'], ['off', 'Désactivé']]
const KIND_CHOICES: [OverrideChoice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]

export function UserNetworks({ userId, networks, onChanged }: { userId: number; networks: AdminNetwork[]; onChanged: () => Promise<void> }) {
  return (
    <>
      <View style={{ gap: 2, paddingTop: space.sm }}>
        <Label>{t('Réseaux')}</Label>
        <Txt size={12} muted>{t('Un réseau fermé n’est plus proposé à la connexion ; ses comptes déjà connectés restent visibles avec leurs statistiques, sans publication.')}</Txt>
      </View>
      {networks.map(n => <NetworkCard key={n.platform} userId={userId} n={n} networks={networks} onChanged={onChanged} />)}
    </>
  )
}

function NetworkCard({ userId, n, networks, onChanged }: {
  userId: number; n: AdminNetwork; networks: AdminNetwork[]; onChanged: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const put = async (key: string, enabled: boolean | null) => {
    setBusy(true); setErr('')
    try { await adminCall(() => setUserFeature(userId, key, enabled)); await onChanged() }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  const choice = overrideChoice(n.access.user_override)
  return (
    <Card>
      <Row style={{ justifyContent: 'space-between' }}>
        <Row style={{ flex: 1 }}>
          {n.platform === 'twitch' ? <TwitchLogo size={18} /> : isPlatform(n.platform) ? <PlatformLogo platform={n.platform} size={18} /> : null}
          <Txt bold size={16} style={{ flex: 1 }} accessibilityRole="header">{n.label}</Txt>
        </Row>
        <Pill tone={n.access.effective ? 'ok' : 'danger'}>{n.access.effective ? t('Activé') : t('Désactivé')}</Pill>
      </Row>
      <Txt size={12} muted>{t(networkAccessSource(n.access))}</Txt>
      <Seg<OverrideChoice> label={t('Accès à {network}', { network: n.label })} value={choice}
        onChange={c => { if (!busy && c !== choice) put(platformFeatureKey(n.platform), overrideValue(c)) }}
        options={CHOICES.map(([v, l]) => [v, t(l)])} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!n.access.effective
        ? <Txt small muted>{t('Réseau fermé : ses natures et ses quotas ne servent pas tant qu’il reste fermé.')}</Txt>
        : (
          <>
            {n.kinds.map(k => (
              <KindLine key={k.kind} k={k} networks={networks}
                onPick={c => { if (!busy && k.feature_key) put(k.feature_key, overrideValue(c)) }} />
            ))}
            {n.quotas.length ? <NetworkQuotas userId={userId} n={n} onChanged={onChanged} /> : null}
          </>
        )}
    </Card>
  )
}

function KindLine({ k, networks, onPick }: { k: AdminNetworkKind; networks: AdminNetwork[]; onPick: (c: OverrideChoice) => void }) {
  const name = t(kindLabel(k.kind))
  const c = overrideChoice(k.user_override)
  const [scope, scopeVars] = k.feature_key ? kindScopeText(networks, k.feature_key) : ['', {}]
  return (
    <View style={{ gap: 6, paddingTop: space.sm }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt bold style={{ flex: 1 }}>{name}</Txt>
        <Pill tone={k.effective ? 'ok' : 'danger'}>{k.effective ? t('Activée') : t('Désactivée')}</Pill>
      </Row>
      {k.feature_key
        ? (
          <>
            <Seg<OverrideChoice> label={name} value={c} onChange={v => { if (v !== c) onPick(v) }} options={KIND_CHOICES.map(([v, l]) => [v, t(l)])} />
            <Txt size={12} muted>{t(scope, scopeVars)}</Txt>
          </>
        )
        : <Txt size={12} muted>{t('Toujours permise')}</Txt>}
    </View>
  )
}

/** Quotas du réseau : règle personnelle par nature, enregistrées ensemble. */
function NetworkQuotas({ userId, n, onChanged }: { userId: number; n: AdminNetwork; onChanged: () => Promise<void> }) {
  const before = networkQuotaDraft([n])
  const [draft, setDraft] = useState(before)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const changes = networkQuotaChanges(before, draft)
  const save = async () => {
    if (!changes?.length) return
    setBusy(true); setErr('')
    try { await adminCall(() => setUserQuotas(userId, changes)); await onChanged() }
    catch (e) { setErr(adminError(e)) } finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.xs, paddingTop: space.sm }}>
      <Txt small bold>{t('Quotas par compte, sur 24 h')}</Txt>
      {n.quotas.map(q => {
        const key = networkQuotaKey(n.platform, q.kind)
        const [fallback, vars] = networkQuotaFallback(q)
        return (
          <Row key={q.kind} style={{ justifyContent: 'space-between', alignItems: 'flex-end' }}>
            <Txt small style={{ flex: 1 }}>{t(kindLabel(q.kind))}</Txt>
            <View style={{ width: 140 }}>
              <Field label={t('Ma règle')} value={draft[key] ?? ''} placeholder={t(fallback, vars)} keyboardType="number-pad" inputMode="numeric"
                onChangeText={v => setDraft(d => ({ ...d, [key]: v }))} />
            </View>
          </Row>
        )
      })}
      {changes === null ? <Msg kind="err">{t('Un quota est un nombre entier, ou vide pour la règle globale.')}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Button small kind="primary" icon="check" title={t('Enregistrer les quotas')} onPress={save} loading={busy} disabled={!changes?.length}
        style={{ alignSelf: 'flex-start' }} />
    </View>
  )
}
