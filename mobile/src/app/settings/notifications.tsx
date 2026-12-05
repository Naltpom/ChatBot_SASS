// Réglages → Notifications : un seul écran, le même que sur le site (cm/src/pages/settings/Notifications.tsx).
// 1. Où vous prévenir : « Recevoir ici » pour ce téléphone (permission Android, réglages du téléphone quand elle
//    est refusée), puis vos autres appareils (téléphones, navigateurs), un interrupteur chacun.
// 2. Ce qui vous prévient : les types que vos comptes peuvent produire, par rubrique, une pastille par canal
//    (Téléphone = tous vos téléphones, Navigateur = tous vos navigateurs, E-mail). Réglages de la PERSONNE : les
//    mêmes partout. Pastille absente : canal non proposé ; verrouillée : impossible à couper.
// 3. Par compte : une exception (Comme d'habitude / Seulement l'important / Aucune / Personnalisé) ; on règle QUOI,
//    pas PAR OÙ. ?account=<plateforme>:<id> ouvre directement ce compte (lien « Notifications de ce compte »).
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { AppState, Linking, Pressable, Switch, View } from 'react-native'
import { PLATFORM_LABEL, PLATFORMS } from '../../lib/api'
import { getNotifSettings, patchNotifSettings, type AccountMode, type Channel, type NotifAccount, type NotifSettings, type NotifSettingsPatch, type NotifType } from '../../lib/api-notifications'
import { fmtAgo } from '../../lib/format'
import { t } from '../../lib/i18n'
import { enablePush, getPush, pushOn, pushPermission, pushUnsupported, setReceive, type PushState } from '../../lib/push'
import { useSession } from '../../lib/session'
import { byCategory, filterAccounts, importantOf, listTools, offCount, parseAccountKey, sectionsByGroup, toggleOff } from '../../features/notifications/logic'
import { useSaved } from '../../features/settings'
import { Avatar, Button, Card, Chip, Divider, Icon, Label, Msg, PlatformLogo, Screen, SearchField, Sheet, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'

const CHANNELS: Channel[] = ['phone', 'web', 'email']
const MODES: AccountMode[] = ['default', 'important', 'none', 'custom']
const PAGE = 60

const channelLabel = (ch: Channel) => (ch === 'phone' ? t('Téléphone') : ch === 'web' ? t('Navigateur') : t('E-mail'))
function modeText(a: NotifAccount): string {
  if (a.mode === 'important') return t('Seulement l’important')
  if (a.mode === 'none') return t('Aucune')
  if (a.mode === 'custom') {
    const n = offCount(a)
    return n > 1 ? t('Personnalisé · {n} coupés', { n }) : n === 1 ? t('Personnalisé · 1 coupé') : t('Personnalisé')
  }
  return t('Comme d’habitude')
}

export default function NotificationSettings() {
  const router = useRouter()
  const params = useLocalSearchParams<{ account?: string }>()
  const [ok, toast] = useSaved()
  const [data, setData] = useState<NotifSettings | null>(null)
  const [push, setPush] = useState<PushState | null>(null)
  const [perm, setPerm] = useState<'granted' | 'undetermined' | 'denied'>('undetermined')
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Ce téléphone d'abord (son `device_id` le marque « current »), puis les réglages de la personne.
  const load = useCallback(async () => {
    setLoadErr(null)
    const p = await getPush().catch(() => null)
    setPush(p)
    setPerm(await pushPermission())
    try { setData(await getNotifSettings(p?.device_id)) } catch (e) { setLoadErr((e as Error).message) }
  }, [])
  useEffect(() => { load() }, [load])
  // Retour des réglages du téléphone (permission accordée ou retirée là-bas) : état relu.
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') pushPermission().then(setPerm).catch(() => {}) })
    return () => sub.remove()
  }, [])

  const save = async (body: NotifSettingsPatch, optimistic?: NotifSettings) => {
    const before = data
    setErr(null)
    if (optimistic) setData(optimistic)
    try { setData(await patchNotifSettings(body, push?.device_id)); ok() } catch (e) { setData(before); setErr((e as Error).message) }
  }
  const setChannel = (x: NotifType, ch: Channel, on: boolean) => {
    if (!data) return
    const types = data.types.map(y => (y.key === x.key ? { ...y, channels: { ...y.channels, [ch]: { ...y.channels[ch]!, on } } } : y))
    save({ prefs: { [x.key]: { [ch]: on } } }, { ...data, types })
  }
  const setDevice = (kind: 'phone' | 'browser', id: number, enabled: boolean) => {
    if (!data) return
    const d = data.devices
    save({ devices: [{ kind, id, enabled }] }, { ...data, devices: kind === 'phone'
      ? { ...d, phones: d.phones.map(p => (p.id === id ? { ...p, enabled } : p)) }
      : { ...d, browsers: d.browsers.map(b => (b.id === id ? { ...b, enabled } : b)) } })
  }
  const setAccounts = (changes: Record<string, { mode: AccountMode; off: string[] }>) => {
    if (!data) return
    save({ accounts: changes }, { ...data, accounts: data.accounts.map(a => (changes[a.key] ? { ...a, ...changes[a.key] } : a)) })
  }

  // « Recevoir ici » : la première fois, permission du téléphone et jeton ; ensuite un simple interrupteur (le
  // jeton reste : le site peut le réactiver).
  const setHere = async (on: boolean) => {
    setErr(null); setBusy(true)
    try {
      let p: PushState | string
      // Permission retirée dans Android (jeton encore là) : on la redemande, comme la première fois.
      if (!on) p = await setReceive(false)
      else if (push?.enabled && perm === 'granted') p = await setReceive(true)
      else p = await enablePush()
      setPerm(await pushPermission())
      if (typeof p === 'string') { setErr(p); return }
      setPush(p)
      setData(await getNotifSettings(p.device_id))
      ok()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const wanted = parseAccountKey(params.account)
  const opened = wanted ? data?.accounts.find(a => a.key === wanted) ?? null : null
  const openAccount = (k: string) => router.setParams({ account: k })
  const closeSheet = () => router.setParams({ account: undefined as never })

  if (loadErr) return <Screen><Msg kind="err">{loadErr}</Msg><Button title={t('Réessayer')} onPress={load} /></Screen>
  if (!data) return <Screen><Skeleton h={120} n={3} /></Screen>
  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={load}>
        <Txt small muted>{t('Les mêmes réglages sur tous vos appareils.')}</Txt>
        {err ? <Msg kind="err">{err}</Msg> : null}
        {wanted && !opened ? <Msg>{t('Ce compte ne fait pas partie de vos comptes : rien à régler pour lui ici.')}</Msg> : null}
        <Where data={data} push={push} perm={perm} busy={busy} onHere={setHere} onDevice={setDevice} />
        <Matrix data={data} onChange={setChannel} />
        {data.accounts.length > 0 ? <Accounts data={data} onOpen={openAccount} onBatch={setAccounts} /> : null}
        <Txt size={12} muted center>{t('La cloche en haut de l’écran garde 30 jours d’historique, même ce que vous coupez ; sa pastille ne compte que ce que vous voulez voir.')}</Txt>
      </Screen>
      <AccountSheet a={opened} types={data.types} onClose={closeSheet} onChange={c => opened && setAccounts({ [opened.key]: c })} />
      {toast}
    </View>
  )
}

