// Administration → Utilisateurs (comme cm.chapote.fr/admin/utilisateurs) : les personnes de CM (recherche, filtres :
// membres, admins, liste d'attente, refusés, bêta, exceptions), la fiche de chacune (accès à CM, rôle d'admin, exceptions
// par fonctionnalité) et le réglage global de chaque fonctionnalité. Règles : features/admin/logic.ts.
import { useEffect, useRef, useState } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import {
  getAdminUsers, giveAccessWithEmail, setFeatureDefault, setUserFeature, setUserMembership,
  type AdminFeature, type AdminUser, type AdminUsers, type UsersFilter,
} from '../../lib/api-admin'
import { locale, t } from '../../lib/i18n'
import { useSession } from '../../lib/session'
import { Avatar, Button, Card, Chip, Divider, Empty, Label, Msg, Row, Screen, SearchField, Seg, Sheet, Skeleton, Txt } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space, useTheme } from '../../ui/theme'
import {
  ROLE_LABEL, SOURCE_LABEL, STATUS_LABEL, badgesOf, choiceOf, defaultLabel, enabledOf, globalChoiceOf, memberActions, overridesOf,
  roleOf, statusOf, withChoice, type Choice, type GlobalChoice, type MemberAction,
} from '../../features/admin/logic'
import { Pill, SwitchRow, dayTime } from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'

const FILTERS: [UsersFilter, string][] = [
  ['all', 'Membres'], ['waitlist', 'Liste d’attente'], ['admin', 'Admin de CM'], ['blocked', 'Refusés'], ['beta', 'Bêta'], ['override', 'Exceptions'],
]
const ACTION: Record<MemberAction, { label: string; message?: string; danger?: boolean; kind: 'primary' | 'secondary' | 'danger' }> = {
  give: { label: 'Donner l’accès', kind: 'primary' },
  waitlist: { label: 'Remettre en liste d’attente', message: 'Remettre {name} sur la liste d’attente ? La personne n’a plus accès à CM.', danger: true, kind: 'secondary' },
  block: { label: 'Refuser', message: 'Refuser l’accès à CM de {name} ?', danger: true, kind: 'danger' },
  admin: { label: 'Nommer admin de CM', message: 'Nommer {name} admin de CM ? La personne aura accès à l’administration de CM (pas à celle de chapote.fr).', kind: 'secondary' },
  unadmin: { label: 'Retirer le rôle admin', message: 'Retirer le rôle admin de CM à {name} ?', danger: true, kind: 'danger' },
}

export default function AdminUsersScreen() {
  const [tab, setTab] = useState<'people' | 'features'>('people')
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<UsersFilter>('all')
  const [data, setData] = useState<AdminUsers | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const [open, setOpen] = useState<number | null>(null)
  const seq = useRef(0)

  const load = async () => {
    const n = ++seq.current
    try {
      const d = await adminCall(() => getAdminUsers({ q: q.trim() || undefined, filter }))
      if (n === seq.current) { setData(d); setErr('') }
    } catch (e) { if (n === seq.current) setErr(adminError(e) || t('Vérification annulée : touchez « Réessayer ».')) }
  }
  useEffect(() => { const h = setTimeout(load, q ? 300 : 0); return () => clearTimeout(h) }, [q, filter]) // eslint-disable-line react-hooks/exhaustive-deps -- load recréé à chaque rendu : relu seulement quand la recherche ou le filtre change
  const loadMore = async () => {
    if (!data) return
    setMore(true)
    try {
      const d = await adminCall(() => getAdminUsers({ q: q.trim() || undefined, filter, offset: data.items.length }))
      setData({ ...d, items: [...data.items, ...d.items.filter(u => !data.items.some(x => x.id === u.id))] })
    } catch (e) { setErr(adminError(e)) } finally { setMore(false) }
  }
  const putUser = (u: AdminUser) => setData(d => d && { ...d, items: d.items.map(x => x.id === u.id ? u : x) })
  const putFeature = (f: AdminFeature) => setData(d => d && { ...d, features: d.features.map(x => x.key === f.key ? f : x) })
  const current = data?.items.find(u => u.id === open) || null
  const counts = data?.counts

  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={load}>
        <Seg label={t('Vue')} value={tab} onChange={setTab} options={[['people', t('Personnes')], ['features', t('Fonctionnalités')]]} />
        {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={load} /></> : null}
        {tab === 'people' ? (
          <>
            <SearchField value={q} onChangeText={setQ} placeholder={t('Nom ou e-mail')} />
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
              {FILTERS.map(([k, l]) => {
                const n = k === 'all' ? counts?.total : k === 'waitlist' ? counts?.waitlist : k === 'override' ? counts?.overrides : undefined
                return <Chip key={k} label={n != null ? `${t(l)} · ${n}` : t(l)} selected={filter === k} onPress={() => setFilter(k)} />
              })}
            </ScrollView>
            {!data && !err ? <Skeleton h={64} n={6} /> : null}
            {data && !data.items.length ? <Empty title={t('Personne ici')} icon="users">{q ? t('Aucun résultat pour cette recherche.') : null}</Empty> : null}
            {data?.items.length ? (
              <Card style={{ paddingVertical: space.sm }}>
                {data.items.map((u, i) => (
                  <View key={u.id}>
                    {i ? <Divider /> : null}
                    <PersonRow u={u} onPress={() => setOpen(u.id)} />
                  </View>
                ))}
              </Card>
            ) : null}
            {data && data.items.length < data.total
              ? <Button title={t('Voir plus ({n} sur {total})', { n: data.items.length, total: data.total })} onPress={loadMore} loading={more} />
              : null}
          </>
        ) : (
          <Features features={data?.features || null} onChange={putFeature} onError={setErr} />
        )}
      </Screen>
      {current ? <UserSheet u={current} features={data?.features || []} onChange={putUser} onClose={() => setOpen(null)} reread={load} /> : null}
    </View>
  )
}

