// Commentaires et messages de tous les comptes, au même endroit (filtrés par l'en-tête : espace,
// groupe ou compte). Comme cm/src/pages/Comments.tsx :
// - À traiter : regroupés par vidéo ; répondre, réponse privée (Instagram, Facebook), masquer, traiter ;
//   recherche et tri par l'API, pages au défilement.
// - Mot-clé : réponses automatiques par mot-clé (features/insights/keywords.tsx), et ceux qui ont écrit le mot,
//   pour les contacter à la main.
// - Messages : conversations Instagram et Messenger des Pages Facebook (réponse possible 24 h après le dernier
//   message reçu).
import { useRouter } from 'expo-router'
import { useEffect, useRef, useState, type ReactElement } from 'react'
import { AppState, FlatList, KeyboardAvoidingView, Platform as RNPlatform, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import {
  getCommentsPage, getConversation, getConversations, getInboxAccounts, getKeywordRules, getKeywordTargets, getRulePeople, markMessagesSeen, seenId, sendDm, syncInbox, waitDm,
  DM_DEFAULT, isDmPlatform, PLATFORM_LABEL, type Comment, type Conversation, type DmMessage, type DmPlatform, type InboxAccount, type KeywordRule,
} from '../../lib/api'
import { fmtAgo } from '../../lib/format'
import { useLoad, useRole, useSession } from '../../lib/session'
import { useLegalBannerInset } from '../../features/LegalBanner'
import {
  Button, Card, Chip, Divider, Empty, Field, Icon, Msg, PlatformLogo, Row, SearchField, Seg, Skeleton, Txt,
} from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { useNoAccount } from '../../features/steps'
import { CommentCard, GroupHead } from '../../features/insights/CommentCard'
import { errText, openApp, useDebounced, useListState, usePages, useStored } from '../../features/insights/hooks'
import { applyChanges, byVideo, dmName, ruleName, type CommentGroup } from '../../features/insights/logic'
import { ChipRow, SortChips, Thumb } from '../../features/insights/parts'
import { t } from '../../lib/i18n'
import { APP_PLATFORMS, can } from '../../lib/platforms'
import { RuleCard, RuleSheet, useAddRule } from '../../features/insights/keywords'
import { drawerChoices } from '../../core/accounts.ts'
import { useContentBox, useWide } from '../../ui/layout'

type Tab = 'todo' | 'keyword' | 'messages'
const STATUS: [string, string][] = [['todo', 'À traiter'], ['replied', 'Répondus'], ['contacted', 'Contactés'], ['hidden', 'Masqués'], ['ignored', 'Ignorés'], ['all', 'Tous']]
const PLATFORM_NAME = PLATFORM_LABEL

/** Style des listes de l'onglet : la marge du bas laisse la place au bandeau des conditions s'il est affiché. */
function useListStyle() {
  const inset = useLegalBannerInset()
  const contentBox = useContentBox()
  return { padding: space.lg, gap: space.md, ...contentBox, paddingBottom: 48 + inset }
}

function Notices({ accounts }: { accounts: InboxAccount[] }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  const by = new Map<string, string[]>()
  for (const a of accounts) if (a.notice) by.set(a.notice, [...(by.get(a.notice) || []), a.name || a.platform])
  if (!by.size) return null
  return (
    <Pressable onPress={() => setOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
      style={{ backgroundColor: c.warnBg, borderRadius: radius.md, padding: space.md, gap: space.sm }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt small bold color={c.warn} style={{ flex: 1 }}>{by.size === 1 ? t('Une permission en attente pour certains comptes') : t('Des permissions en attente pour certains comptes')}</Txt>
        <Icon name={open ? 'down' : 'right'} size={16} color={c.warn} />
      </Row>
      {open ? [...by.entries()].map(([n, names]) => (
        <Txt key={n} small><Txt small bold>{names.join(', ')}</Txt> : {t(n)}</Txt>
      )) : null}
    </Pressable>
  )
}

/** Un groupe : la vidéo puis ses commentaires. */
function VideoGroup({ g, canEdit, template, onChanged }: { g: CommentGroup; canEdit: boolean; template?: string; onChanged: (id: number, c: Comment | null) => void }) {
  const router = useRouter()
  const plats = g.platforms.map(p => PLATFORM_NAME[p]).join(', ')
  const sub = `${g.fresh ? `${g.fresh > 1 ? t('{n} nouveaux', { n: g.fresh }) : t('{n} nouveau', { n: g.fresh })} · ` : ''}${plats}`
  return (
    <Card style={{ paddingVertical: space.md, gap: 0 }}>
      <GroupHead title={g.title || t('Vidéo')} thumb={g.thumb} sub={sub}
        onPress={g.videoId ? () => router.push(`/video/${g.videoId}`) : undefined} />
      {g.items.map(c => (
        <View key={c.id}>
          <Divider />
          <CommentCard c={c} canEdit={canEdit} template={template} onChanged={n => onChanged(c.id, n)} />
        </View>
      ))}
    </Card>
  )
}

/** Une carte du fil « À traiter » : le compte (en entier), puis la vidéo, au-dessus du commentaire. */
function FeedItem({ cm, canEdit, onChanged }: { cm: Comment; canEdit: boolean; onChanged: (c: Comment | null) => void }) {
  const { c } = useTheme()
  const router = useRouter()
  return (
    <Card style={{ paddingVertical: space.md, gap: space.xs }}>
      <View style={{ paddingHorizontal: space.md, gap: 4 }}>
        <Row gap={6}>
          <PlatformLogo platform={cm.platform} size={16} />
          <Txt small bold numberOfLines={1} style={{ flex: 1 }}>{cm.account_name || PLATFORM_NAME[cm.platform]}</Txt>
        </Row>
        <Pressable disabled={!cm.video_id} onPress={() => router.push(`/video/${cm.video_id}`)} accessibilityRole={cm.video_id ? 'link' : undefined}
          accessibilityLabel={`${cm.video_title || t('Vidéo')}${cm.video_id ? `. ${t('Ouvrir la fiche vidéo')}` : ''}`}
          style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 32, opacity: pressed ? 0.6 : 1 })}>
          {cm.video_thumb ? <Thumb uri={cm.video_thumb} w={20} h={28} /> : null}
          <Txt size={12} color={c.muted} numberOfLines={1} style={{ flex: 1 }}>{cm.video_title || t('Vidéo')}</Txt>
          {cm.video_id ? <Icon name="right" size={14} color={c.faint} /> : null}
        </Pressable>
      </View>
      {cm.parent_id ? <Txt size={12} muted style={{ paddingHorizontal: space.md }}>{t('Réponse à un commentaire')}</Txt> : null}
      <CommentCard c={cm} canEdit={canEdit} onChanged={onChanged} />
    </Card>
  )
}

