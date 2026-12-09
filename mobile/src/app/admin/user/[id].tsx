// Administration → profil d'une personne : en-tête compact (adhésion, rôle, comptes et stockage), interrupteur « MCP
// disponible » (features/admin/mcp.tsx), puis quatre onglets gardés montés pour ne pas perdre un brouillon en passant
// de l'un à l'autre : apps et fonctionnalités (features/admin/UserApps.tsx), réseaux et natures
// (features/admin/networks.tsx), quotas (features/admin/UserQuotas.tsx), stockage des médias
// (features/admin/UserStorage.tsx).
// Règles : features/admin/logic.ts et core/admin-profile.ts.
import { Stack, useLocalSearchParams } from 'expo-router'
import { useState, type ReactNode } from 'react'
import { View } from 'react-native'
import { getAdminUser, getAdminUserNetworks, giveAccessWithEmail, setUserMembership, type AdminProfile, type AdminUser } from '../../../lib/api-admin'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { Avatar, Button, Card, Divider, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { space } from '../../../ui/theme'
import {
  ROLE_LABEL, STATUS_LABEL, STATUS_TONE, badgesOf, memberActions, overridesOf, roleOf, statusOf, type MemberAction,
} from '../../../features/admin/logic'
import { Pill, SwitchRow, TabBar, dayTime, quotaSize, size, useAdminData } from '../../../features/admin/ui'
import { adminCall, adminError } from '../../../features/admin/stepup'
import { UserNetworks } from '../../../features/admin/networks'
import { UserApps } from '../../../features/admin/UserApps'
import { UserQuotas } from '../../../features/admin/UserQuotas'
import { UserStorage, useUserStorage } from '../../../features/admin/UserStorage'
import { UserMcpSwitch } from '../../../features/admin/mcp'
import { sortAdminNetworks } from '../../../core/network-admin.ts'
import {
  PROFILE_TABS, appsExceptionCount, networksOpenCount, personalRuleCount, profileTabSummary, type ProfileTab,
} from '../../../core/admin-profile.ts'

const ACTION: Record<MemberAction, { label: string; message?: string; danger?: boolean; kind: 'primary' | 'secondary' | 'danger' }> = {
  give: { label: 'Donner l’accès', kind: 'primary' },
  waitlist: { label: 'Remettre en liste d’attente', message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', danger: true, kind: 'secondary' },
  block: { label: 'Refuser', message: 'Refuser l’accès à CM de {name} ?', danger: true, kind: 'danger' },
  admin: { label: 'Nommer admin de CM', message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', kind: 'secondary' },
  unadmin: { label: 'Retirer le rôle admin', message: 'Retirer le rôle admin de CM à {name} ?', danger: true, kind: 'danger' },
}

const TAB_LABEL: Record<ProfileTab, string> = { apps: 'Apps', reseaux: 'Réseaux', quotas: 'Quotas', stockage: 'Stockage' }
const PANEL_LABEL: Record<ProfileTab, string> = {
  apps: 'Apps et fonctionnalités', reseaux: 'Réseaux et natures', quotas: 'Quotas', stockage: 'Stockage des médias',
}

export default function AdminUserProfile() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const uid = Number(id)
  const { data: p, setData, err, setErr, reload } = useAdminData(() => getAdminUser(uid), [uid])
  const name = p ? p.name || p.email : ''
  const nets = useAdminData(() => getAdminUserNetworks(uid).then(sortAdminNetworks), [uid])
  const [tab, setTab] = useState<ProfileTab>('apps')
  const [refreshing, setRefreshing] = useState(false)
  const storage = useUserStorage({ id: uid, email: p?.email ?? '' })
  // Un réglage de réseau ou de nature change aussi la grille des quotas et l'utilisation des comptes.
  const reloadNets = async () => { await Promise.all([reload(), nets.reload()]) }
  const refreshAll = async () => {
    setRefreshing(true)
    try { await Promise.all([reload(), nets.reload(), storage.reload()]) } finally { setRefreshing(false) }
  }

  const summaryOf = (k: ProfileTab) => {
    if (!p) return null
    const v = profileTabSummary(k, {
      exceptions: appsExceptionCount(p.apps), networks: nets.data ? networksOpenCount(nets.data) : null,
      rules: personalRuleCount(p.quota_rules), storage: !storage.eff ? null : storage.eff.bytes ? storage.percent : 'unlimited',
    })
    return v ? t(...v) : null
  }

  return (
    <Screen onRefresh={refreshAll} refreshing={refreshing}>
      <Stack.Screen options={{ title: name || t('Profil') }} />
      {err ? <><Msg kind="err">{err}</Msg>{!p ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
      {!p && !err ? <Skeleton h={140} n={3} /> : null}
      {p ? (
        <>
          <ProfileHeader p={p} usage={usageText(p, storage)} onChange={u => setData({ ...p, ...u, accounts: p.accounts })} onError={setErr} reread={reload} />
          <UserMcpSwitch p={p} onChanged={setData} />
          <TabBar label={t('Sections du profil')} value={tab} onChange={setTab}
            tabs={PROFILE_TABS.map(k => ({ key: k, label: t(TAB_LABEL[k]), summary: summaryOf(k) }))} />
          <Panel tab="apps" current={tab}>
            <UserApps userId={uid} apps={p.apps} mcp={!!p.mcp?.enabled} onChanged={reload} />
          </Panel>
          <Panel tab="reseaux" current={tab}>
            <NetworksState nets={nets} />
            <UserNetworks userId={uid} apps={p.apps} networks={nets.data} mcp={!!p.mcp?.enabled} onChanged={reloadNets} />
          </Panel>
          <Panel tab="quotas" current={tab}>
            <NetworksState nets={nets} />
            <UserQuotas p={p} networks={nets.data} onSaved={next => { setData(next); nets.reload() }} />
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
