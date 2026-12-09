// Administration → Utilisateurs (comme cm.chapote.fr/admin/utilisateurs), trois vues : les personnes de CM (recherche,
// filtres de statut, de rôle et d'app, tri ; une personne ouvre son profil, app/admin/user/[id].tsx), le réglage
// global de chaque fonctionnalité rangé par app (réseaux en tête) avec son « MCP par défaut », sous l'interrupteur
// global du MCP (features/admin/mcp.tsx), et les quotas de tous les comptes connectés avec les règles globales,
// précédés du stockage des médias (espace occupé, quota par défaut, courbe par jour). Règles : features/admin/logic.ts.
import { useRouter } from 'expo-router'
import { useEffect, useRef, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, View } from 'react-native'
import {
  getAdminQuotas, getAdminUsers, getFeatureMcpDefaults, getStorageOverview, setFeatureDefault, setGlobalQuotas, setStorageDefault,
  type AdminApp, type AdminFeature, type AdminQuotas, type AdminUser, type AdminUsers, type QuotaAccount, type UsersFilter, type UsersSort,
} from '../../lib/api-admin'
import { locale, t } from '../../lib/i18n'
import {
  Avatar, Button, Card, Chip, Empty, Field, Label, Msg, PlatformLogo, Row, SCREEN_MAX_WIDTH, SearchField, Seg, Sheet, Skeleton, Txt,
} from '../../ui/kit'
import { List } from '../../ui/list'
import { showDialog } from '../../ui/dialog'
import { space, useTheme } from '../../ui/theme'
import {
  APP_SHORT, STATUS_LABEL, STATUS_TONE, USER_FILTERS, USER_SORTS, appName, appsOf, badgesOf, draftKey, enabledOf, globalChoiceOf,
  globalDraft, groupByApp, kindLabel, knownLimit, overridesOf, ruleChanges, statusOf, usersQuery, type GlobalChoice,
} from '../../features/admin/logic'
import { gbInput, parseGb, storageTone } from '../../core/storage.ts'
import {
  AppSquares, Bar, Pill, QuotaChip, StorageCurve, confirmStorageQuota, dayTime, size, useAdminData, useStorageSeries, useToneColor,
} from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'
import { McpDefaultSetting, McpGlobalCard } from '../../features/admin/mcp'
import { isPlatformFeatureKey } from '../../core/networks.ts'
import { APP_IDS } from '../../core/apps.ts'

type Tab = 'people' | 'features' | 'quotas'
type Item =
  | { key: string; type: 'user'; u: AdminUser }
  | { key: string; type: 'section'; title: string }
  | { key: string; type: 'feature'; f: AdminFeature }
  | { key: string; type: 'account'; a: QuotaAccount }

