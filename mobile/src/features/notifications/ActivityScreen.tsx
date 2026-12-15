// Centre d'activité (la cloche) : ce qui s'est passé sur vos publications, même si une notification a été
// manquée ou coupée. Vidéos publiées, échecs, vidéos à terminer dans TikTok, 14 derniers jours. Onglet
// Notifications : la même liste que la cloche du site, avec « Régler les notifications » (Réglages) ; une ligne
// résolue ou expirée y reste grisée, sans marque de non-lu ; une ligne d'un type coupé par les réglages porte « Coupée », sans
// marque de non-lu (hors pastille et sans notification sur le téléphone).
// Filtre par type (retenu sur l'appareil) : fait par le serveur (`status=`), pour ne pas chercher un brouillon
// oublié au milieu de centaines de vidéos publiées.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useFocusEffect, useRouter } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useCallback, useEffect, useState } from 'react'
import { Pressable, RefreshControl, View } from 'react-native'
import { type ManagedAccount } from '../../lib/api-accounts'
import { canReconnectAccount } from '../accounts/logic'
import { storageHref } from '../storage/parts'
import { getNotifications, getPosts, PLATFORM_LABEL, readNotifications, type Notif, type Post, type Target } from '../../lib/api'
import { driveAlert, myDrawer } from '../../core/spaces.ts'
import { anyNotRead, notifLinks, notifUnread, type NotifLink } from '../../core/notifications.ts'
import { API_URL } from '../../lib/http'
import { draftsLabel } from '../../lib/platforms'
import { Select } from '../library/ui'
import { useSession } from '../../lib/session'
import { notificationsRead } from '../../lib/notifBus'
import { Button, Empty, Icon, Msg, PlatformLogo, Seg, Skeleton, Txt } from '../../ui/kit'
import { List } from '../../ui/list'
import { radius, space, useTheme } from '../../ui/theme'
import { t, locale } from '../../lib/i18n'
import { appPathFor, chainNotifPath, clipNotifPath, notifTarget } from '../../lib/web-route'
import { openHref } from '../../lib/nav-logic'
import { upgradeOf } from '../../lib/platforms'

type Kind = 'published' | 'failed' | 'draft' | 'manual'
type Ev = { key: string; post: Post; t: Target; at: string; kind: Kind }
/** Filtre : tout, à regarder (échecs + brouillons), ou un seul type. Valeur `status` de GET /posts. */
type Filter = 'all' | 'todo' | Kind
const FILTERS: Filter[] = ['all', 'todo', 'failed', 'draft', 'published']   // « manual » : dans Tout et À regarder
const SERVER: Record<Filter, 'action' | 'failed' | 'inbox' | 'published' | undefined> = { all: undefined, todo: 'action', failed: 'failed', draft: 'inbox', published: 'published', manual: 'action' }
const KEEP: Record<Filter, Kind[]> = { all: ['published', 'failed', 'draft', 'manual'], todo: ['failed', 'draft', 'manual'], failed: ['failed'], draft: ['draft'], published: ['published'], manual: ['manual'] }
const FILTER_KEY = 'activity-filter'
const isClosed = (n: Notif) => n.state === 'resolved' || n.state === 'expired'
const NOTIF_ICON: Partial<Record<Notif['kind'], 'check' | 'close' | 'clock' | 'comment' | 'folder' | 'refresh' | 'video' | 'shield' | 'users' | 'bolt' | 'info'>> = {
  published: 'check', failed: 'close', draft: 'clock', manual: 'clock', comments: 'comment', messages: 'comment', storage: 'folder', reconnect: 'refresh',
  drafts_ready: 'video', new_login: 'shield', invitation: 'users', beta_signup: 'users', protocut: 'video', chain: 'bolt', keyword_blocked: 'info', paused: 'clock', meta_tester: 'users' }
const ago = (iso: string) => {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (m < 60) return t('il y a {n} min', { n: Math.max(m, 1) })
  const h = Math.round(m / 60)
  if (h < 24) return t('il y a {n} h', { n: h })
  return new Date(iso).toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
}