function PersonRow({ u, onPress }: { u: AdminUser; onPress: () => void }) {
  const { c } = useTheme()
  const st = statusOf(u)
  const n = overridesOf(u)
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={u.name || u.email}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: 10, opacity: pressed ? 0.6 : 1 })}>
      <Avatar src={u.avatar_url} name={u.name || u.email} size={40} />
      <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
        <Txt bold numberOfLines={1}>{u.name || u.email}</Txt>
        <Txt size={12} muted numberOfLines={1}>{u.email}</Txt>
        <Row wrap gap={4}>
          {badgesOf(u).map(b => <Pill key={b.label} tone={b.tone}>{t(b.label)}</Pill>)}
          {!badgesOf(u).length && st ? <Pill tone="ok">{t(STATUS_LABEL[st])}</Pill> : null}
          {n ? <Pill tone="info">{n > 1 ? t('{n} exceptions', { n }) : t('1 exception')}</Pill> : null}
        </Row>
      </View>
      <Txt size={12} faint>{u.last_login ? dayTime(u.last_login, locale()) : t('Jamais')}</Txt>
    </Pressable>
  )
}

function UserSheet({ u, features, onChange, onClose, reread }: { u: AdminUser; features: AdminFeature[]; onChange: (u: AdminUser) => void; onClose: () => void; reread: () => Promise<void> }) {
  const { me } = useSession()
  const [err, setErr] = useState('')
  const [mail, setMail] = useState(true)
  const acts = memberActions(u, me?.id)
  const st = statusOf(u)
  const role = roleOf(u)

  const run = async (a: MemberAction) => {
    setErr('')
    try {
      if (a === 'give' && mail) { await adminCall(() => giveAccessWithEmail(u.id)); await reread() }
      else onChange(await adminCall(() => setUserMembership(u.id,
        a === 'admin' ? { role: 'admin' } : a === 'unadmin' ? { role: 'member' }
          : { status: a === 'give' ? 'active' : a === 'waitlist' ? 'waitlist' : 'blocked' })))
    } catch (e) { setErr(adminError(e)) }
  }
  const act = (a: MemberAction) => {
    const c = ACTION[a]
    if (!c.message) return run(a)
    showDialog(t(c.label), t(c.message, { name: u.name || u.email }), [
      { text: t('Annuler'), style: 'cancel' }, { text: t(c.label), style: c.danger ? 'destructive' : 'default', onPress: () => { run(a) } },
    ])
  }
  const choose = async (f: AdminFeature, c: Choice) => {
    if (c === choiceOf(u.features[f.key])) return
    const before = u
    onChange(withChoice(u, f.key, c, f))
    setErr('')
    try { onChange(await adminCall(() => setUserFeature(u.id, f.key, enabledOf(c)))) }
    catch (e) { onChange(before); setErr(adminError(e)) }
  }

  return (
    <Sheet visible title={u.name || u.email} onClose={onClose}>
      <Row gap={space.md}>
        <Avatar src={u.avatar_url} name={u.name || u.email} size={48} />
        <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
          <Txt small selectable numberOfLines={1}>{u.email}</Txt>
          <Row wrap gap={4}>{badgesOf(u).map(b => <Pill key={b.label} tone={b.tone}>{t(b.label)}</Pill>)}</Row>
        </View>
      </Row>
      <Card style={{ gap: 6 }}>
        <Fact k={t('Rôle')} v={t(u.owner ? 'Propriétaire' : ROLE_LABEL[role])} />
        <Fact k={t('Accès à CM')} v={st ? t(STATUS_LABEL[st]) : t('Sans adhésion')} />
        <Fact k={t('Inscription')} v={dayTime(u.created_at, locale())} />
        <Fact k={t('Dernière connexion')} v={u.last_login ? dayTime(u.last_login, locale()) : t('Jamais')} />
      </Card>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {acts.length ? (
        <>
          <Label>{t('Accès et rôle')}</Label>
          {acts.includes('give') ? <SwitchRow label={t('Envoyer l’e-mail de bienvenue')} value={mail} onChange={setMail} /> : null}
          {acts.map(a => <Button key={a} kind={ACTION[a].kind} title={t(ACTION[a].label)} onPress={() => act(a)} />)}
        </>
      ) : u.owner ? <Msg>{t('Propriétaire de la plateforme : rien ne se change ici.')}</Msg> : null}
      {features.length ? <Label>{t('Fonctionnalités')}</Label> : null}
      {features.map(f => {
        const s = u.features[f.key]
        return (
          <View key={f.key} style={{ gap: 6 }}>
            <Row style={{ justifyContent: 'space-between' }}>
              <Txt bold style={{ flex: 1 }}>{f.label}</Txt>
              {s ? <Pill tone={s.on ? 'ok' : 'muted'}>{s.on ? t('Oui') : t('Non')} · {t(SOURCE_LABEL[s.source])}</Pill> : null}
            </Row>
            <Seg label={f.label} value={choiceOf(s)} onChange={c => choose(f, c)}
              options={[['default', t(defaultLabel(s))], ['on', t('Oui')], ['off', t('Non')]]} />
          </View>
        )
      })}
    </Sheet>
  )
}