export default function AdminUsersScreen() {
  const { c } = useTheme()
  const router = useRouter()
  const [tab, setTab] = useState<Tab>('people')
  const people = usePeople()
  const quotas = useQuotas(tab === 'quotas')
  const mcpDefaults = useAdminData(() => (tab === 'features' ? getFeatureMcpDefaults() : Promise.resolve(null)), [tab === 'features'])
  const setMcpDefault = (key: string, value: boolean | null) => mcpDefaults.setData(m => m && { ...m, [key]: value })
  const [rulesOpen, setRulesOpen] = useState(false)
  const openProfile = (id: number) => router.push(`/admin/user/${id}` as never)

  const networkFeatures = (people.data?.features || []).filter(f => isPlatformFeatureKey(f.key))
  const otherFeatures = (people.data?.features || []).filter(f => !isPlatformFeatureKey(f.key))
  const items: Item[] = tab === 'people'
    ? (people.data?.items || []).map(u => ({ key: `u${u.id}`, type: 'user', u }))
    : tab === 'features'
      ? [
        // Réseaux d'abord, à part : désactivé pour tous, un réseau n'est plus proposé à la connexion.
        ...networkFeatures.length ? [{ key: 'snetworks', type: 'section' as const, title: t('Réseaux') }] : [],
        ...networkFeatures.map(f => ({ key: `f${f.key}`, type: 'feature' as const, f })),
        ...groupByApp(otherFeatures).flatMap(g => [
          { key: `s${g.app}`, type: 'section' as const, title: g.app ? appName(g.app) : t('Autres') },
          ...g.items.map(f => ({ key: `f${f.key}`, type: 'feature' as const, f })),
        ]),
      ]
      : (quotas.data?.accounts?.items || []).map(a => ({ key: `a${a.platform}${a.id}`, type: 'account', a }))
  const err = tab === 'quotas' ? quotas.err : people.err
  const reload = tab === 'quotas' ? quotas.load : tab === 'features' ? async () => { await Promise.all([people.load(), mcpDefaults.reload()]) } : people.load

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <List
        style={{ flex: 1 }}
        data={items}
        keyExtractor={i => i.key}
        getItemType={i => i.type}
        extraData={mcpDefaults.data}
        contentInsetAdjustmentBehavior="automatic"
        keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag"
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48, width: '100%', maxWidth: SCREEN_MAX_WIDTH, alignSelf: 'center' }}
        refreshControl={<RefreshControl refreshing={false} onRefresh={reload} tintColor={c.muted} />}
        renderItem={({ item }) => (
          <View style={{ paddingBottom: space.md }}>
            {item.type === 'user' ? <PersonCard u={item.u} onPress={() => openProfile(item.u.id)} />
              : item.type === 'section' ? <Label style={{ paddingTop: space.sm }}>{item.title}</Label>
              : item.type === 'feature' ? <FeatureCard f={item.f} mcpDefaults={mcpDefaults.data} onMcpDefault={setMcpDefault}
                onChange={people.putFeature} onError={people.setErr} />
              : <AccountCard a={item.a} onOwner={openProfile} />}
          </View>
        )}
        ListHeaderComponent={
          <View style={{ gap: space.md, paddingBottom: space.md }}>
            <Seg label={t('Vue')} value={tab} onChange={setTab} options={[['people', t('Personnes')], ['features', t('Fonctions')], ['quotas', t('Quotas')]]} />
            {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={reload} /></> : null}
            {tab === 'people' ? <PeopleHeader p={people} /> : null}
            {tab === 'features' ? <McpGlobalCard /> : null}
            {tab === 'features' && mcpDefaults.err ? <Msg kind="err">{mcpDefaults.err}</Msg> : null}
            {tab === 'quotas' ? <QuotasHeader q={quotas} onRules={() => setRulesOpen(true)} /> : null}
          </View>
        }
        ListEmptyComponent={
          (tab === 'quotas' ? !quotas.data : !people.data) && !err ? <Skeleton h={tab === 'features' ? 110 : 88} n={5} />
            : tab === 'people' ? <Empty title={t('Personne ici')} icon="users">{people.q ? t('Aucun résultat pour cette recherche.') : null}</Empty>
            : tab === 'quotas' ? <Empty title={t('Aucun compte connecté')} icon="users">{quotas.q ? t('Aucun résultat pour cette recherche.') : null}</Empty>
            : null
        }
        ListFooterComponent={
          tab === 'people' && people.data && people.data.items.length < people.data.total
            ? <Button title={t('Charger plus ({n} sur {total})', { n: people.data.items.length, total: people.data.total })} onPress={people.loadMore} loading={people.more} />
            : tab === 'quotas' && quotas.data?.accounts ? (
              <View style={{ gap: space.md }}>
                {quotas.data.accounts.items.length < quotas.data.accounts.total
                  ? <Button title={t('Charger plus ({n} sur {total})', { n: quotas.data.accounts.items.length, total: quotas.data.accounts.total })} onPress={quotas.loadMore} loading={quotas.more} />
                  : null}
                <Txt size={12} muted>{t('Vert : sous 80 % · orange : 80 % et plus · rouge : atteint · gris : sans limite. Touchez la personne : son profil, où se règlent ses quotas personnels.')}</Txt>
              </View>
            ) : null
        }
      />
      {rulesOpen && quotas.data ? <GlobalRules settings={quotas.data} onClose={() => setRulesOpen(false)} onSaved={quotas.load} /> : null}
    </View>
  )
}