export default function Activity() {
  const router = useRouter()
  const { c } = useTheme()
  const { scope, spaces, accounts, invitations } = useSession()
  const [tab, setTab] = useState<'notifs' | 'posts' | 'system'>('notifs')
  // Notifications : la même liste que la cloche du site (publié, échec, brouillon, commentaires, messages,
  // stockage, compte à reconnecter, nouvelles permissions), lues ou non.
  const [notifs, setNotifs] = useState<Notif[] | null>(null)
  const [unread, setUnread] = useState(0)
  const [err, setErr] = useState<string | null>(null)
  const loadNotifs = useCallback(() => {
    getNotifications().then(r => { setNotifs(r.items); setUnread(r.unread) }).catch(e => setErr(e?.message || t('Chargement impossible')))
  }, [])
  useFocusEffect(loadNotifs)
  const markRead = (n: Notif) => {
    if (n.read) return
    setNotifs(l => (l || []).map(x => (x.id === n.id ? { ...x, read: true } : x)))
    // Une ligne résolue, expirée ou coupée par les réglages n'est jamais comptée par le serveur : elle ne décompte rien.
    if (notifUnread(n)) setUnread(u => Math.max(0, u - 1))
    readNotifications([n.id]).then(r => { setUnread(r.unread); notificationsRead() }).catch(() => {})
  }
  const openNotif = (n: Notif) => {
    markRead(n)
    const d = n.data || {}
    const linked = notifTarget(n.kind, d)
    if (n.kind === 'reconnect' && d.platform && d.account_id) router.push({ pathname: '/accounts', params: { reconnect: `${d.platform}:${d.account_id}` } })
    else if (n.kind === 'reconnect') router.push('/accounts')
    else if (n.kind === 'comments' || n.kind === 'messages') openHref(router, '/comments', false)
    else if (n.kind === 'storage') router.push('/storage')
    else if (n.kind === 'invitation') router.push((typeof d.link === 'string' && appPathFor(d.link)) || '/people')
    else if (n.kind === 'new_login') router.push('/settings/security?bloc=appareils')
    else if (n.kind === 'drafts_ready') openHref(router, '/drafts', false)
    else if (n.kind === 'protocut') openHref(router, clipNotifPath(d), false)
    else if (n.kind === 'chain') openHref(router, chainNotifPath(d), false)
    else if (linked) openHref(router, linked, false)
    else if (d.video_id) router.push(`/video/${d.video_id}`)
    else if (d.post_id) router.push({ pathname: '/post/[id]', params: { id: String(d.post_id) } })
  }
  const followLink = (n: Notif, l: NotifLink) => {
    markRead(n)
    const inApp = l.external ? null : appPathFor(l.url)
    if (inApp) openHref(router, inApp, false)
    else WebBrowser.openBrowserAsync(l.external ? l.url : `${API_URL}${l.url}`).catch(() => {})
  }
  const readAll = () => { setNotifs(l => (l || []).map(x => ({ ...x, read: true }))); setUnread(0); readNotifications().then(() => notificationsRead()).catch(() => {}) }
  // Système : ce qui ne vient pas d'une publication (Drive, comptes à reconnecter, invitations).
  const system: { key: string; icon: 'folder' | 'refresh' | 'users'; tone: string; title: string; text: string; cta: string; go: () => void }[] = []
  const [items, setItems] = useState<Ev[] | null>(null)
  const [filter, setFilterState] = useState<Filter>('all')
  useEffect(() => {
    AsyncStorage.getItem(FILTER_KEY).then(v => { if (v && (FILTERS as string[]).includes(v)) setFilterState(v as Filter) }).catch(() => {})
  }, [])
  const setFilter = (v: Filter) => { setFilterState(v); setItems(null); AsyncStorage.setItem(FILTER_KEY, v).catch(() => {}) }
  // Nombre « à regarder » : gardé du dernier chargement qui le connaît (Tout / À regarder).
  const [todoCount, setTodoCount] = useState<number | null>(null)
  const load = useCallback(() => {
    setErr(null)
    let stale = false
    getPosts(scope, new Date(Date.now() - 14 * 864e5), new Date(Date.now() + 864e5), { limit: 200, status: SERVER[filter] }).then(posts => {
      if (stale) return
      const keep = KEEP[filter]
      const ev: Ev[] = []
      for (const post of posts) for (const t of post.targets) {
        if (t.status === 'PUBLISHED') ev.push({ key: `p${t.id}`, post, t, at: t.published_at || t.scheduled_at, kind: 'published' })
        else if (t.status === 'FAILED') ev.push({ key: `f${t.id}`, post, t, at: t.scheduled_at, kind: 'failed' })
        else if (t.status === 'INBOX') ev.push({ key: `d${t.id}`, post, t, at: t.scheduled_at, kind: 'draft' })
        else if (t.status === 'MANUAL') ev.push({ key: `m${t.id}`, post, t, at: t.scheduled_at, kind: 'manual' })
      }
      const shown = ev.filter(e => keep.includes(e.kind))
      shown.sort((a, b) => b.at.localeCompare(a.at))
      if (filter === 'all' || filter === 'todo') setTodoCount(ev.filter(e => e.kind !== 'published').length)
      setItems(shown)
    }).catch(e => { if (!stale) setErr(e?.message || t('Chargement impossible')) })
    return () => { stale = true }
  }, [scope, filter])
  useFocusEffect(load)

  const look = {
    published: { icon: 'check', color: c.ok, title: t('Vidéo publiée') },
    failed: { icon: 'close', color: c.danger, title: t('Échec de publication') },
    // Brouillons à terminer dans l'app de la plateforme (cibles INBOX) : libellé du registre (capacité `inboxDrafts`).
    draft: { icon: 'clock', color: c.warn, title: t(draftsLabel()) },
    manual: { icon: 'clock', color: c.warn, title: t('À publier à la main') },
  } as const
  const todo = todoCount ?? 0
  const filterLabel: Record<Filter, string> = { all: t('Tout'), todo: t('À regarder'), failed: t('Échecs'), draft: t(draftsLabel()), published: t('Vidéos publiées'), manual: t('À publier à la main') }
  // Mon stockage seulement (une personne = un tiroir ; les comptes partagés utilisent celui de leur propriétaire).
  // « Google Drive à relier » ne vient que d'un tiroir qui a déjà un Drive (driveAlert).
  const st = driveAlert(myDrawer(spaces))
  if (st) system.push({ key: 'storage', icon: 'folder', tone: st === 'almost_full' ? c.warn : c.danger,
    title: st === 'missing' ? t('Google Drive à relier') : st === 'full' ? t('Stockage plein') : t('Stockage presque plein'),
    text: st === 'missing' ? t('pour y ranger vos publications') : st === 'full' ? t('les nouveaux fichiers risquent d’être refusés')
      : t('les médias publiés depuis plus de 72 h partiront en premier'),
    cta: st === 'missing' ? t('Relier') : t('Voir'), go: () => router.push(storageHref()) })
  // Seulement les comptes que la personne peut reconnecter (un compte partagé se reconnecte chez son propriétaire).
  const mineToFix = accounts.filter(x => canReconnectAccount(x as ManagedAccount))
  for (const a of mineToFix.filter(x => x.needs_reconnect)) system.push({ key: `a${a.platform}${a.id}`, icon: 'refresh', tone: c.danger,
    title: t('{platform} à reconnecter', { platform: PLATFORM_LABEL[a.platform] }), text: `${a.name || a.handle || ''} · ${t('les publications sur ce compte sont en pause')}`, cta: t('Reconnecter'), go: () => router.push('/accounts') })
  // Nouvelles permissions : titre et texte court de la plateforme (registre lib/platforms.ts, upgrade).
  for (const a of mineToFix.filter(x => !x.needs_reconnect && (x.missing_scopes?.length ?? 0) > 0)) system.push({ key: `u${a.platform}${a.id}`, icon: 'refresh', tone: c.warn,
    title: t(upgradeOf(a.platform).title, { platform: PLATFORM_LABEL[a.platform] }),
    text: `${a.name || ''} · ${t(upgradeOf(a.platform).short)}`, cta: t('Activer'),
    go: () => router.push({ pathname: '/accounts', params: { reconnect: `${a.platform}:${a.id}` } }) })
  for (const i of invitations) system.push({ key: `i${i.id}`, icon: 'users', tone: c.primary,
    title: t('Invitation : {group}', { group: i.group_name }), text: `${t('{who} vous invite', { who: i.invited_by || i.owner || t('Quelqu’un') })} · ${t(i.role_label)}`, cta: t('Voir'), go: () => router.push(`/people?invitation=${i.id}`) })

  // FlashList ignore le gap du conteneur : l'espace entre l'en-tête, les lignes et l'état vide est une marge.
  return (
    <List
      style={{ flex: 1, backgroundColor: c.bg }}
      contentContainerStyle={{ padding: space.lg, paddingBottom: 48, width: '100%', maxWidth: 820, alignSelf: 'center' }}
      ListEmptyComponentStyle={{ paddingTop: space.sm }}
      data={tab === 'posts' ? items || [] : []}
      keyExtractor={i => i.key}
      refreshControl={<RefreshControl refreshing={false} onRefresh={() => { load(); loadNotifs() }} tintColor={c.muted} />}
      ListHeaderComponent={
        <View style={{ gap: space.sm, paddingBottom: space.sm }}>
          <Seg label={t('Type d’activité')} value={tab} onChange={setTab} options={[['notifs', `${t('Notifications')}${unread ? ` (${unread})` : ''}`], ['posts', `${t('Publications')}${todo ? ` (${todo})` : ''}`], ['system', `${t('Système')}${system.length ? ` (${system.length})` : ''}`]]} />
          {tab === 'notifs' ? (
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', flexWrap: 'wrap', gap: space.sm }}>
              <Button small kind="ghost" icon="settings" title={t('Régler les notifications')} onPress={() => router.push('/settings/notifications')} />
              {unread > 0 || anyNotRead(notifs) ? <Button small kind="ghost" icon="check" title={t('Tout marquer comme lu')} onPress={readAll} /> : null}
            </View>
          ) : null}
          {tab === 'notifs' ? (!notifs ? <Skeleton h={64} n={4} /> : notifs.length ? notifs.map(n => {
            const closed = !isClosed(n) ? null : n.state === 'resolved' ? t('Résolue') : t('Expirée')
            const tag = closed || (n.muted ? t('Coupée') : null)
            const unreadMark = notifUnread(n)
            const links = notifLinks(n.data)
            return (
              <View key={n.id} style={{ borderRadius: radius.lg, backgroundColor: unreadMark ? c.surface2 : c.surface, borderWidth: 1, borderColor: unreadMark ? c.primary : c.border }}>
                <Pressable onPress={() => openNotif(n)} accessibilityRole="button"
                  accessibilityLabel={`${unreadMark ? `${t('Non lue')}. ` : ''}${n.title}. ${n.body || ''}${tag ? ` ${tag}.` : ''}`}
                  style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, padding: space.md, alignItems: 'center', opacity: pressed ? 0.7 : 1 })}>
                  <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center', opacity: closed ? 0.6 : 1 }}>
                    {n.data?.platform ? <PlatformLogo platform={n.data.platform} size={18} /> : <Icon name={NOTIF_ICON[n.kind] || 'bell'} size={18} color={c.text} />}
                  </View>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Txt bold={unreadMark} muted={!!closed}>{n.title}</Txt>
                    {n.body ? <Txt small muted numberOfLines={2}>{n.body}</Txt> : null}
                    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                      <Txt size={12} muted>{ago(n.created_at)}</Txt>
                      {tag ? <Txt size={12} muted bold style={{ paddingHorizontal: 6, borderRadius: 999, backgroundColor: c.surface2, overflow: 'hidden' }}>{tag}</Txt> : null}
                    </View>
                  </View>
                  {unreadMark ? <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} /> : <Icon name="right" size={16} color={c.muted} />}
                </Pressable>
                {/* Liens à côté du bouton de la ligne, pas dedans : les toucher n'ouvre pas la ligne. */}
                {links.length ? (
                  <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.xs, paddingLeft: 36 + space.md, paddingRight: space.md, paddingBottom: space.sm }}>
                    {links.map((l, i) => <Button key={i} small kind="ghost" icon={l.external ? 'external' : undefined} title={l.label} onPress={() => followLink(n, l)} />)}
                  </View>
                ) : null}
              </View>
            )
          }) : <Empty title={t('Aucune notification')} icon="bell">{t('Publications, échecs, commentaires, messages et comptes à reconnecter apparaîtront ici.')}</Empty>) : null}
          {err ? <Msg kind="err">{err}</Msg> : null}
          {tab === 'posts' ? <Select label="" value={filter} onChange={setFilter} options={FILTERS.map(f => [f, filterLabel[f]] as [Filter, string])} /> : null}
          {tab === 'posts' && items ? <Txt small muted>{todo ? `${t('{n} à regarder', { n: todo })} · ` : ''}{t('14 derniers jours')}</Txt> : null}
          {tab === 'system' ? (system.length ? system.map(x => (
            <View key={x.key} style={{ flexDirection: 'row', gap: space.md, padding: space.md, borderRadius: radius.lg, backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, alignItems: 'center' }}>
              <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                <Icon name={x.icon} size={18} color={x.tone} />
              </View>
              <View style={{ flex: 1, gap: 2 }}><Txt bold>{x.title}</Txt><Txt small muted numberOfLines={2}>{x.text}</Txt></View>
              <Button small title={x.cta} onPress={x.go} />
            </View>
          )) : <Empty title={t('Tout va bien')} icon="check">{t('Drive, comptes et invitations : rien à faire pour l’instant.')}</Empty>) : null}
        </View>
      }
      ListEmptyComponent={tab !== 'posts' ? undefined : !items ? <View style={{ gap: space.sm }}><Skeleton h={64} n={5} /></View>
        : filter !== 'all' ? <Empty title={t('Rien de ce type')} icon="bell" action={<Button small title={t('Tout afficher')} onPress={() => setFilter('all')} />}>{t('Rien sur les 14 derniers jours pour « {filter} ».', { filter: filterLabel[filter] })}</Empty>
        : <Empty title={t('Rien de neuf')} icon="bell">{t('Les vidéos publiées, les échecs et les vidéos à terminer dans TikTok apparaîtront ici.')}</Empty>}

      renderItem={({ item: i }) => {
        const l = look[i.kind]
        return (
          <Pressable onPress={() => router.push({ pathname: '/post/[id]', params: { id: String(i.post.id) } })} accessibilityRole="button"
            style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, padding: space.md, borderRadius: radius.lg, backgroundColor: c.surface,
              borderWidth: 1, borderColor: c.border, marginTop: space.sm, opacity: pressed ? 0.7 : 1 })}>
            <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
              <Icon name={l.icon} size={18} color={l.color} />
            </View>
            <View style={{ flex: 1, gap: 2 }}>
              <Txt bold>{l.title}</Txt>
              <Txt small numberOfLines={1}>{i.post.title}</Txt>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                <PlatformLogo platform={i.t.platform} size={14} />
                <Txt small muted numberOfLines={1} style={{ flex: 1 }}>
                  {i.t.account_name || PLATFORM_LABEL[i.t.platform]} · {ago(i.at)}{i.kind === 'failed' && i.t.error_message ? ` · ${i.t.error_message}` : ''}
                </Txt>
              </View>
            </View>
            <Icon name="right" size={16} color={c.muted} />
          </Pressable>
        )
      }}
    />
  )
}