function Fact({ k, v }: { k: string; v: string }) {
  return <Row style={{ justifyContent: 'space-between' }}><Txt small muted>{k}</Txt><Txt small bold>{v}</Txt></Row>
}

/** Réglage global de chaque fonctionnalité : règle automatique, ou activée / désactivée pour tous. */
function Features({ features, onChange, onError }: { features: AdminFeature[] | null; onChange: (f: AdminFeature) => void; onError: (e: string) => void }) {
  if (!features) return <Skeleton h={110} n={3} />
  const set = async (f: AdminFeature, c: GlobalChoice) => {
    if (c === globalChoiceOf(f)) return
    const apply = async () => { try { onChange(await adminCall(() => setFeatureDefault(f.key, enabledOf(c)))) } catch (e) { onError(adminError(e)) } }
    if (c === 'auto') return apply()
    showDialog(c === 'on' ? t('Activer pour tout le monde ?') : t('Désactiver pour tout le monde ?'),
      t('« {label} » : ce réglage vaut pour toutes les personnes sans exception.', { label: f.label }), [
        { text: t('Annuler'), style: 'cancel' }, { text: t('Confirmer'), onPress: () => { apply() } },
      ])
  }
  return (
    <>
      {features.map(f => (
        <Card key={f.key}>
          <Txt bold>{f.label}</Txt>
          <Txt small muted>{f.description}</Txt>
          {f.auto ? <Txt size={12} faint>{t('Automatique : {regle}', { regle: f.auto })}</Txt> : null}
          <Seg label={f.label} value={globalChoiceOf(f)} onChange={c => set(f, c)}
            options={[['auto', t('Automatique')], ['on', t('Pour tous')], ['off', t('Personne')]]} />
          {f.users_on || f.users_off ? (
            <Txt size={12} muted>{t('Exceptions : {on} activées, {off} désactivées', { on: f.users_on, off: f.users_off })}</Txt>
          ) : null}
        </Card>
      ))}
    </>
  )
}