function usePeople() {
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<UsersFilter>('all')
  const [app, setApp] = useState<AdminApp | null>(null)
  const [sort, setSort] = useState<UsersSort>('joined')
  const [data, setData] = useState<AdminUsers | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const seq = useRef(0)
  const query = usersQuery({ q, filter, sort, app })

  const load = async () => {
    const n = ++seq.current
    try {
      const d = await adminCall(() => getAdminUsers(query))
      if (n === seq.current) { setData(d); setErr('') }
    } catch (e) { if (n === seq.current) setErr(adminError(e) || t('Vérification annulée : touchez « Réessayer ».')) }
  }
  useEffect(() => { const h = setTimeout(load, q ? 300 : 0); return () => clearTimeout(h) }, [q, filter, sort, app]) // eslint-disable-line react-hooks/exhaustive-deps -- load recréé à chaque rendu : relu seulement quand la recherche, un filtre ou le tri change
  const loadMore = async () => {
    if (!data) return
    setMore(true)
    try {
      const d = await adminCall(() => getAdminUsers({ ...query, offset: data.items.length }))
      setData({ ...d, items: [...data.items, ...d.items.filter(u => !data.items.some(x => x.id === u.id))] })
    } catch (e) { setErr(adminError(e)) } finally { setMore(false) }
  }
  const putFeature = (f: AdminFeature) => setData(d => d && { ...d, features: d.features.map(x => x.key === f.key ? { ...x, ...f } : x) })
  return { q, setQ, filter, setFilter, app, setApp, sort, setSort, data, err, setErr, more, load, loadMore, putFeature }
}

function useQuotas(active: boolean) {
  const [q, setQ] = useState('')
  const [platform, setPlatform] = useState<string | null>(null)
  const [near, setNear] = useState(false)
  const [personal, setPersonal] = useState(false)
  const [data, setData] = useState<AdminQuotas | null>(null)
  const [err, setErr] = useState('')
  const [more, setMore] = useState(false)
  const seq = useRef(0)
  const query = { q: q.trim() || undefined, platform, near, personal }

  const load = async () => {
    const n = ++seq.current
    try {
      const d = await adminCall(() => getAdminQuotas(query))
      if (n === seq.current) { setData(d); setErr('') }
    } catch (e) { if (n === seq.current) setErr(adminError(e) || t('Vérification annulée : touchez « Réessayer ».')) }
  }
  useEffect(() => {
    if (!active) return
    const h = setTimeout(load, q ? 300 : 0)
    return () => clearTimeout(h)
  }, [active, q, platform, near, personal]) // eslint-disable-line react-hooks/exhaustive-deps -- load recréé à chaque rendu : relu seulement à l'ouverture de la vue ou quand un filtre change
  const loadMore = async () => {
    const page = data?.accounts
    if (!data || !page) return
    setMore(true)
    try {
      const d = await adminCall(() => getAdminQuotas({ ...query, offset: page.items.length }))
      const seen = new Set(page.items.map(a => `${a.platform}:${a.id}`))
      setData({ ...d, accounts: d.accounts && { ...d.accounts, items: [...page.items, ...d.accounts.items.filter(a => !seen.has(`${a.platform}:${a.id}`))] } })
    } catch (e) { setErr(adminError(e)) } finally { setMore(false) }
  }
  return { q, setQ, platform, setPlatform, near, setNear, personal, setPersonal, data, err, more, load, loadMore }
}

