// Fiche d'une publication ou d'un brouillon (comme la fenêtre « Publication » du planning web) : titre, date, aperçu
// pleine largeur adapté à la nature, Télécharger, fiche vidéo, légende commune repliable, puis une carte par plateforme
// avec son état et ses actions ; brouillon : comptes visés, heure prévue, Programmer et Supprimer à la place des cartes
// de ses cibles en brouillon.
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import * as Haptics from 'expo-haptics'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Pressable, ScrollView, View, useWindowDimensions, type ScrollViewInstance } from 'react-native'
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler'
import Animated, { Easing, ReduceMotion, useAnimatedStyle, useReducedMotion, useSharedValue, withSpring, withTiming } from 'react-native-reanimated'
import { scheduleOnRN } from 'react-native-worklets'
import { deletePost, getAsset, getCalendar, getPost, type Asset, type CalendarItem, type Post } from '../../lib/api'
import { fmtDateTime, fmtDuration } from '../../lib/format'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Chip, Icon, Loading, Msg, PlatformTag, Row, Screen, Skeleton, Txt, groupHex } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space, useTheme } from '../../ui/theme'
import { groupOf, isTrial, shortTitle, type VideoItem } from '../../features/planning/calendar'
import { apiUrl, openLink } from '../../features/planning/media'
import { PlatformCard } from '../../features/planning/PlatformCard'
import { initialOpen, isVideoPost, kindLabel, postItems, postWindow, sheetCards, splitCommon } from '../../features/planning/sheet'
import { downloadPlan, isDraftPost, isTextLayout, mediaAvailable, previewLayout } from '../../core/post-preview.ts'
import { RightsBox } from '../../features/planning/RightsBox'
import { ReferencesBox } from '../../features/planning/ReferencesBox'
import { TrialCompare } from '../../features/planning/TrialCompare'
import { PostPreview } from '../../features/planning/PostPreview'
import { DownloadButton } from '../../features/planning/DownloadButton'
import { draftWhen, ScheduleDraftSheet } from '../../features/planning/ScheduleDraftSheet'
import { useCounters } from '../../lib/counters'
import { t } from '../../lib/i18n'
import { can } from '../../lib/platforms'
import { GroupAvatar } from '../../ui/GroupAvatar'
import { listPosition, swipeDirection, type ListPosition } from '../../core/planning-nav.ts'
import { navList } from '../../features/planning/nav-store'
import { EditingProvider, useOpenEdits } from '../../features/planning/editing'
import { useShownVersion } from '../../features/planning/trial-version'
import { versionLabel } from '../../core/trial-compare.ts'

/** Brouillon : comptes visés, heure prévue, Programmer et Supprimer. */
function DraftPanel({ post, canEdit, onScheduled }: { post: Post; canEdit: boolean; onScheduled: (msg: string) => void }) {
  const { c } = useTheme()
  const router = useRouter()
  const counters = useCounters()
  const [scheduling, setScheduling] = useState(false)
  const [err, setErr] = useState('')
  const when = draftWhen(post)
  const drafts = post.targets.filter(x => x.status === 'DRAFT')
  const title = post.title || t('Sans titre')
  const remove = () => {
    showDialog(t('Supprimer ce brouillon ?'), t('Il ne partira sur aucun compte. Rien n’est encore publié.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Supprimer'), style: 'destructive', onPress: async () => {
        setErr('')
        try { await deletePost(post.id, drafts.map(x => x.id)); counters.refresh(); router.back() } catch (e) { setErr((e as Error).message) }
      } },
    ])
  }
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold muted accessibilityRole="header">{t('Comptes visés')}</Txt>
      <View style={{ gap: 4 }}>
        {drafts.map(x => <PlatformTag key={x.id} platform={x.platform} label={x.account_name} />)}
      </View>
      <Row gap={4}>
        <Icon name="clock" size={14} color={when ? c.muted : c.warn} />
        <Txt small color={when ? c.muted : c.warn}>{when ? t('Prévue le {date}', { date: fmtDateTime(when.toISOString()) }) : t('Heure à choisir')}</Txt>
      </Row>
      {canEdit ? (
        <Row gap={space.sm}>
          <Button kind="primary" small icon="calendar" title={t('Programmer')} flex onPress={() => setScheduling(true)} />
          <Button kind="ghost" small icon="trash" title={t('Supprimer')} onPress={remove} accessibilityLabel={t('Supprimer {title}', { title })} />
        </Row>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {scheduling ? <ScheduleDraftSheet p={post} onClose={() => setScheduling(false)}
        onDone={msg => { setScheduling(false); counters.refresh(); onScheduled(msg) }} /> : null}
    </View>
  )
}