function Todo({ top, canEdit, onRefresh }: { top: ReactElement; canEdit: boolean; onRefresh: () => void }) {
  const listStyle = useListStyle()
  const { c } = useTheme()
  const router = useRouter()
  const { accounts } = useSession()
  const noAccount = useNoAccount()
  const [st, setSt] = useState('todo')
  const list = useListState<'recent' | 'likes'>('recent', () => 'desc')
  const pages = usePages((s, cursor) => getCommentsPage(s, { status: st, q: list.q || undefined, sort: list.sort, order: list.order, cursor }),
    [st, list.q, list.sort, list.order], 'comments-todo')
  const [changed, setChanged] = useState<Record<number, Comment | null>>({})
  const shown = applyChanges(pages.items || [], changed, st)
  // Un fil à plat, du plus récent au plus ancien (comme sur le web) : chaque carte dit où est le commentaire.
  return (
    <FlatList
      data={shown}
      keyExtractor={x => String(x.id)}
      renderItem={({ item }) => <FeedItem cm={item} canEdit={canEdit} onChanged={n => setChanged(m => ({ ...m, [item.id]: n }))} />}
      contentContainerStyle={listStyle}
      keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" automaticallyAdjustKeyboardInsets
      onEndReached={pages.more} onEndReachedThreshold={0.6}
      refreshControl={<RefreshControl refreshing={pages.refreshing} onRefresh={() => { setChanged({}); pages.reload(); onRefresh() }} tintColor={c.muted} />}
      ListHeaderComponent={
        <View style={{ gap: space.md }}>
          {top}
          <SearchField value={list.input} onChangeText={list.setInput} placeholder={t('Rechercher (texte, pseudo, vidéo)')} />
          <ChipRow label={t('Afficher')}>
            {STATUS.map(([v, l]) => <Chip key={v} label={t(l)} selected={st === v} onPress={() => { setSt(v); setChanged({}) }} />)}
          </ChipRow>
          <SortChips list={list} options={[['recent', 'Date'], ['likes', 'J’aime']]} />
          {pages.items ? <Txt small muted accessibilityRole="text">{shown.length > 1 ? t('{n} commentaires', { n: shown.length }) : t('{n} commentaire', { n: shown.length })}{pages.next ? ` ${t('et plus')}` : ''}</Txt> : null}
          {pages.error ? <Msg kind="err">{pages.error}</Msg> : null}
        </View>
      }
      ListEmptyComponent={
        !pages.items ? <View style={{ gap: space.md }}><Skeleton h={90} n={4} /></View>
          : list.q ? <Empty title={t('Aucun résultat')} icon="search">{t('Rien ne correspond à « {q} ». Essayez un autre mot ou un autre filtre.', { q: list.q })}</Empty>
          : noAccount ? (
            <Empty title={t('Connectez un compte pour recevoir vos commentaires')} icon="comment"
              action={<Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
              {t('Cette page rassemble les commentaires et les messages de vos publications YouTube, Instagram, Threads et Facebook, pour y répondre au même endroit.')}
            </Empty>
          )
          // TikTok ne propose aucune API de commentaires (capacité `comments` du registre) : sans autre réseau, la page
          // restera vide, et on le dit.
          : accounts.length > 0 && accounts.every(a => !can(a.platform, 'comments', true)) ? (
            <Empty title={t('TikTok ne permet pas de lire les commentaires')} icon="comment"
              action={<Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
              {t('TikTok ne donne pas accès aux commentaires aux outils comme Chapote : répondez-y depuis l’application TikTok. Connectez un compte YouTube, Instagram, Threads ou une Page Facebook pour les retrouver ici.')}
            </Empty>
          )
          : st === 'todo' ? <Empty title={t('Tout est traité')} icon="check">{t('Aucun commentaire en attente. Les nouveaux arrivent ici, avec une notification si vous l’avez activée.')}</Empty>
          : <Empty title={t('Aucun commentaire')} icon="comment">{t('Les commentaires de vos vidéos arrivent ici dès leur relevé.')}</Empty>
      }
      ListFooterComponent={pages.busy ? <Skeleton h={70} /> : undefined}
    />
  )
}

function Keyword({ top, canEdit, onRefresh }: { top: ReactElement; canEdit: boolean; onRefresh: () => void }) {
  const listStyle = useListStyle()
  const { c } = useTheme()
  const { accounts: mine, groups: allGroups } = useSession()
  // Réponses par mot-clé : plateformes `keywordReplies` du registre partagé (Instagram).
  // Littéral gardé : le libellé « Comptes Instagram de » plus bas (message traduit tel quel, comme sur le site).
  const ig = mine.filter(a => can(a.platform, 'keywordReplies'))
  // Les mots-clés appartiennent à une personne : celle des comptes Instagram (null = moi, -N = la personne N qui me
  // partage un groupe) ; choix s'il y en a plusieurs, les miens d'abord. « À moi » se lit sur le compte (`mine`), pas sur l'identifiant.
  const spaces = drawerChoices(ig)
  const [org, setOrg] = useState<number | null>(spaces[0]?.org ?? null)
  useEffect(() => { if (spaces.length && !spaces.some(d => d.org === org)) setOrg(spaces[0].org) }, [spaces.map(d => d.org).join(',')]) // eslint-disable-line react-hooks/exhaustive-deps
  const igHere = ig.filter(a => (a.org_id ?? null) === org)
  const groupsHere = allGroups.filter(g => (g.org_id ?? null) === org && g.accounts.some(a => can(a.platform, 'keywordReplies')))
  const [rules, setRules] = useState<KeywordRule[] | null>(null)
  const [targets, setTargets] = useState<{ accounts: string[]; groups: number[] } | null>(null)
  const [err, setErr] = useState('')
  const [sel, setSel] = useState<number | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    setErr('')
    getKeywordRules(org).then(r => { setRules(r); setSel(x => (r.some(y => y.id === x) ? x : r[0]?.id ?? null)) }).catch(e => setErr(errText(e)))
    getKeywordTargets(org).then(setTargets).catch(() => setTargets({ accounts: [], groups: [] }))
  }, [org, tick])
  const editAccounts = igHere.filter(a => targets?.accounts.includes(`${a.platform}:${a.id}`))
  const editGroups = groupsHere.filter(g => targets?.groups.includes(g.id))
  const canCreate = canEdit && (editAccounts.length > 0 || editGroups.length > 0)
  const add = useAddRule(org, r => { setRules(rs => [...(rs || []), r]); setSel(r.id) })
  const rule = rules?.find(r => r.id === sel) || null
  const [people, setPeople] = useState<Comment[] | null>(null)
  const [done, setDone] = useState<number[]>([])
  useEffect(() => { setPeople(null); if (rule) getRulePeople(org, rule.id).then(setPeople).catch(() => setPeople([])) }, [org, rule?.id, rule?.sent, tick]) // eslint-disable-line react-hooks/exhaustive-deps
  const rows = (people || []).filter(p => !done.includes(p.id))
  const groups = rule ? byVideo(rows) : []
  const change = (id: number, r: KeywordRule | null) => { setRules(rs => (r ? (rs || []).map(x => (x.id === id ? r : x)) : (rs || []).filter(x => x.id !== id))); if (!r && sel === id) setSel(null) }
  if (!ig.length) return <FlatList data={[] as Comment[]} renderItem={() => null} contentContainerStyle={listStyle} ListHeaderComponent={<View style={{ gap: space.md }}>{top}<Empty title={t('Aucun compte Instagram')} icon="comment">{t('Les réponses par mot-clé concernent Instagram.')}</Empty></View>} />
  return (
    <FlatList
      data={groups}
      keyExtractor={g => g.key}
      renderItem={({ item }) => <VideoGroup g={item} canEdit={canEdit} template={rule?.messages[0]}
        onChanged={(id, n) => { if (!n || n.status !== 'new' || n.private_replied_at) setDone(d => [...d, id]) }} />}
      contentContainerStyle={listStyle}
      keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" automaticallyAdjustKeyboardInsets
      refreshControl={<RefreshControl refreshing={false} onRefresh={() => { setDone([]); setTick(x => x + 1); onRefresh() }} tintColor={c.muted} />}
      ListHeaderComponent={
        <View style={{ gap: space.md }}>
          {top}
          <Txt small muted>{t('Quand quelqu’un écrit l’un des mots en commentaire, il reçoit votre message en privé, puis une réponse publique sous son commentaire. Une seule fois par personne.')}</Txt>
          {spaces.length > 1 ? (
            <ChipRow label={t('Comptes Instagram de')}>{spaces.map(d => <Chip key={d.org ?? 'perso'} label={d.mine ? t('Mes comptes') : t('Comptes de {name}', { name: d.owner || t('quelqu’un') })} selected={d.org === org} onPress={() => setOrg(d.org)} />)}</ChipRow>
          ) : null}
          {err ? <Msg kind="err">{err}</Msg> : null}
          {!rules && !err ? <Skeleton h={120} n={2} /> : null}
          {(rules || []).map(r => (
            <RuleCard key={r.id} org={org} rule={r} canEdit={canEdit} igAccounts={igHere} groups={groupsHere} editAccounts={editAccounts} editGroups={editGroups}
              selected={r.id === sel} onSelect={() => setSel(r.id)} onChanged={n => change(r.id, n)} />
          ))}
          {rules && canCreate ? <Button icon="plus" title={t('Ajouter un mot-clé')} style={{ alignSelf: 'flex-start' }} onPress={() => add.setOpen(true)} /> : null}
          {rules && targets && canEdit && !canCreate ? <Txt small muted>{t('Ces comptes vous sont partagés sans la permission « Peut modifier les mots-clés » : vous voyez leurs mots-clés sans pouvoir les changer. Demandez-la à leur propriétaire.')}</Txt> : null}
          {rules && !rules.length ? <Empty title={t('Aucun mot-clé')} icon="comment">{canCreate ? t('Ajoutez un mot (par exemple BETA) et le message à envoyer à ceux qui l’écrivent.') : t('Aucun mot-clé sur les comptes que vous voyez.')}</Empty> : null}
          {rule ? (
            <View style={{ gap: space.xs, marginTop: space.sm }}>
              <Txt bold>{t('À contacter pour « {w} »', { w: ruleName(rule) })}</Txt>
              <Txt small muted>{t('Ceux qui ont écrit le mot et n’ont pas encore reçu de message. Réponse privée possible 7 jours après le commentaire ; sinon copiez le message et ouvrez la conversation Instagram.')}</Txt>
              {people ? <Txt small muted>{rows.length > 1 ? t('{n} personnes', { n: rows.length }) : t('{n} personne', { n: rows.length })}</Txt> : null}
            </View>
          ) : null}
          <RuleSheet visible={add.open} rule={{}} igAccounts={editAccounts} groups={editGroups} onClose={() => add.setOpen(false)} onSave={add.save} />
        </View>
      }
      ListEmptyComponent={
        !rule ? undefined : !people ? <View style={{ gap: space.md }}><Skeleton h={80} n={2} /></View>
          : <Empty title={t('Personne à contacter')} icon="check">{rule.auto ? t('Les messages partent tout seuls dès qu’un commentaire arrive.') : t('Aucun nouveau commentaire avec ce mot.')}</Empty>
      }
    />
  )
}