function PeopleHeader({ p }: { p: ReturnType<typeof usePeople> }) {
  const counts = p.data?.counts
  return (
    <>
      <SearchField value={p.q} onChangeText={p.setQ} placeholder={t('Nom ou e-mail')} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {USER_FILTERS.map(([k, l]) => {
          const n = k === 'all' ? counts?.total : k === 'waitlist' ? counts?.waitlist : k === 'override' ? counts?.overrides : undefined
          return <Chip key={k} label={n != null ? `${t(l)} · ${n}` : t(l)} selected={p.filter === k} onPress={() => p.setFilter(k)} />
        })}
        {APP_IDS.map(a => <Chip key={a} label={appName(a)} selected={p.app === a} onPress={() => p.setApp(p.app === a ? null : a)} />)}
      </ScrollView>
      <Seg label={t('Tri')} value={p.sort} onChange={p.setSort} options={USER_SORTS.map(([k, l]) => [k, t(l)])} />
      {p.data ? <Txt small muted>{p.data.total > 1 ? t('{n} personnes', { n: p.data.total }) : t('{n} personne', { n: p.data.total })}</Txt> : null}
    </>
  )
}

function PersonCard({ u, onPress }: { u: AdminUser; onPress: () => void }) {
  const st = statusOf(u)
  const n = overridesOf(u)
  const accounts = u.accounts?.count ?? 0
  const meta = [
    accounts > 1 ? t('{n} comptes', { n: accounts }) : accounts ? t('1 compte') : t('Aucun compte'),
    n ? (n > 1 ? t('{n} exceptions', { n }) : t('1 exception')) : u.last_login ? dayTime(u.last_login, locale()) : t('Jamais connecté'),
  ].join(' · ')
  return (
    <Card onPress={onPress} accessibilityLabel={u.name || u.email}>
      <Row gap={space.md}>
        <Avatar src={u.avatar_url} name={u.name || u.email} size={40} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt bold numberOfLines={1}>{u.name || u.email}</Txt>
          <Txt size={12} muted numberOfLines={1}>{u.email}</Txt>
        </View>
        {st ? <Pill tone={STATUS_TONE[st]}>{t(STATUS_LABEL[st])}</Pill> : null}
      </Row>
      {badgesOf(u).filter(b => b.tone === 'purple' || b.tone === 'info').length ? (
        <Row wrap gap={4}>{badgesOf(u).filter(b => b.tone === 'purple' || b.tone === 'info').map(b => <Pill key={b.label} tone={b.tone}>{t(b.label)}</Pill>)}</Row>
      ) : null}
      <Row style={{ justifyContent: 'space-between' }}>
        <AppSquares apps={appsOf(u)} />
        <Txt size={12} muted numberOfLines={1} style={{ flexShrink: 1 }}>{meta}</Txt>
      </Row>
    </Card>
  )
}

/** Réglage global d'une fonctionnalité : règle automatique, ou activée / désactivée pour tous ; puis son « MCP par
 *  défaut » une fois les réglages MCP chargés. */
function FeatureCard({ f, mcpDefaults, onMcpDefault, onChange, onError }: {
  f: AdminFeature; mcpDefaults: Record<string, boolean | null> | null; onMcpDefault: (key: string, value: boolean | null) => void
  onChange: (f: AdminFeature) => void; onError: (e: string) => void
}) {
  const set = async (c: GlobalChoice) => {
    if (c === globalChoiceOf(f)) return
    const apply = async () => { try { onChange(await adminCall(() => setFeatureDefault(f.key, enabledOf(c)))) } catch (e) { onError(adminError(e)) } }
    if (c === 'auto') return apply()
    showDialog(c === 'on' ? t('Activer pour tout le monde ?') : t('Désactiver pour tout le monde ?'),
      t('« {label} » : ce réglage vaut pour toutes les personnes sans exception.', { label: f.label }), [
        { text: t('Annuler'), style: 'cancel' }, { text: t('Confirmer'), onPress: () => { apply() } },
      ])
  }
  return (
    <Card>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt bold style={{ flex: 1 }}>{f.label}</Txt>
        {f.kind === 'access' && f.app ? <Pill tone="info">{t('Accès')} · {APP_SHORT[f.app]}</Pill> : null}
      </Row>
      <Txt small muted>{f.description}</Txt>
      {f.auto ? <Txt size={12} faint>{t('Automatique : {regle}', { regle: f.auto })}</Txt> : null}
      <Seg label={f.label} value={globalChoiceOf(f)} onChange={set}
        options={[['auto', t('Automatique')], ['on', t('Pour tous')], ['off', t('Personne')]]} />
      {f.users_on || f.users_off ? (
        <Txt size={12} muted>{t('Exceptions : {on} activées, {off} désactivées', { on: f.users_on, off: f.users_off })}</Txt>
      ) : null}
      {mcpDefaults ? <McpDefaultSetting f={f} value={mcpDefaults[f.key]} onSaved={onMcpDefault} onError={onError} /> : null}
    </Card>
  )
}