/** Légende commune : texte repliable et hashtags. */
function CommonCaption({ body, tags, onStripTouch }: { body: string; tags: string[]; onStripTouch: () => void }) {
  const { c } = useTheme()
  const [more, setMore] = useState(false)
  if (!body && !tags.length) return null
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold muted accessibilityRole="header">{t('Légende commune')}</Txt>
      {body ? <Txt small numberOfLines={more ? undefined : 3} selectable>{body}</Txt> : null}
      {body.length > 140 ? (
        <Pressable onPress={() => setMore(m => !m)} accessibilityRole="button" style={{ minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' }}>
          <Txt small bold color={c.accent}>{more ? t('Voir moins') : t('Voir plus')}</Txt>
        </Pressable>
      ) : null}
      {tags.length ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6 }} accessibilityLabel={t('Hashtags')}
          onTouchStart={onStripTouch}>
          {tags.map(tag => <Chip key={tag} label={tag} />)}
        </ScrollView>
      ) : null}
    </View>
  )
}

/** Liens sous l'aperçu : fiche vidéo (stats et commentaires), dossier Drive. */
function PostLinks({ videoId, folderUrl }: { videoId: number | null; folderUrl: string | null | undefined }) {
  const { c } = useTheme()
  const router = useRouter()
  return (
    <>
      {videoId != null ? (
        <Pressable onPress={() => router.push({ pathname: '/video/[id]', params: { id: String(videoId) } })} accessibilityRole="link"
          accessibilityLabel={t('Fiche vidéo : stats et commentaires')} style={{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 4 }}>
          <Txt small bold color={c.accent}>{t('Stats et commentaires')}</Txt><Icon name="right" size={16} color={c.accent} />
        </Pressable>
      ) : null}
      {folderUrl ? (
        <Pressable onPress={() => openLink(folderUrl)} accessibilityRole="link" accessibilityLabel={t('Ouvrir le dossier Drive')}
          style={{ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 4 }}>
          <Txt small color={c.muted}>{t('Dossier Drive')}</Txt><Icon name="external" size={14} color={c.muted} />
        </Pressable>
      ) : null}
    </>
  )
}

/** Ce que l'aperçu et Télécharger montrent d'une publication : mise en page, fichiers, lecture, miniature du fichier. */
function mediaOf(p: Post, asset: Asset | null, org: number | null, thumbnail: boolean) {
  const available = mediaAvailable(p)
  const layout = previewLayout(p.kind, { hasMedia: available, mime: p.mime_type, itemCount: p.item_count ?? p.items?.length })
  const stream = !available ? null : layout === 'video' && asset?.stream ? apiUrl(asset.stream, org) : apiUrl(`/api/cm/posts/${p.id}/video`, null)
  return { layout, plan: downloadPlan(p, { thumbnail }), stream, assetThumb: asset?.thumbnail ? apiUrl(asset.thumbnail, org) : null }
}

const PREVIEW_PLACEHOLDER_H = 213
const SLIDE_OUT_MS = 170
const SPRING = { damping: 18, stiffness: 200, mass: 1, reduceMotion: ReduceMotion.Never }
/** Part du glisser suivie au-delà de la première ou de la dernière publication (retour élastique). */
const EDGE_RESISTANCE = 0.25
const BLOCKED_NOTE_MS = 4000

export default function PublicationScreen() {
  return <EditingProvider><PostPager /></EditingProvider>
}

/** Passage à la publication voisine : le contenu suit le doigt, part de côté et la suivante arrive de l'autre côté ;
 *  mouvement réduit demandé par le système : changement sans glissement. */
