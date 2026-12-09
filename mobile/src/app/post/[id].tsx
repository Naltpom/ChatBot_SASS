// Fiche d'une publication ou d'un brouillon (comme la fenêtre « Publication » du planning web) : titre, date, aperçu
// pleine largeur adapté à la nature, Télécharger, fiche vidéo, légende commune repliable, puis une carte par plateforme
// avec son état et ses actions ; brouillon : comptes visés, heure prévue, Programmer et Supprimer à la place des cartes
// de ses cibles en brouillon. Fichier retiré du stockage : « Média supprimé » sous l'aperçu (couverture et légende
// restent), téléchargement, « Publier maintenant » et « Relancer » grisés avec leur motif.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useMemo, useState } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import { deletePost, getAsset, getCalendar, getPost, type CalendarItem, type Post } from '../../lib/api'
import { fmtDateTime, fmtDuration } from '../../lib/format'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Chip, Icon, Loading, Msg, PlatformTag, Row, Screen, Skeleton, Txt, groupHex } from '../../ui/kit'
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
function CommonCaption({ body, tags }: { body: string; tags: string[] }) {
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
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6 }} accessibilityLabel={t('Hashtags')}>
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

export default function PublicationScreen() {
  const { c } = useTheme()
  const { id: raw } = useLocalSearchParams<{ id: string }>()
  const id = Number(raw)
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
  const [thumbnailFailed, setThumbnailFailed] = useState(false)
  const [note, setNote] = useState('')

  const reload = () => { post.reload(); cal.reload() }
  const refresh = () => { setPulling(true); reload(); setTimeout(() => setPulling(false), 800) }

  if (!Number.isFinite(id) || id <= 0) return <Screen><Msg kind="err">{t('Publication introuvable.')}</Msg></Screen>
  if (!post.data) {
    return (
      <Screen>
        {post.error ? <Msg kind="err">{post.error}</Msg> : <><Skeleton h={213} /><Skeleton h={64} n={2} /></>}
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
  const available = mediaAvailable(p)
  const removed = mediaRemovedState(p)
  const layout = previewLayout(p.kind, { hasMedia: available, mime: p.mime_type, itemCount: p.item_count ?? p.items?.length })
  const { body, tags } = splitCommon(common)
  // Texte, sondage, fil : le texte entier est déjà dans l'aperçu.
  const showBody = !!body && shortTitle(body) !== title && !isTextLayout(layout)
  const duration = isVideoPost(p) ? p.duration_sec ?? asset.data?.duration_sec ?? video?.duration_sec ?? null : null
  const at = items[0]?.at || p.targets[0]?.scheduled_at || p.created_at
  // Badge traduit (clé « Carrousel · {n} éléments » passée à t() avant d'y mettre le nombre) : kindLabel.
  const badge = kindLabel(p, t)
  const plan = downloadPlan(p, { thumbnail: !thumbnailFailed })
  const stream = !available ? null : layout === 'video' && asset.data?.stream ? apiUrl(asset.data.stream, org) : apiUrl(`/api/cm/posts/${p.id}/video`, null)
  const platformThumb = video?.thumbnail_url || (asset.data?.thumbnail ? apiUrl(asset.data.thumbnail, org) : null)

  return (
    <Screen onRefresh={refresh} refreshing={pulling}>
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

      <PostPreview post={p} layout={layout} missing={plan.reason} stream={stream} externalUrl={video?.url} platformThumb={platformThumb}
        onThumbnailError={() => setThumbnailFailed(true)} />
      {removed ? <RemovedNotice removed={removed} video={isVideoPost(p)} /> : null}
      <Row gap={space.md} wrap style={{ alignItems: 'flex-start' }}>
        <DownloadButton post={p} plan={plan} />
        <PostLinks videoId={video ? video.id : null} folderUrl={asset.data?.folder_url} />
      </Row>

      <RightsBox post={p} canEdit={canEdit} onSaved={next => post.setData(next)} />
      <ReferencesBox post={p} />
      <TrialCompare postId={id} refreshKey={post.data} />

      <CommonCaption body={showBody ? body : ''} tags={tags} />

      {draft ? <DraftPanel post={p} canEdit={canEdit} onScheduled={msg => { setNote(msg); reload() }} /> : null}
      {draft && cards.length === 0 ? null : (
        <View style={{ gap: space.sm }}>
          <Txt small bold muted accessibilityRole="header">{t('Plateformes')}</Txt>
          {cards.length === 0 ? <Txt small muted>{t('Aucune plateforme (publication annulée).')}</Txt> : null}
          {cards.map(i => {
            const k = `${i.kind}-${i.id}`
            const n = trials.indexOf(i)
            return <PlatformCard key={k} item={i} common={common} open={shownKey === k} canEdit={canEdit} targets={p.targets} kind={p.kind}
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