// --------------------------------------------------------------------------
// 1. Où vous prévenir
// --------------------------------------------------------------------------

function DeviceRow({ title, sub, value, onChange, disabled, label }: { title: string; sub: string; value?: boolean; onChange?: (v: boolean) => void; disabled?: boolean; label: string }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52 }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt numberOfLines={1}>{title}</Txt>
        <Txt size={12} muted>{sub}</Txt>
      </View>
      {onChange ? <Switch value={!!value} onValueChange={onChange} disabled={disabled} accessibilityLabel={label} trackColor={{ true: c.primary }} /> : null}
    </View>
  )
}

function Where({ data, push, perm, busy, onHere, onDevice }: {
  data: NotifSettings; push: PushState | null; perm: 'granted' | 'undetermined' | 'denied'; busy: boolean
  onHere: (on: boolean) => void; onDevice: (kind: 'phone' | 'browser', id: number, on: boolean) => void
}) {
  const unsupported = pushUnsupported()
  const blocked = !unsupported && perm === 'denied'
  const on = pushOn(push) && perm === 'granted'
  const state = unsupported ? t('Pas disponible ici') : blocked ? t('Refusées dans les réglages du téléphone') : on ? t('Activées') : t('Désactivées')
  const others = [
    ...data.devices.phones.filter(p => !p.current && p.id !== push?.device_id).map(p => ({ kind: 'phone' as const, id: p.id, name: p.name || t('Téléphone'), on: p.enabled, can: p.push, last: p.last_used_at })),
    ...data.devices.browsers.map(b => ({ kind: 'browser' as const, id: b.id, name: b.label, on: b.enabled, can: true, last: b.last_used_at })),
  ]
  return (
    <Card>
      <Label>{t('Où vous prévenir')}</Label>
      <DeviceRow title={t('Recevoir ici')} sub={`${t('Ce téléphone')} · ${state}`} value={on} onChange={onHere} disabled={busy || !!unsupported || blocked} label={t('Recevoir ici')} />
      {unsupported ? <Msg kind="info">{unsupported}</Msg> : null}
      {blocked ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="warn">{t('Les notifications de Chapote CM sont refusées sur ce téléphone. Ouvrez les réglages du téléphone, autorisez « Notifications », puis revenez ici.')}</Msg>
          <Button small icon="settings" title={t('Ouvrir les réglages du téléphone')} onPress={() => { Linking.openSettings().catch(() => {}) }} />
        </View>
      ) : null}
      {!unsupported && !blocked && !on && !push?.enabled ? <Txt size={12} muted>{t('Le téléphone vous demandera votre accord la première fois.')}</Txt> : null}
      {others.length ? <>
        <Divider />
        <Txt small bold>{t('Vos autres appareils')}</Txt>
        {others.map(d => (
          <DeviceRow key={`${d.kind}${d.id}`} title={d.name}
            sub={[d.kind === 'phone' ? t('Téléphone (app Chapote CM)') : t('Navigateur'), d.last ? t('utilisé {ago}', { ago: fmtAgo(d.last) }) : '',
              d.can ? '' : t('notifications pas autorisées dans l’app')].filter(Boolean).join(' · ')}
            value={d.on} onChange={d.can ? v => onDevice(d.kind, d.id, v) : undefined} label={t('Prévenir sur {name}', { name: d.name })} />
        ))}
      </> : null}
      <Txt size={12} muted>{t('E-mail : {email}. Seulement les alertes que vous cochez ci-dessous, jamais vos commentaires ni vos messages.', { email: data.email })}</Txt>
    </Card>
  )
}