function usePostSwipe(pos: ListPosition<number> | null, locked: boolean, go: (id: number) => void) {
  const { width } = useWindowDimensions()
  const reduced = useReducedMotion()
  const shift = useSharedValue(0)
  const style = useAnimatedStyle(() => ({ transform: [{ translateX: shift.get() }] }))
  // Un glisser commencé sur ce qui défile de côté (diapos, hashtags, barre du lecteur) le fait défiler, sans changer de publication.
  const onStrip = useRef(false)
  const [blocked, setBlocked] = useState(false)
  useEffect(() => { if (!blocked) return; const x = setTimeout(() => setBlocked(false), BLOCKED_NOTE_MS); return () => clearTimeout(x) }, [blocked])
  const arrive = (next: number, out: -1 | 1) => {
    go(next)
    shift.set(-out * width)
    shift.set(withSpring(0, SPRING))
  }
  const move = (dir: 'next' | 'prev') => {
    const next = dir === 'next' ? pos?.next : pos?.prev
    if (next == null || locked) return
    if (reduced) { go(next); return }
    const out = dir === 'next' ? -1 : 1
    shift.set(withTiming(out * width, { duration: SLIDE_OUT_MS, easing: Easing.in(Easing.quad), reduceMotion: ReduceMotion.Never }, () => scheduleOnRN(arrive, next, out)))
  }
  const pan = usePanGesture({
    enabled: !!pos, activeOffsetX: [-24, 24], failOffsetY: [-14, 14], runOnJS: true,
    onUpdate: e => {
      if (onStrip.current || locked || reduced) return
      const free = (e.translationX < 0 ? pos?.next : pos?.prev) != null
      shift.set(free ? e.translationX : e.translationX * EDGE_RESISTANCE)
    },
    onDeactivate: e => {
      const dir = e.canceled || onStrip.current ? null : swipeDirection(e.translationX, e.translationY)
      if (dir && locked) setBlocked(true)
      if (dir && !locked && (dir === 'next' ? pos?.next : pos?.prev) != null) move(dir)
      else shift.set(withSpring(0, SPRING))
    },
    onFinalize: () => { onStrip.current = false },
  })
  return { pan, style, move, blocked, onStripTouch: () => { onStrip.current = true } }
}

/** Ouverte depuis le planning : glisser de côté ou chevrons de l'en-tête pour passer à la publication voisine dans la
 *  liste figée à l'ouverture. Ouverte ailleurs (jeton absent ou inconnu) : la fiche seule. */
function PostPager() {
  const router = useRouter()
  const { id: raw, nav: token } = useLocalSearchParams<{ id: string; nav?: string }>()
  const id = Number(raw)
  const [keys] = useState(() => navList(token))
  const at = keys ? listPosition(keys, id) : null
  const pos = at && at.total > 1 ? at : null
  const locked = useOpenEdits() > 0
  // Mêmes paramètres, autre id : la fiche change sur place, le retour ramène au planning.
  const go = (next: number) => { Haptics.selectionAsync().catch(() => {}); router.setParams({ id: String(next) }) }
  const swipe = usePostSwipe(pos, locked, go)
  return (
    <>
      {pos ? <Stack.Screen options={{ headerRight: () => <PostNav pos={pos} locked={locked} onMove={swipe.move} /> }} /> : null}
      <GestureDetector gesture={swipe.pan}>
        <Animated.View style={[{ flex: 1 }, swipe.style]}>
          <PublicationSheet key={id} id={id} onStripTouch={swipe.onStripTouch} />
        </Animated.View>
      </GestureDetector>
      {swipe.blocked ? (
        <View style={{ position: 'absolute', top: space.sm, left: space.lg, right: space.lg, pointerEvents: 'none' }}>
          <Msg kind="warn">{t('Enregistrez ou annulez la modification en cours pour changer de publication')}</Msg>
        </View>
      ) : null}
    </>
  )
}

/** Chevrons Précédente / Suivante et « k sur N » de l'en-tête ; inactifs aux bornes et pendant une modification. */
function PostNav({ pos, locked, onMove }: { pos: ListPosition<number>; locked: boolean; onMove: (dir: 'next' | 'prev') => void }) {
  const { c } = useTheme()
  const hint = locked ? t('Enregistrez ou annulez la modification en cours pour changer de publication') : undefined
  const step = (dir: 'next' | 'prev') => {
    const off = locked || (dir === 'next' ? pos.next : pos.prev) == null
    return (
      <Pressable onPress={() => onMove(dir)} disabled={off} accessibilityRole="button" accessibilityState={{ disabled: off }} accessibilityHint={hint}
        accessibilityLabel={dir === 'next' ? t('Publication suivante') : t('Publication précédente')} hitSlop={4}
        style={({ pressed }) => ({ width: 40, height: 44, alignItems: 'center', justifyContent: 'center', opacity: off ? 0.3 : pressed ? 0.6 : 1 })}>
        <Icon name={dir === 'next' ? 'right' : 'left'} size={22} color={c.text} />
      </Pressable>
    )
  }
  return (
    <Row gap={0}>
      {step('prev')}
      <Txt small muted>{t('{k} sur {n}', { k: pos.index + 1, n: pos.total })}</Txt>
      {step('next')}
    </Row>
  )
}

