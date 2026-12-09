// Administration → profil d'une personne : en-tête compact (adhésion, rôle, comptes et stockage), puis quatre onglets
// gardés montés pour ne pas perdre un brouillon en passant de l'un à l'autre : apps et fonctionnalités
// (features/admin/UserApps.tsx), réseaux (features/admin/networks.tsx), comptes et quotas, stockage des médias
// (features/admin/UserStorage.tsx).
// Règles : features/admin/logic.ts et core/admin-profile.ts.
import { Stack, useLocalSearchParams } from 'expo-router'
import { useState, type ReactNode } from 'react'
import { View } from 'react-native'
import {
  getAdminUser, getAdminUserNetworks, giveAccessWithEmail, setUserMembership, setUserQuotas,
  type AdminProfile, type AdminUser, type QuotaAccount,
} from '../../../lib/api-admin'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { Avatar, Button, Card, Divider, Field, Label, Msg, PlatformLogo, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { space } from '../../../ui/theme'
import { PLATFORM_LABEL } from '../../../lib/api'
import {
  ROLE_LABEL, STATUS_LABEL, STATUS_TONE, badgesOf, draftKey, kindLabel, memberActions, overridesOf, personalDraft, quotaSource, quotaTone,
  roleOf, ruleChanges, statusOf, type MemberAction,
} from '../../../features/admin/logic'
import { Bar, Pill, SwitchRow, TabBar, dayTime, quotaSize, size, useAdminData, useToneColor } from '../../../features/admin/ui'
import { adminCall, adminError } from '../../../features/admin/stepup'
import { UserNetworks } from '../../../features/admin/networks'
import { UserApps } from '../../../features/admin/UserApps'
import { UserStorage, useUserStorage } from '../../../features/admin/UserStorage'
import { sortAdminNetworks } from '../../../core/network-admin.ts'
import { PROFILE_TABS, appsExceptionCount, networksOpenCount, type ProfileTab } from '../../../core/admin-profile.ts'

const ACTION: Record<MemberAction, { label: string; message?: string; danger?: boolean; kind: 'primary' | 'secondary' | 'danger' }> = {
  give: { label: 'Donner l’accès', kind: 'primary' },
  waitlist: { label: 'Remettre en liste d’attente', message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', danger: true, kind: 'secondary' },
  block: { label: 'Refuser', message: 'Refuser l’accès à CM de {name} ?', danger: true, kind: 'danger' },
  admin: { label: 'Nommer admin de CM', message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', kind: 'secondary' },
  unadmin: { label: 'Retirer le rôle admin', message: 'Retirer le rôle admin de CM à {name} ?', danger: true, kind: 'danger' },
}

const TAB_LABEL: Record<ProfileTab, string> = { apps: 'Apps', reseaux: 'Réseaux', quotas: 'Quotas', stockage: 'Stockage' }
const PANEL_LABEL: Record<ProfileTab, string> = {
  apps: 'Apps et fonctionnalités', reseaux: 'Réseaux et natures', quotas: 'Comptes et quotas', stockage: 'Stockage des médias',
}

export default function AdminUserProfile() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const uid = Number(id)
  const { data: p, setData, err, setErr, reload } = useAdminData(() => getAdminUser(uid), [uid])
  const name = p ? p.name || p.email : ''
  const nets = useAdminData(() => getAdminUserNetworks(uid).then(sortAdminNetworks), [uid])
  const [quotaRev, setQuotaRev] = useState(0)
  const [tab, setTab] = useState<ProfileTab>('apps')
  const [refreshing, setRefreshing] = useState(false)
  const storage = useUserStorage({ id: uid, email: p?.email ?? '' })
  // Un réglage de réseau change aussi les natures et les règles personnelles des comptes.
  const reloadNets = async () => { await Promise.all([reload(), nets.reload()]); setQuotaRev(r => r + 1) }
  const refreshAll = async () => {
    setRefreshing(true)
    try { await Promise.all([reload(), nets.reload(), storage.reload()]) } finally { setRefreshing(false) }
  }

  return (
    <Screen onRefresh={refreshAll} refreshing={refreshing}>
      <Stack.Screen options={{ title: name || t('Profil') }} />
      {err ? <><Msg kind="err">{err}</Msg>{!p ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
      {!p && !err ? <Skeleton h={140} n={3} /> : null}
      {p ? (
        <>
          <ProfileHeader p={p} usage={usageText(p, storage)} onChange={u => setData({ ...p, ...u, accounts: p.accounts })} onError={setErr} reread={reload} />
          <TabBar label={t('Sections du profil')} value={tab} onChange={setTab}
            tabs={PROFILE_TABS.map(k => ({ key: k, label: t(TAB_LABEL[k]), summary: tabSummary(k, p, nets.data, storage.percent) }))} />
          <Panel tab="apps" current={tab}>
            <UserApps userId={uid} apps={p.apps} onChanged={reload} />
          </Panel>
          <Panel tab="reseaux" current={tab}>
            <NetworksState nets={nets} />
            {nets.data?.length ? <UserNetworks userId={uid} networks={nets.data} onChanged={reloadNets} /> : null}
          </Panel>
          <Panel tab="quotas" current={tab}>
            <NetworksState nets={nets} />
            <Quotas key={quotaRev} p={p} onSaved={next => { setData(next); nets.reload() }} />
          </Panel>
          <Panel tab="stockage" current={tab}>
            <UserStorage p={p} s={storage} />
          </Panel>
        </>
      ) : null}
    </Screen>
  )
}

/** « 3 comptes · 4,2 Go / 10 Go » : comptes connectés, puis stockage dès qu'il est chargé. */
function usageText(p: AdminProfile, s: ReturnType<typeof useUserStorage>): string {
  const n = p.accounts.length
  const parts = [n === 1 ? t('1 compte') : t('{n} comptes', { n })]
  if (s.used != null && s.eff) parts.push(t('{used} / {quota}', { used: size(s.used), quota: quotaSize(s.eff.bytes) }))
  return parts.join(' · ')
}

function tabSummary(tab: ProfileTab, p: AdminProfile, networks: Parameters<typeof networksOpenCount>[0] | null, percent: number | null): string | null {
  if (tab === 'apps') {
    const n = appsExceptionCount(p.apps)
    return n ? (n > 1 ? t('{n} exceptions', { n }) : t('1 exception')) : null
  }
  if (tab === 'reseaux') {
    if (!networks) return null
    const c = networksOpenCount(networks)
    return `${c.open} / ${c.total}`
  }
  if (tab === 'stockage') return percent == null ? null : t('{percent} %', { percent })
  return null
}

/** Panneau d'onglet : caché sans être démonté, il garde ses brouillons. */
function Panel({ tab, current, children }: { tab: ProfileTab; current: ProfileTab; children: ReactNode }) {
  return (
    <View role="tabpanel" accessibilityLabel={t(PANEL_LABEL[tab])} style={{ gap: space.md, display: tab === current ? 'flex' : 'none' }}>
      {children}
    </View>
  )
}

/** Réseaux en cours de chargement ou en erreur : les onglets Apps et Stockage restent utilisables. */
function NetworksState({ nets }: { nets: { data: unknown; err: string; reload: () => Promise<void> } }) {
  if (nets.err) return <><Msg kind="err">{nets.err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={nets.reload} /></>
  return nets.data ? null : <Skeleton h={80} />
}

function ProfileHeader({ p, usage, onChange, onError, reread }:
  { p: AdminProfile; usage: string; onChange: (u: AdminUser) => void; onError: (e: string) => void; reread: () => Promise<void> }) {
  const { me } = useSession()
  const [mail, setMail] = useState(true)
  const acts = memberActions(p, me?.id)
  const st = statusOf(p)
  const role = roleOf(p)
  const n = overridesOf(p)
  const name = p.name || p.email

  const run = async (a: MemberAction) => {
    onError('')
    try {
      if (a === 'give' && mail) { await adminCall(() => giveAccessWithEmail(p.id)); await reread() }
      else onChange(await adminCall(() => setUserMembership(p.id,
        a === 'admin' ? { role: 'admin' } : a === 'unadmin' ? { role: 'member' }
          : { status: a === 'give' ? 'active' : a === 'waitlist' ? 'waitlist' : 'blocked' })))
    } catch (e) { onError(adminError(e)) }
  }
  const act = (a: MemberAction) => {
    const c = ACTION[a]
    if (!c.message) return run(a)
    showDialog(t(c.label), t(c.message, { name }), [
      { text: t('Annuler'), style: 'cancel' }, { text: t(c.label), style: c.danger ? 'destructive' : 'default', onPress: () => { run(a) } },
    ])
  }

  return (
    <Card style={{ padding: space.md }}>
      <Row gap={space.sm}>
        <Avatar src={p.avatar_url} name={name} size={40} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold size={18} accessibilityRole="header" numberOfLines={1}>{name}</Txt>
          <Txt size={12} muted selectable numberOfLines={2}>
            {[p.email, p.last_login ? t('vu le {date}', { date: dayTime(p.last_login, locale()) }) : t('Jamais connecté')].join(' · ')}
          </Txt>
        </View>
      </Row>
      <Row wrap gap={4} style={{ alignItems: 'center' }}>
        {st ? <Pill tone={STATUS_TONE[st]}>{t(STATUS_LABEL[st])}</Pill> : <Pill>{t('Sans adhésion')}</Pill>}
        <Pill tone="purple">{t(p.owner ? 'Propriétaire' : ROLE_LABEL[role])}</Pill>
        {badgesOf(p).filter(b => b.label === 'Bêta' || b.label === 'Désactivé').map(b => <Pill key={b.label} tone={b.tone}>{t(b.label)}</Pill>)}
        {n ? <Pill tone="info">{n > 1 ? t('{n} exceptions', { n }) : t('1 exception')}</Pill> : null}
        <Txt size={12} muted>{usage}</Txt>
      </Row>
      {acts.length ? (
        <>
          <Divider />
          {acts.includes('give') ? <SwitchRow label={t('Envoyer l’e-mail de bienvenue')} value={mail} onChange={setMail} /> : null}
          <Row wrap gap={space.sm}>
            {acts.map(a => <Button key={a} kind={ACTION[a].kind} title={t(ACTION[a].label)} onPress={() => act(a)} style={{ flexGrow: 1 }} />)}
          </Row>
        </>
      ) : p.owner ? <Msg>{t('Propriétaire de la plateforme : rien ne se change ici.')}</Msg> : null}
    </Card>
  )
}

function Quotas({ p, onSaved }: { p: AdminProfile; onSaved: (p: AdminProfile) => void }) {
  const [before, setBefore] = useState(() => personalDraft(p.accounts))
  const [draft, setDraft] = useState(before)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState(false)
  const changes = ruleChanges(before, draft)
  const save = async () => {
    setErr(''); setOk(false)
    if (changes.invalid.length) { setErr(t('Un quota est un nombre entier, ou vide pour la règle globale.')); return }
    try {
      const next = await adminCall(() => setUserQuotas(p.id, changes.rules))
      const d = personalDraft(next.accounts)
      setBefore(d); setDraft(d); setOk(true)
      onSaved(next)
    } catch (e) { setErr(adminError(e)) }
  }
  return (
    <>
      <View style={{ gap: 2, paddingTop: space.sm }}>
        <Label>{t('Comptes et quotas')}</Label>
        <Txt size={12} muted>{t('Par compte connecté, sur 24 h glissantes. Champ vide = règle globale (vue Quotas).')}</Txt>
      </View>
      {!p.accounts.length ? <Txt small muted>{t('Aucun compte connecté.')}</Txt> : null}
      {p.accounts.map(a => (
        <AccountQuotas key={`${a.platform}${a.id}`} a={a} draft={draft} onChange={(k, v) => { setOk(false); setDraft({ ...draft, [k]: v }) }} />
      ))}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {ok ? <Msg kind="ok">{t('Quotas enregistrés.')}</Msg> : null}
      {p.accounts.length ? (
        <Button kind="primary" icon="check" title={t('Enregistrer les quotas')} onPress={save} disabled={!changes.rules.length && !changes.invalid.length} />
      ) : null}
    </>
  )
}

function AccountQuotas({ a, draft, onChange }: { a: QuotaAccount; draft: Record<string, string>; onChange: (key: string, v: string) => void }) {
  const color = useToneColor()
  return (
    <Card>
      <Row>
        <PlatformLogo platform={a.platform} size={16} />
        <Txt bold numberOfLines={1} style={{ flex: 1 }}>{a.name}</Txt>
        <Txt size={12} muted>{PLATFORM_LABEL[a.platform]}</Txt>
      </Row>
      {a.kinds.map(k => {
        const key = draftKey(a.platform, k.kind)
        return (
          <View key={k.kind} style={{ gap: 6, paddingTop: space.sm }}>
            <Row style={{ justifyContent: 'space-between' }}>
              <Txt small bold>{t(kindLabel(k.kind))}</Txt>
              <Txt small muted>
                {k.limit == null ? t('{used} · sans limite', { used: k.used })
                  : k.limit === 0 ? t('bloqué') : t('{used} / {limit} sur 24 h', { used: k.used, limit: k.limit })}
              </Txt>
            </Row>
            <Bar value={k.limit ? k.used : k.limit === 0 ? 1 : 0} max={k.limit || 1} color={color(quotaTone(k))} />
            <Row style={{ justifyContent: 'space-between', alignItems: 'flex-end' }}>
              <Txt size={12} muted style={{ flex: 1 }}>{t(quotaSource(k))}</Txt>
              <View style={{ width: 120 }}>
                <Field label={t('Ma règle')} value={draft[key] ?? ''} placeholder={t('globale')} keyboardType="number-pad" inputMode="numeric"
                  onChangeText={v => onChange(key, v)} />
              </View>
            </Row>
          </View>
        )
      })}
    </Card>
  )
}
