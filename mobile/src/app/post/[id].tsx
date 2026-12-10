// Fiche d'une publication ou d'un brouillon (comme la fenêtre « Publication » du planning web) : titre, date, aperçu
// pleine largeur adapté à la nature, Télécharger, fiche vidéo, légende commune repliable, puis une carte par plateforme
// avec son état et ses actions ; brouillon : comptes visés, heure prévue, Programmer et Supprimer à la place des cartes
// de ses cibles en brouillon. Fichier retiré du stockage : « Média supprimé » sous l'aperçu (couverture et légende
// restent), téléchargement, « Publier maintenant » et « Relancer » grisés avec leur motif. Compte dont la publication
// est mise en attente par cm (réseau fermé, compte déconnecté) : son motif sous l'aperçu.
import { useRouter } from 'expo-router'
import { useMemo, useRef, useState } from 'react'
import { Pressable, ScrollView, View, type ScrollViewInstance } from 'react-native'
import { deletePost, getAsset, getCalendar, getPost, PLATFORM_LABEL, type Asset, type CalendarItem, type Post } from '../../lib/api'
import { fmtDateTime, fmtDuration } from '../../lib/format'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Chip, Icon, Loading, Msg, PlatformLogo, PlatformTag, Row, Screen, Skeleton, Txt, groupHex } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space, useTheme } from '../../ui/theme'
import { groupOf, isTrial, shortTitle, type VideoItem } from '../../features/planning/calendar'
import { apiUrl, openLink } from '../../features/planning/media'
import { PlatformCard } from '../../features/planning/PlatformCard'
import { initialOpen, isVideoPost, kindLabel, postItems, postWindow, sheetCards, splitCommon } from '../../features/planning/sheet'
import { downloadPlan, isDraftPost, isTextLayout, mediaAvailable, mediaRemovedState, previewLayout, type MediaRemovedState } from '../../core/post-preview.ts'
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
import { EditingProvider } from '../../features/planning/editing'
import { PostPager } from '../../features/planning/post-pager'
import { useShownVersion } from '../../features/planning/trial-version'
import { versionLabel } from '../../core/trial-compare.ts'
import { pausedReason, pausedRights } from '../../core/networks.ts'
import { useNow } from '../../lib/hooks'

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

/** « Média supprimé » : pourquoi, quand, et, pour une vidéo, où la redéposer (le redépôt se fait sur le site) ; pour le
 *  reste, recréer la publication. */
function RemovedNotice({ removed, video }: { removed: MediaRemovedState; video: boolean }) {
  return (
    <Msg kind="warn">
      <Txt small bold>{t(removed.label)}</Txt>
      <Txt small>{t(removed.detail)}</Txt>
      {removed.at ? <Txt small muted>{t('Supprimé le {date}', { date: fmtDateTime(removed.at) })}</Txt> : null}
      <Txt small>{video ? t('Pour la réutiliser, redéposez la vidéo depuis cm.chapote.fr.') : t(removed.blocked.retry)}</Txt>
    </Msg>
  )
}

/** Comptes dont la publication est annulée ou mise en pause par cm, avec son motif (reprise possible avant son heure). */
function PausedNotice({ post }: { post: Post }) {
  const now = useNow(60_000)
  const list = post.targets.flatMap(x => {
    const rights = pausedRights(x, post.kind)
    const why = rights ? t(rights.text, { network: rights.network, nature: rights.nature ? t(rights.nature) : '' }) : pausedReason(x, now)
    return why ? [{ x, why }] : []
  })
  if (!list.length) return null
  return (
    <Msg kind="warn">
      {list.map(({ x, why }) => (
        <Row key={x.id} gap={space.xs} style={{ alignItems: 'flex-start' }}>
          <PlatformLogo platform={x.platform} size={16} />
          <Txt small style={{ flex: 1 }}><Txt small bold>{x.account_name || PLATFORM_LABEL[x.platform]}</Txt>{` · ${t(why)}`}</Txt>
        </Row>
      ))}
    </Msg>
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

const renderSheet = (id: number, onStripTouch: () => void) => <PublicationSheet key={id} id={id} onStripTouch={onStripTouch} />

export default function PublicationScreen() {
  return <EditingProvider><PostPager sheet={renderSheet} /></EditingProvider>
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

  const reload = () => { post.reload(); cal.reload(); version.reload() }
  const refresh = () => { setPulling(true); reload(); setTimeout(() => setPulling(false), 800) }
  const choose = (postId: number) => {
    version.select(postId)
    scroll.current?.scrollTo({ y: Math.max(0, previewY.current - space.md), animated: true })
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
  const removed = mediaRemovedState(p)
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
      {removed ? <RemovedNotice removed={removed} video={isVideoPost(p)} /> : null}
      <PausedNotice post={p} />
      <Row gap={space.md} wrap style={{ alignItems: 'flex-start' }}>
        {shown && media ? <DownloadButton post={shown} plan={media.plan} /> : null}
        <PostLinks videoId={video ? video.id : null} folderUrl={asset.data?.folder_url} />
      </Row>

      <RightsBox post={p} canEdit={canEdit} onSaved={next => post.setData(next)} />
      <ReferencesBox post={p} />
      {version.trials ? <TrialCompare data={version.trials} shown={version.shownId} onSelect={choose} onStripTouch={onStripTouch} /> : null}

      <CommonCaption body={showBody ? body : ''} tags={tags} onStripTouch={onStripTouch} />

      {draft ? <DraftPanel post={p} canEdit={canEdit} onScheduled={msg => { setNote(msg); reload() }} /> : null}
      {draft && cards.length === 0 ? null : (
        <View style={{ gap: space.sm }}>
          <Txt small bold muted accessibilityRole="header">{t('Plateformes')}</Txt>
          {cards.length === 0 ? <Txt small muted>{t('Aucune plateforme (publication annulée).')}</Txt> : null}
          {cards.map(i => {
            const k = `${i.kind}-${i.id}`
            const n = trials.indexOf(i)
            return <PlatformCard key={k} item={i} common={common} open={shownKey === k} canEdit={canEdit} targets={p.targets} kind={p.kind} duration={duration}
              trial={n >= 0 ? { n: n + 1, total: trials.length } : undefined} removed={removed}
              onToggle={() => setOpenKey(shownKey === k ? null : k)} onChanged={reload} />
          })}
        </View>
      )}
      {post.error ? <Msg kind="err">{post.error}</Msg> : null}
      {draft && cards.length === 0 ? null : <Txt size={12} faint>{t('Plein : publiée · pointillé : programmée · orange : brouillon TikTok · rouge : échec. Une notification arrive quand une vidéo part ou échoue.')}</Txt>}
    </Screen>
  )
}