function PublicationSheet({ id, onStripTouch }: { id: number; onStripTouch: () => void }) {
  const { c } = useTheme()
  const { org, groups } = useSession()
  const { canEdit } = useRole()

  const post = useLoad(() => getPost(id), [id], 'post-sheet')
  const win = post.data ? postWindow(post.data) : null
  const winKey = win ? `${win[0].getTime()}-${win[1].getTime()}` : ''
  // Le calendrier donne les vidéos relevées (chiffres, fiche vidéo) de cette publication.
  const cal = useLoad(() => (win ? getCalendar({ org: (post.data as (Post & { org_id?: number | null }) | null)?.org_id ?? null, group: null }, win[0], win[1]) : Promise.resolve(null)), [id, winKey], 'post-sheet-cal')
  const assetId = post.data?.asset_id ?? null
  const asset = useLoad(() => (assetId ? getAsset(org, assetId).catch(() => null) : Promise.resolve(null)), [assetId], 'post-sheet-asset')

  const items: CalendarItem[] = useMemo(() => (post.data ? postItems(post.data, cal.data?.items || []) : []), [post.data, cal.data])
  // Reels d'essai Instagram : version 1 = la publication d'origine, puis ses variantes.
  const trials = items.filter(isTrial).filter(i => can(i.platform, 'trials'))
    .sort((x, y) => Number((x as { variant_of?: number | null }).variant_of != null) - Number((y as { variant_of?: number | null }).variant_of != null)
      || ((x as { post_id: number }).post_id - (y as { post_id: number }).post_id))
  const [openKey, setOpenKey] = useState<string | null | undefined>(undefined)
  const shownKey = openKey === undefined ? initialOpen(items) : openKey
  const [pulling, setPulling] = useState(false)
  const [thumbFailed, setThumbFailed] = useState<number[]>([])
  const [note, setNote] = useState('')
  const version = useShownVersion(id, org)
  const scroll = useRef<ScrollViewInstance>(null)
  const previewY = useRef(0)
  const reduced = useReducedMotion()

  const reload = () => { post.reload(); cal.reload(); version.reload() }
  const refresh = () => { setPulling(true); reload(); setTimeout(() => setPulling(false), 800) }
  const choose = (postId: number) => {
    version.select(postId)
    scroll.current?.scrollTo({ y: Math.max(0, previewY.current - space.md), animated: !reduced })
  }

  if (!Number.isFinite(id) || id <= 0) return <Screen><Msg kind="err">{t('Publication introuvable.')}</Msg></Screen>
  if (!post.data) {
    return (
      <Screen>
        {post.error ? <Msg kind="err">{post.error}</Msg> : <><Skeleton h={PREVIEW_PLACEHOLDER_H} /><Skeleton h={64} n={2} /></>}
        {post.loading && !post.error ? <Loading /> : null}
      </Screen>
    )
  }

  const p = post.data
  const group = groupOf(items, groups)
  const video = items.find(i => i.kind === 'video') as VideoItem | undefined
  const common = p.caption || video?.title || ''
  const title = shortTitle(p.title) || t('Sans titre')
  const draft = isDraftPost(p)
  const cards = sheetCards(items, draft)
  const main = mediaOf(p, asset.data, org, !thumbFailed.includes(p.id))
  const layout = main.layout
  const { body, tags } = splitCommon(common)
  // Texte, sondage, fil : le texte entier est déjà dans l'aperçu.
  const showBody = !!body && shortTitle(body) !== title && !isTextLayout(layout)
  const duration = isVideoPost(p) ? p.duration_sec ?? asset.data?.duration_sec ?? video?.duration_sec ?? null : null
  const at = items[0]?.at || p.targets[0]?.scheduled_at || p.created_at
  // Badge traduit (clé « Carrousel · {n} éléments » passée à t() avant d'y mettre le nombre) : kindLabel.
  const badge = kindLabel(p, t)
  // Seuls l'aperçu et Télécharger suivent la version choisie ; le reste de la fiche est celui de la publication ouverte.
  const shown = version.post ?? (version.shownId === p.id ? p : null)
  const media = !shown ? null : shown === p ? main : mediaOf(shown, version.asset, org, !thumbFailed.includes(shown.id))
  const externalUrl = shown === p ? video?.url : version.trial?.url
  const platformThumb = shown === p ? video?.thumbnail_url || main.assetThumb : version.trial?.thumbnail_url || media?.assetThumb

  return (
    <Screen onRefresh={refresh} refreshing={pulling} scrollRef={scroll}>
      {group ? <View style={{ height: 5, borderRadius: 3, backgroundColor: groupHex(group.color) }} accessibilityElementsHidden /> : null}
      <View style={{ gap: 6 }}>
        {group ? <Row gap={6}><GroupAvatar group={group} /><Txt small bold numberOfLines={1}>{group.name}</Txt></Row> : null}
        <Txt bold size={20} accessibilityRole="header" numberOfLines={4}>{title}</Txt>
        <Row gap={6} wrap>
          {draft ? <Chip label={t('Brouillon')} color={c.warn} /> : null}
          <Txt small muted>{fmtDateTime(at)}{duration ? ` · ${fmtDuration(duration)}` : ''}{badge ? ` · ${badge}` : ''}</Txt>
        </Row>
      </View>
      {note ? <Msg kind="ok">{note}</Msg> : null}

      <View onLayout={e => { previewY.current = e.nativeEvent.layout.y }} style={{ gap: 6 }}>
        {shown && media ? (
          <PostPreview key={shown.id} post={shown} layout={media.layout} missing={media.plan.reason} stream={media.stream} externalUrl={externalUrl}
            platformThumb={platformThumb} onStripTouch={onStripTouch}
            onThumbnailError={() => setThumbFailed(f => (f.includes(shown.id) ? f : [...f, shown.id]))} />
        ) : version.error ? <Msg kind="err">{version.error}</Msg> : <Skeleton h={PREVIEW_PLACEHOLDER_H} />}
        {version.trial ? (
          <View accessibilityLiveRegion="polite"><Txt small muted>{t('Version affichée : {version}', { version: versionLabel(version.trial) })}</Txt></View>
        ) : null}
      </View>
      <Row gap={space.md} wrap style={{ alignItems: 'flex-start' }}>
        {shown && media ? <DownloadButton post={shown} plan={media.plan} /> : null}
        <PostLinks videoId={video ? video.id : null} folderUrl={asset.data?.folder_url} />
      </Row>

      <RightsBox post={p} canEdit={canEdit} onSaved={next => post.setData(next)} />
      <ReferencesBox post={p} />
      {version.trials ? <TrialCompare data={version.trials} shown={version.shownId} onSelect={choose} /> : null}

      <CommonCaption body={showBody ? body : ''} tags={tags} onStripTouch={onStripTouch} />

      {draft ? <DraftPanel post={p} canEdit={canEdit} onScheduled={msg => { setNote(msg); reload() }} /> : null}
      {draft && cards.length === 0 ? null : (
        <View style={{ gap: space.sm }}>
          <Txt small bold muted accessibilityRole="header">{t('Plateformes')}</Txt>
          {cards.length === 0 ? <Txt small muted>{t('Aucune plateforme (publication annulée).')}</Txt> : null}
          {cards.map(i => {
            const k = `${i.kind}-${i.id}`
            const n = trials.indexOf(i)
            return <PlatformCard key={k} item={i} common={common} open={shownKey === k} canEdit={canEdit} targets={p.targets} kind={p.kind}
              trial={n >= 0 ? { n: n + 1, total: trials.length } : undefined}
              onToggle={() => setOpenKey(shownKey === k ? null : k)} onChanged={reload} />
          })}
        </View>
      )}
      {post.error ? <Msg kind="err">{post.error}</Msg> : null}
      {draft && cards.length === 0 ? null : <Txt size={12} faint>{t('Plein : publiée · pointillé : programmée · orange : brouillon TikTok · rouge : échec. Une notification arrive quand une vidéo part ou échoue.')}</Txt>}
    </Screen>
  )
}