// --------------------------------------------------------------------------
// 2. Ce qui vous prévient
// --------------------------------------------------------------------------

function Matrix({ data, onChange }: { data: NotifSettings; onChange: (x: NotifType, ch: Channel, on: boolean) => void }) {
  const { c } = useTheme()
  const router = useRouter()
  return (
    <Card>
      <Label>{t('Ce qui vous prévient')}</Label>
      <Txt size={12} muted>{t('Téléphone : tous vos téléphones. Navigateur : tous vos navigateurs. Réglable même avant d’autoriser un appareil.')}</Txt>
      {data.accounts.length === 0 ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="info">{t('Connectez un compte : ses publications, échecs et commentaires apparaîtront ici, à régler de la même façon.')}</Msg>
          <Button small kind="ghost" icon="right" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />
        </View>
      ) : null}
      {byCategory(data.types, data.categories).map(cat => (
        <View key={cat.key} style={{ gap: space.sm, marginTop: space.sm }}>
          <Txt bold>{cat.label}</Txt>
          {cat.types.map((x, i) => (
            <View key={x.key} style={{ gap: space.sm, paddingTop: i ? space.sm : 0, borderTopWidth: i ? 1 : 0, borderTopColor: c.border }}>
              <View style={{ gap: 2 }}>
                <Txt>{x.label}</Txt>
                <Txt small muted>{x.description}</Txt>
                {x.always.includes('email') ? <Txt size={12} muted>{(x.key === 'new_login' ? t('Cloche et e-mail toujours actifs : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.') : t('Cloche et e-mail toujours actifs : sinon les publications de ce compte restent en pause sans que vous le sachiez.'))}</Txt> : null}
              </View>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }} accessibilityLabel={x.label}>
                {CHANNELS.map(ch => {
                  const s = x.channels[ch]
                  if (!s) return null
                  return <Chip key={ch} label={channelLabel(ch)} selected={s.on} icon={s.locked ? 'shield' : s.on ? 'check' : undefined}
                    onPress={s.locked ? undefined : () => onChange(x, ch, !s.on)} />
                })}
              </View>
            </View>
          ))}
        </View>
      ))}
    </Card>
  )
}

