// Administration → profil d'une personne : adhésion et rôle, puis une carte par app (accès, et ses fonctionnalités
// quand l'app est ouverte), puis ses comptes connectés avec le quota de chaque nature et ses règles personnelles.
// Règles : features/admin/logic.ts.
import { Stack, useLocalSearchParams } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import {
  getAdminUser, giveAccessWithEmail, setUserFeature, setUserMembership, setUserQuotas,
  type AdminProfile, type AdminUser, type ProfileApp, type QuotaAccount, type UserFeature,
} from '../../../lib/api-admin'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { Avatar, Button, Card, Divider, Field, H1, Label, Msg, PlatformLogo, Row, Screen, Seg, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { space } from '../../../ui/theme'
import { PLATFORM_LABEL } from '../../../lib/api'
import {
  ROLE_LABEL, STATUS_LABEL, STATUS_TONE, appName, badgesOf, choiceOf, draftKey, enabledOf, featureSource, kindLabel,
  memberActions, overridesOf, personalDraft, quotaSource, quotaTone, roleOf, ruleChanges, statusOf, type Choice, type MemberAction,
} from '../../../features/admin/logic'
import { Bar, Pill, SwitchRow, day, dayTime, useAdminData, useToneColor } from '../../../features/admin/ui'
import { adminCall, adminError } from '../../../features/admin/stepup'

const ACTION: Record<MemberAction, { label: string; message?: string; danger?: boolean; kind: 'primary' | 'secondary' | 'danger' }> = {
  give: { label: 'Donner l’accès', kind: 'primary' },
  waitlist: { label: 'Remettre en liste d’attente', message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', danger: true, kind: 'secondary' },
  block: { label: 'Refuser', message: 'Refuser l’accès à CM de {name} ?', danger: true, kind: 'danger' },
  admin: { label: 'Nommer admin de CM', message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', kind: 'secondary' },
  unadmin: { label: 'Retirer le rôle admin', message: 'Retirer le rôle admin de CM à {name} ?', danger: true, kind: 'danger' },
}

export default function AdminUserProfile() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const uid = Number(id)
  const { data: p, setData, err, setErr, reload, refresh, refreshing } = useAdminData(() => getAdminUser(uid), [uid])
  const name = p ? p.name || p.email : ''

  const pickFeature = async (f: UserFeature, enabled: boolean | null) => {
    setErr('')
    try {
      await adminCall(() => setUserFeature(uid, f.key, enabled))
      await reload()
    } catch (e) { setErr(adminError(e)) }
  }

  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Stack.Screen options={{ title: name || t('Profil') }} />
      {err ? <><Msg kind="err">{err}</Msg>{!p ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
      {!p && !err ? <Skeleton h={140} n={3} /> : null}
      {p ? (
        <>
          <Membership p={p} onChange={u => setData({ ...p, ...u, accounts: p.accounts })} onError={setErr} reread={reload} />
          <View style={{ gap: 2 }}>
            <Label>{t('Apps et fonctionnalités')}</Label>
            <Txt size={12} muted>{t('« Par défaut » suit le réglage global ; la source du réglage s’affiche sous chaque ligne.')}</Txt>
          </View>
          {p.apps.map(a => <AppCard key={a.app} a={a} onPick={pickFeature} />)}
          <Quotas p={p} onSaved={setData} />
        </>
      ) : null}
    </Screen>
  )
}

function Membership({ p, onChange, onError, reread }:
  { p: AdminProfile; onChange: (u: AdminUser) => void; onError: (e: string) => void; reread: () => Promise<void> }) {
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
    <Card>
      <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
        <Avatar src={p.avatar_url} name={name} size={56} />
        <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
          <H1>{name}</H1>
          <Txt size={12} muted selectable>
            {[p.email, t('inscrit le {date}', { date: day(p.created_at, locale()) }),
              p.last_login ? t('vu le {date}', { date: dayTime(p.last_login, locale()) }) : t('Jamais connecté')].join(' · ')}
          </Txt>
          <Row wrap gap={4}>
            {st ? <Pill tone={STATUS_TONE[st]}>{t(STATUS_LABEL[st])}</Pill> : <Pill>{t('Sans adhésion')}</Pill>}
            <Pill tone="purple">{t(p.owner ? 'Propriétaire' : ROLE_LABEL[role])}</Pill>
            {badgesOf(p).filter(b => b.label === 'Bêta' || b.label === 'Désactivé').map(b => <Pill key={b.label} tone={b.tone}>{t(b.label)}</Pill>)}
            {n ? <Pill tone="info">{n > 1 ? t('{n} exceptions', { n }) : t('1 exception')}</Pill> : null}
          </Row>
        </View>
      </Row>
      {acts.length ? (
        <>
          <Divider />
          {acts.includes('give') ? <SwitchRow label={t('Envoyer l’e-mail de bienvenue')} value={mail} onChange={setMail} /> : null}
          {acts.map(a => <Button key={a} kind={ACTION[a].kind} title={t(ACTION[a].label)} onPress={() => act(a)} />)}
        </>
      ) : p.owner ? <Msg>{t('Propriétaire de la plateforme : rien ne se change ici.')}</Msg> : null}
    </Card>
  )
}

function Source({ f }: { f: UserFeature }) {
  const s = featureSource(f)
  return <Txt size={12} muted>{t(s.text, s.vars)}</Txt>
}

function AppCard({ a, onPick }: { a: ProfileApp; onPick: (f: UserFeature, enabled: boolean | null) => Promise<void> }) {
  const open = a.access ? a.access.on : true
  const access = a.access
  return (
    <Card>
      <Txt bold size={16}>{appName(a.app)}</Txt>
      {access ? (
        <>
          <Source f={access} />
          <Seg label={t('Accès à {app}', { app: appName(a.app) })} value={access.on ? 'on' : 'off'}
            onChange={v => { if ((v === 'on') !== access.on) onPick(access, v === 'on') }}
            options={[['on', t('Activer')], ['off', t('Refuser')]]} />
          {access.override != null
            ? <Button small kind="ghost" title={t('Revenir au réglage par défaut')} onPress={() => onPick(access, null)} />
            : null}
        </>
      ) : null}
      {open ? a.features.map(f => (
        <View key={f.key} style={{ gap: 6, paddingTop: space.sm }}>
          <Row style={{ justifyContent: 'space-between' }}>
            <Txt bold style={{ flex: 1 }}>{f.label}</Txt>
            <Pill tone={f.on ? 'ok' : 'danger'}>{f.on ? t('Activée') : t('Désactivée')}</Pill>
          </Row>
          <Source f={f} />
          <Seg<Choice> label={f.label} value={choiceOf(f)} onChange={c => { if (c !== choiceOf(f)) onPick(f, enabledOf(c)) }}
            options={[['on', t('Activée')], ['default', t('Par défaut')], ['off', t('Désactivée')]]} />
        </View>
      )) : <Txt small muted>{t('App refusée : ses fonctionnalités sont masquées et refusées par l’API.')}</Txt>}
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
      {p.quota_exempt ? <Msg>{t('Sans quota : les règles ne s’appliquent pas à cette personne.')}</Msg> : null}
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