/** En direct : Meta prévient l'API (webhook) dès qu'un message arrive ; attente longue tant que l'app est au premier plan. */
function useLiveDm(org: number | null, accountId: number | null, onChange: () => void, platform: DmPlatform = DM_DEFAULT) {
  const cb = useRef(onChange)
  cb.current = onChange
  useEffect(() => {
    if (accountId == null) return
    let alive = true, since = 0
    ;(async () => {
      while (alive) {
        if (AppState.currentState !== 'active') { await new Promise(r => setTimeout(r, 3000)); since = 0; continue }
        try {
          const r = await waitDm(org, accountId, since, platform)
          if (!alive) break
          if (r.changed) cb.current()
          since = r.at
        } catch { await new Promise(r => setTimeout(r, 15000)) }
      }
    })()
    return () => { alive = false }
  }, [org, accountId, platform])
}

function Thread({ acc, conv, onBack, side }: { acc: InboxAccount & { platform: DmPlatform }; conv: Conversation; onBack: () => void
  /** Volet de droite (mise en page large) : la liste reste à gauche, pas de bouton « Conversations ». */
  side?: boolean }) {
  const { c } = useTheme()
  const { orgOf } = useSession()
  const platform = acc.platform
  const org = orgOf(platform, acc.id)
  const who = dmName(conv.with, platform)
  const dm = APP_PLATFORMS[platform].dm!     // DmPlatform : plateforme `dm` du registre, qui a ses textes de messages
  const [thread, setThread] = useState<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null } | null>(null)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const load = () => getConversation(org, acc.id, conv.id, platform).then(setThread).catch(e => setErr(errText(e)))
  useEffect(() => {
    setThread(null); load()
    // Filet de sécurité si le direct (webhook) ne répond pas : relue toutes les 10 s.
    const timer = setInterval(() => { if (AppState.currentState === 'active') load() }, 10000)
    return () => clearInterval(timer)
  }, [conv.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useLiveDm(org, acc.id, load, platform)
  const send = async () => {
    const msg = text.trim()
    if (!msg || sending) return          // un seul envoi à la fois (double appui)
    setErr(''); setSending(true); setText('')
    try { await sendDm(org, acc.id, conv.id, conv.with_id || '', msg, platform); await load() }
    catch (e) { setErr(errText(e)); setText(msg) }
    finally { setSending(false) }
  }
  return (
    <KeyboardAvoidingView behavior={RNPlatform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={100} style={{ flex: 1 }}>
      <View style={{ paddingHorizontal: space.lg, paddingTop: space.sm }}>
        <Row style={side ? { minHeight: 40, borderBottomWidth: 1, borderColor: c.border, paddingBottom: space.sm } : undefined}>
          {side ? null : <Button small kind="ghost" icon="left" title={t('Conversations')} onPress={onBack} />}
          <Txt bold numberOfLines={1} style={{ flex: 1, textAlign: side ? 'left' : 'right' }}>{who}</Txt>
        </Row>
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.sm }} accessibilityLabel={t('Conversation avec {name}', { name: who })}>
        {err ? <Msg kind="err">{err}</Msg> : null}
        {!thread ? <Skeleton h={60} n={2} /> : null}
        {(thread?.messages || []).slice().reverse().map(m => (
          <View key={m.id} accessible accessibilityLabel={`${m.from_me ? t('Vous') : who} : ${m.text || ''}`}
            style={{ alignSelf: m.from_me ? 'flex-end' : 'flex-start', maxWidth: '82%', borderRadius: 18, paddingHorizontal: 14, paddingVertical: 8,
              backgroundColor: m.from_me ? c.primary : c.surface2 }}>
            <Txt selectable color={m.from_me ? c.onPrimary : c.text}>{m.text}</Txt>
          </View>
        ))}
        {thread && seenId(thread.messages, thread.seen_at) ? <Txt size={12} muted style={{ alignSelf: 'flex-end', marginTop: -4 }}>{t('Vu')}</Txt> : null}
      </ScrollView>
      {thread ? (
        <View style={{ padding: space.lg, paddingTop: space.sm, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface }}>
          {thread.can_write ? (
            <Row>
              <Field value={text} onChangeText={setText} placeholder={t('Message')} accessibilityLabel={t('Message')} maxLength={1000} style={{ flex: 1 }} />
              <Button kind="primary" title={sending ? t('Envoi…') : t('Envoyer')} disabled={!text.trim() || sending} onPress={send} />
            </Row>
          ) : (
            <View style={{ gap: space.sm }}>
              <Txt small muted>{t(dm.windowText)}</Txt>
              {conv.with && dm.app ? <Button small title={t(dm.app.label)} icon="external" onPress={() => openApp(dm.app!.url(conv.with!))} /> : null}
            </View>
          )}
        </View>
      ) : null}
    </KeyboardAvoidingView>
  )
}