// --------------------------------------------------------------------------
// 3. Par compte
// --------------------------------------------------------------------------

function AccountRow({ a, onOpen }: { a: NotifAccount; onOpen: (k: string) => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={() => onOpen(a.key)} accessibilityRole="button" accessibilityLabel={`${a.name || PLATFORM_LABEL[a.platform]}, ${modeText(a)}`}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 56, opacity: pressed ? 0.6 : 1 })}>
      <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={36} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt numberOfLines={1}>{a.name || PLATFORM_LABEL[a.platform]}</Txt>
        <Txt size={12} muted={a.mode === 'default'} bold={a.mode !== 'default'} numberOfLines={1}>{modeText(a)}</Txt>
      </View>
      <Icon name="right" size={16} color={c.muted} />
    </Pressable>
  )
}

function Rows({ list, onOpen }: { list: NotifAccount[]; onOpen: (k: string) => void }) {
  const [n, setN] = useState(PAGE)
  return <>
    {list.slice(0, n).map(a => <AccountRow key={a.key} a={a} onOpen={onOpen} />)}
    {list.length > n ? <Button small kind="ghost" title={t('Afficher {n} de plus', { n: Math.min(PAGE, list.length - n) })} onPress={() => setN(n + PAGE)} /> : null}
  </>
}

function Section({ name, list, onOpen, onBatch }: { name: string; list: NotifAccount[]; onOpen: (k: string) => void; onBatch: (mode: AccountMode) => void }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  return (
    <View style={{ borderTopWidth: 1, borderTopColor: c.border }}>
      <Pressable onPress={() => setOpen(!open)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        style={{ flexDirection: 'row', alignItems: 'center', minHeight: 48, gap: space.sm }}>
        <Txt bold style={{ flex: 1 }} numberOfLines={1}>{name} <Txt small muted>· {list.length}</Txt></Txt>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}><Icon name="down" size={16} color={c.muted} /></View>
      </Pressable>
      {open ? <>
        <Txt size={12} muted>{t('Tout ce groupe :')}</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, paddingBottom: space.sm }}>
          {(['default', 'important', 'none'] as AccountMode[]).map(m => (
            <Chip key={m} label={m === 'default' ? t('Comme d’habitude') : m === 'important' ? t('Seulement l’important') : t('Aucune')} onPress={() => onBatch(m)} />
          ))}
        </View>
        <Rows list={list} onOpen={onOpen} />
      </> : null}
    </View>
  )
}

function Accounts({ data, onOpen, onBatch }: { data: NotifSettings; onOpen: (k: string) => void; onBatch: (c: Record<string, { mode: AccountMode; off: string[] }>) => void }) {
  const { groups } = useSession()
  const [platform, setPlatform] = useState<string | null>(null)
  const [special, setSpecial] = useState(false)
  const [q, setQ] = useState('')
  const all = data.accounts
  const tools = listTools(all.length)
  const platforms = PLATFORMS.filter(p => all.some(a => a.platform === p))
  const nSpecial = all.filter(a => a.mode !== 'default').length
  const list = useMemo(() => filterAccounts(all, { platform, special, q }), [all, platform, special, q])
  const sections = tools.groups && !platform && !special && !q.trim() ? sectionsByGroup(list, groups) : null
  const batch = (keys: string[], mode: AccountMode) => onBatch(Object.fromEntries(keys.map(k => [k, { mode, off: [] }])))
  return (
    <Card>
      <Label>{t('Par compte')}</Label>
      <Txt size={12} muted>{t('Pour entendre moins parler d’un compte, ou plus du tout. Les autres suivent le réglage ci-dessus.')}</Txt>
      {tools.chips && (platforms.length > 1 || nSpecial > 0) ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          <Chip label={t('Tous')} selected={!platform && !special} onPress={() => { setPlatform(null); setSpecial(false) }} />
          {platforms.length > 1 ? platforms.map(p => (
            <Chip key={p} label={PLATFORM_LABEL[p]} left={<PlatformLogo platform={p} size={14} />} selected={platform === p} onPress={() => setPlatform(platform === p ? null : p)} />
          )) : null}
          {nSpecial ? <Chip label={t('Réglés à part ({n})', { n: nSpecial })} selected={special} onPress={() => setSpecial(!special)} /> : null}
        </View>
      ) : null}
      {tools.search ? <SearchField value={q} onChangeText={setQ} placeholder={t('Rechercher un compte')} /> : null}
      {list.length === 0 ? <Txt small muted>{t('Aucun compte ne correspond.')}</Txt>
        : sections ? sections.map(s => <Section key={s.id ?? 'none'} name={s.name ?? t('Sans groupe')} list={s.accounts} onOpen={onOpen} onBatch={m => batch(s.accounts.map(a => a.key), m)} />)
        : <View><Rows list={list} onOpen={onOpen} /></View>}
    </Card>
  )
}