function QuotasHeader({ q, onRules }: { q: ReturnType<typeof useQuotas>; onRules: () => void }) {
  const total = q.data?.accounts?.total
  return (
    <>
      <StorageCard />
      <Label style={{ paddingTop: space.sm }}>{t('Comptes connectés')}</Label>
      <Button icon="settings" title={t('Règles globales')} onPress={onRules} disabled={!q.data} />
      <SearchField value={q.q} onChangeText={q.setQ} placeholder={t('Compte ou personne')} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {(q.data?.platforms || []).map(p => (
          <Chip key={p.platform} label={p.label} left={<PlatformLogo platform={p.platform} size={14} />}
            selected={q.platform === p.platform} onPress={() => q.setPlatform(q.platform === p.platform ? null : p.platform)} />
        ))}
        <Chip label={t('80 % et plus')} selected={q.near} onPress={() => q.setNear(!q.near)} />
        <Chip label={t('Règle personnelle')} selected={q.personal} onPress={() => q.setPersonal(!q.personal)} />
      </ScrollView>
      {total != null ? (
        <View style={{ gap: 2 }}>
          <Txt small muted>{total > 1 ? t('{n} comptes connectés', { n: total }) : t('{n} compte connecté', { n: total })}</Txt>
          <Txt size={12} faint>{t('Utilisé / quota sur 24 h, par type de contenu')}</Txt>
        </View>
      ) : null}
    </>
  )
}

function AccountCard({ a, onOwner }: { a: QuotaAccount; onOwner: (id: number) => void }) {
  const { c } = useTheme()
  const owner = a.owner
  return (
    <Card>
      <Row gap={space.md}>
        <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={40} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold numberOfLines={1}>{a.name}</Txt>
          {owner ? (
            <Pressable onPress={() => onOwner(owner.id)} accessibilityRole="link" accessibilityLabel={t('Profil de {name}', { name: owner.name || owner.email })}
              style={({ pressed }) => ({ minHeight: 44, justifyContent: 'center', opacity: pressed ? 0.6 : 1 })}>
              <Txt small color={c.primary} numberOfLines={1}>{owner.name || owner.email}</Txt>
            </Pressable>
          ) : null}
        </View>
        {a.personal_rules ? <Pill tone="info">{t('Règle personnelle')}</Pill> : null}
      </Row>
      <Row wrap gap={6}>{a.kinds.map(k => <QuotaChip key={k.kind} usage={k} />)}</Row>
    </Card>
  )
}

/** Règles globales : par plateforme, un champ par nature acceptée ; vide = sans limite. */
function GlobalRules({ settings, onClose, onSaved }: { settings: AdminQuotas; onClose: () => void; onSaved: () => Promise<void> }) {
  const [before] = useState(() => globalDraft(settings))
  const [draft, setDraft] = useState(before)
  const [err, setErr] = useState('')
  const changes = ruleChanges(before, draft)
  const save = async () => {
    setErr('')
    if (changes.invalid.length) { setErr(t('Un quota est un nombre entier, ou vide pour aucune limite.')); return }
    try {
      await adminCall(() => setGlobalQuotas(changes.rules))
      await onSaved()
      onClose()
    } catch (e) { setErr(adminError(e)) }
  }
  const limits = settings.platforms.flatMap(p => { const k = knownLimit(p); return k ? [`${p.label} : ${t(k.text, k.vars)}`] : [] })
  return (
    <Sheet visible title={t('Règles globales')} onClose={onClose} footer={
      <Row>
        <Button flex title={t('Fermer')} onPress={onClose} />
        <Button flex kind="primary" title={t('Enregistrer')} onPress={save} disabled={!changes.rules.length && !changes.invalid.length} />
      </Row>
    }>
      <Txt small muted>{t('Par compte et par 24 h. Vide = sans limite · s’applique à tout le monde · une règle personnelle ne peut que baisser la limite.')}</Txt>
      <Card style={{ gap: 4 }}>
        <Txt size={12} muted>{t('cm : {n} publications / 24 h par espace', { n: settings.cm_daily_posts.max })}</Txt>
        {limits.map(l => <Txt key={l} size={12} muted>{l}</Txt>)}
      </Card>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {settings.platforms.map(p => (
        <View key={p.platform} style={{ gap: space.sm }}>
          <Row><PlatformLogo platform={p.platform} size={16} /><Label>{p.label}</Label></Row>
          {p.kinds.map(k => {
            const key = draftKey(p.platform, k)
            return (
              <Field key={key} label={t(kindLabel(k))} value={draft[key] ?? ''} placeholder="—" keyboardType="number-pad" inputMode="numeric"
                onChangeText={v => setDraft({ ...draft, [key]: v })} />
            )
          })}
        </View>
      ))}
    </Sheet>
  )
}