function Messages({ top, accounts, onRefresh }: { top: ReactElement; accounts: InboxAccount[]; onRefresh: () => void }) {
  const listStyle = useListStyle()
  const contentBox = useContentBox()
  // Web à partir de 1 024 px : deux volets, les conversations à gauche et la conversation ouverte à droite.
  const wide = useWide()
  const { c } = useTheme()
  const { orgOf } = useSession()
  // Comptes à messages privés : Instagram et Pages Facebook (Messenger). Clé « plateforme:id » (ids par plateforme).
  const dm = accounts.filter((a): a is InboxAccount & { platform: DmPlatform } => isDmPlatform(a.platform))
  const keyOf = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
  const first = dm.find(a => a.messages) ?? dm[0]
  const [acc, setAcc] = useState<string | null>(first ? keyOf(first) : null)
  const current = dm.find(a => keyOf(a) === acc)
  const convs = useLoad(() => (current?.messages ? getConversations(orgOf(current.platform, current.id), current.id, current.platform) : Promise.resolve(null as Conversation[] | null)),
    [acc, current?.messages], 'comments-convs')
  const [open, setOpen] = useState<Conversation | null>(null)
  // Onglet Messages ouvert sur ce compte : ses messages privés ne comptent plus comme non lus.
  useEffect(() => { if (current?.messages) markMessagesSeen(current.id).catch(() => {}) }, [current?.id, current?.messages, open?.id])
  useEffect(() => {
    if (open || !current?.messages) return
    const timer = setInterval(() => { if (AppState.currentState === 'active') convs.reload() }, 30000)
    return () => clearInterval(timer)
  }, [open?.id, current?.messages]) // eslint-disable-line react-hooks/exhaustive-deps
  // La liste de Meta se met à jour quelques secondes après le message : relue tout de suite, puis 4 s après.
  useLiveDm(current ? orgOf(current.platform, current.id) : null, open || !current?.messages ? null : current.id, () => { convs.reload(); setTimeout(() => convs.reload(), 4000) },
    current?.platform)
  if (open && current && !wide) return <View style={{ flex: 1 }}><Thread acc={current} conv={open} onBack={() => setOpen(null)} /></View>
  const extras = (
    <>
      {dm.length > 1 ? (
        <ChipRow label={t((dm.every(a => a.platform === dm[0].platform) && APP_PLATFORMS[dm[0].platform].dm?.accountsLabel) || 'Compte')}>
          {dm.map(a => <Chip key={keyOf(a)} label={a.name || PLATFORM_LABEL[a.platform]} left={<PlatformLogo platform={a.platform} size={14} />}
            selected={keyOf(a) === acc} onPress={() => { setAcc(keyOf(a)); setOpen(null) }} />)}
        </ChipRow>
      ) : null}
      {current && !current.messages
        ? <Msg>{current.source === 'routine' ? t('Les messages de ce compte (géré par la routine) se lisent dans Instagram.') : current.notice ? t(current.notice) : t('Messages indisponibles pour ce compte.')}</Msg>
        : null}
      {convs.error ? <Msg kind="err">{convs.error}</Msg> : null}
    </>
  )
  const empty = !dm.length ? <Empty title={t('Aucun compte Instagram ni Page Facebook')} icon="comment">{t('Les messages privés concernent Instagram et Messenger (Pages Facebook).')}</Empty>
    : current?.messages ? (convs.data ? <Txt small muted>{t('Aucune conversation.')}</Txt> : <View style={{ gap: space.md }}><Skeleton h={56} n={4} /></View>)
    : undefined
  const list = (
    <FlatList
      data={current?.messages ? convs.data || [] : []}
      keyExtractor={x => x.id}
      contentContainerStyle={wide ? { padding: space.sm, gap: 4 } : listStyle}
      refreshControl={<RefreshControl refreshing={convs.loading && !!convs.data} onRefresh={() => { convs.reload(); onRefresh() }} tintColor={c.muted} />}
      renderItem={({ item }) => (
        <Pressable onPress={() => setOpen(item)} accessibilityRole="button" accessibilityState={wide ? { selected: open?.id === item.id } : undefined}
          accessibilityLabel={`${dmName(item.with, current?.platform)}. ${item.last_from_me ? t('Vous : ') : ''}${item.last || ''}`}
          style={({ pressed, hovered }) => [{ backgroundColor: c.surface, borderRadius: radius.md, padding: space.md, minHeight: 56,
            flexDirection: 'row', alignItems: 'center', gap: space.md, opacity: pressed ? 0.6 : 1 },
            (hovered || (wide && open?.id === item.id)) && { backgroundColor: c.surface2 }]}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Row style={{ justifyContent: 'space-between' }}>
              <Txt bold numberOfLines={1} style={{ flex: 1 }}>{dmName(item.with, current?.platform)}</Txt>
              <Txt small faint>{fmtAgo(item.updated_at)}</Txt>
            </Row>
            <Txt small muted numberOfLines={1}>{item.last_from_me ? t('Vous : ') : ''}{item.last}</Txt>
          </View>
          <Icon name="right" size={18} color={c.faint} />
        </Pressable>
      )}
      ListHeaderComponent={wide ? undefined : <View style={{ gap: space.md }}>{top}{extras}</View>}
      ListEmptyComponent={empty}
    />
  )
  if (!wide) return list
  // Deux volets dans la colonne de contenu : l'en-tête de l'onglet au-dessus, puis la liste et la conversation.
  return (
    <View style={{ flex: 1, padding: space.lg, gap: space.md, ...contentBox }}>
      {top}
      {extras}
      {current?.messages ? (
        <View style={{ flex: 1, minHeight: 320, flexDirection: 'row', backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: c.border, overflow: 'hidden' }}>
          <View style={{ width: 340, borderRightWidth: 1, borderColor: c.border }}>{list}</View>
          <View style={{ flex: 1, minWidth: 0 }}>
            {open ? <Thread acc={current} conv={open} onBack={() => setOpen(null)} side />
              : <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: space.xl }}>
                  <Empty bare title={t('Choisissez une conversation')} icon="comment">{t('Elle s’ouvre ici, à côté de la liste.')}</Empty>
                </View>}
          </View>
        </View>
      ) : empty}
    </View>
  )
}