function AccountSheet({ a, types, onClose, onChange }: {
  a: NotifAccount | null; types: NotifType[]; onClose: () => void; onChange: (c: { mode: AccountMode; off: string[] }) => void
}) {
  const { c } = useTheme()
  const router = useRouter()
  // « Personnalisé » sans rien de coupé revient à « Comme d'habitude » côté serveur : le choix affiché reste
  // tant que la feuille est ouverte, pour qu'on puisse décocher.
  const [mode, setMode] = useState<AccountMode>(a?.mode ?? 'default')
  useEffect(() => { if (a) setMode(a.mode) }, [a?.key]) // eslint-disable-line react-hooks/exhaustive-deps -- a suivi par sa clé : le choix affiché reste tant que la feuille montre le même compte, même si le serveur le ramène à « Comme d'habitude »
  if (!a) return <Sheet visible={false} title="" onClose={onClose}><View /></Sheet>
  const mine = types.filter(x => a.types.includes(x.key))
  const important = importantOf(a, types).map(x => x.label)
  const pick = (m: AccountMode) => { setMode(m); if (m !== 'custom') onChange({ mode: m, off: [] }) }
  const label: Record<AccountMode, [string, string]> = {
    default: [t('Comme d’habitude'), t('Le réglage ci-dessus.')],
    important: [t('Seulement l’important'), important.join(' · ')],
    none: [t('Aucune'), t('Rien pour ce compte, sauf la cloche et l’e-mail quand il doit être reconnecté.')],
    custom: [t('Personnalisé'), t('Choisissez type par type.')],
  }
  return (
    <Sheet visible title={a.name || PLATFORM_LABEL[a.platform]} onClose={onClose}>
      <View style={{ gap: space.xs }} accessibilityRole="radiogroup" accessibilityLabel={t('Notifications de ce compte')}>
        {MODES.filter(m => m !== 'important' || important.length > 0).map(m => (
          <Pressable key={m} onPress={() => pick(m)} accessibilityRole="radio" accessibilityState={{ checked: mode === m }}
            style={{ flexDirection: 'row', gap: space.md, alignItems: 'flex-start', paddingVertical: space.sm }}>
            <View style={{ width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: mode === m ? c.primary : c.borderStrong, alignItems: 'center', justifyContent: 'center', marginTop: 2 }}>
              {mode === m ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c.primary }} /> : null}
            </View>
            <View style={{ flex: 1 }}><Txt bold>{label[m][0]}</Txt>{label[m][1] ? <Txt small muted>{label[m][1]}</Txt> : null}</View>
          </Pressable>
        ))}
      </View>
      {mode === 'custom' ? (
        <View style={{ gap: space.xs, marginTop: space.sm }}>
          <Divider />
          {mine.map(x => {
            const on = !(a.mode === 'custom' && a.off.includes(x.key))
            return (
              <View key={x.key} style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48 }}>
                <Txt style={{ flex: 1 }}>{x.label}</Txt>
                <Switch value={on} accessibilityLabel={x.label} trackColor={{ true: c.primary }}
                  onValueChange={v => onChange({ mode: 'custom', off: toggleOff(a.mode === 'custom' ? a.off : [], x.key, v) })} />
              </View>
            )
          })}
        </View>
      ) : null}
      <Txt size={12} muted style={{ marginTop: space.md }}>{t('Les canaux (téléphone, navigateur, e-mail) restent ceux du réglage général.')}</Txt>
      <Button small kind="ghost" icon="right" title={t('Ouvrir la fiche du compte')} onPress={() => { onClose(); router.push(`/account-sheet/${a.key}` as never) }} />
    </Sheet>
  )
}