/** Stockage des médias : espace occupé face au plafond, tiroirs pleins, quota par défaut (en Go, vide = sans limite),
 *  courbe par jour. Les exceptions se règlent dans le profil de chaque personne. */
function StorageCard() {
  const color = useToneColor()
  const { data: o, setData, err } = useAdminData(getStorageOverview)
  const series = useStorageSeries()
  const [draft, setDraft] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const value = draft ?? gbInput(o?.default_quota_bytes)
  const bytes = parseGb(value)
  const changed = !!o && bytes !== undefined && (bytes || null) !== (o.default_quota_bytes || null)
  const save = async () => {
    setMsg(null)
    if (bytes === undefined) { setMsg({ kind: 'err', text: t('Saisissez un nombre de Go positif (100 000 au plus), ou laissez vide.') }); return }
    try {
      if (!await confirmStorageQuota(o?.default_quota_bytes, bytes)) return
      setData(await adminCall(() => setStorageDefault(bytes || null)))
      setDraft(null); setMsg({ kind: 'ok', text: t('Quota par défaut enregistré.') })
    } catch (e) { setMsg({ kind: 'err', text: adminError(e) }) }
  }
  return (
    <Card>
      <Txt bold size={16}>{t('Stockage des médias')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!o && !err ? <Skeleton h={60} /> : null}
      {o ? (
        <>
          <Txt bold>
            {o.ceiling_bytes
              ? t('{used} sur {ceiling} ({percent} %)', { used: size(o.used_bytes), ceiling: size(o.ceiling_bytes), percent: o.percent ?? 0 })
              : t('{used} · sans plafond', { used: size(o.used_bytes) })}
          </Txt>
          {o.ceiling_bytes ? <Bar value={o.used_bytes} max={o.ceiling_bytes} color={color(storageTone(o.percent))} /> : null}
          <Txt size={12} muted>
            {[t('Tiroirs presque pleins : {n}', { n: o.drawers_almost_full }), t('pleins : {n}', { n: o.drawers_full }),
              t('exceptions : {n}', { n: o.exceptions })].join(' · ')}
          </Txt>
          <Field label={t('Quota par défaut d’un tiroir (Go)')} value={value} placeholder={t('sans limite')} keyboardType="decimal-pad"
            inputMode="decimal" hint={t('Vide ou 0 = sans limite · 1 Go = 1024³ octets')} error={bytes === undefined ? t('Nombre de Go positif, ou vide.') : null}
            onChangeText={v => { setMsg(null); setDraft(v) }} />
          {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
          <Button kind="primary" icon="check" title={t('Enregistrer le quota par défaut')} onPress={save} disabled={!changed} />
        </>
      ) : null}
      <Label style={{ paddingTop: space.sm }}>{t('Espace occupé par jour')}</Label>
      <StorageCurve {...series} title={t('Espace occupé par jour, tous les tiroirs')} />
    </Card>
  )
}