export default function Comments() {
  const { c } = useTheme()
  const { org, orgOf } = useSession()
  const { canEdit } = useRole()
  const [tab, setTab] = useState<Tab>('todo')
  const accounts = useLoad(s => getInboxAccounts(s), [], 'inbox-accounts')
  const [syncMsg, setSyncMsg] = useState<{ kind: 'info' | 'err'; text: string } | null>(null)
  const sync = async () => {
    setSyncMsg(null)
    try {
      // « Tous » : chaque espace des comptes affichés est relu.
      const orgs = [...new Set((accounts.data || []).map(a => orgOf(a.platform, a.id)))]
      const all = await Promise.all((orgs.length ? orgs : [org]).map(o => syncInbox(o)))
      const r = { comments: all.reduce((n, x) => n + x.comments, 0), notices: all.flatMap(x => x.notices || []) }
      const head = r.comments > 1 ? t('{n} commentaires relus.', { n: r.comments }) : t('{n} commentaire relu.', { n: r.comments })
      setSyncMsg({ kind: 'info', text: `${head}${r.notices?.length ? ` ${r.notices.map(x => t(x)).join(' ')}` : ''}` })
      accounts.reload()
    } catch (e) { setSyncMsg({ kind: 'err', text: errText(e) }) }
  }
  const fresh = (accounts.data || []).reduce((s, a) => s + (a.new || 0), 0)
  const top = (
    <View style={{ gap: space.md }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <View style={{ flex: 1 }}>
          <Txt size={26} bold accessibilityRole="header">{t('Commentaires')}</Txt>
          {fresh ? <Txt small muted>{fresh > 1 ? t('{n} nouveaux', { n: fresh }) : t('{n} nouveau', { n: fresh })}</Txt> : null}
        </View>
        <Button small icon="refresh" title={t('Relire')} onPress={sync} accessibilityLabel={t('Relire les commentaires')} />
      </Row>
      {syncMsg ? <Msg kind={syncMsg.kind}>{syncMsg.text}</Msg> : null}
      {accounts.error ? <Msg kind="err">{accounts.error}</Msg> : null}
      {accounts.data ? <Notices accounts={accounts.data} /> : null}
      <Seg<Tab> value={tab} onChange={setTab} label={t('Vue')} options={[['todo', t('À traiter')], ['keyword', t('Mot-clé')], ['messages', t('Messages')]]} />

    </View>
  )
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {tab === 'todo' ? <Todo top={top} canEdit={canEdit} onRefresh={accounts.reload} /> : null}
      {tab === 'keyword' ? <Keyword top={top} canEdit={canEdit} onRefresh={accounts.reload} /> : null}
      {tab === 'messages' ? (
        accounts.data ? <Messages top={top} accounts={accounts.data} onRefresh={accounts.reload} />
          : <View style={{ padding: space.lg, gap: space.md }}>{top}<Skeleton h={56} n={3} /></View>
      ) : null}
    </View>
  )
}
