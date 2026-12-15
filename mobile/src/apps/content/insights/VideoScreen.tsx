import { FEATURES } from '../../../lib/features'
// Fiche d'une vidéo : la même vidéo sur chaque plateforme (cm/src/apps/content/insights/VideoSheet.tsx).
// Filtre Toutes / plateforme : lecteur, chiffres et commentaires suivent le filtre.
// Lecteur : la vidéo d'origine lue depuis le Drive (par notre API, avec la session) ; à défaut,
// la vignette ouvre la vidéo chez la plateforme dans le navigateur.
import { useEvent } from 'expo'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useVideoPlayer, VideoView } from 'expo-video'
import { useEffect, useState } from 'react'
import { Pressable, RefreshControl, View } from 'react-native'
import { getCommentsPage, getVideoSheet, PLATFORM_LABEL, type Comment, type Platform, type SheetVideo } from '../../../lib/api'
import { fmtDate, num } from '../../../lib/format'
import { API_URL, authHeaders } from '../../../lib/http'
import { appPart } from '../../../lib/app-parts'
import { errorInfo } from '../../../lib/session-logic'
import { useLoad, useRole, useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { Button, Card, Chip, Divider, Empty, Msg, PlatformLogo, Row, Skeleton, Txt } from '../../../ui/kit'
import { CellDivider, List } from '../../../ui/list'
import { radius, space, useTheme } from '../../../ui/theme'
import { openWeb, usePages } from '../../../lib/list-hooks'
import { absoluteUrl, isOwnUrl, sumField, videoFields } from './logic'
import { ChipRow, SectionHead, Thumb } from '../../../ui/lists'
import { openHref } from '../../../lib/nav-logic'
import { t } from '../../../lib/i18n'
import { appPlatform } from '../../../lib/platforms'


/** Vidéo d'origine (Drive) lue par l'API : la session part dans les en-têtes de la requête. */
function StreamPlayer({ url, ratio }: { url: string; ratio: number }) {
  const { c } = useTheme()
  const player = useVideoPlayer(null)
  const { status } = useEvent(player, 'statusChange', { status: player.status })
  const [err, setErr] = useState(false)
  const sourceChanged = useChanged(url, player)
  if (sourceChanged) setErr(false)
  useEffect(() => {
    let alive = true
    ;(async () => {
      const headers = isOwnUrl(API_URL, url) ? await authHeaders() : undefined
      if (alive) await player.replaceAsync({ uri: url, headers })
    })().catch(() => { if (alive) setErr(true) })
    return () => { alive = false }
  }, [url, player])
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ width: '100%', aspectRatio: ratio, maxHeight: 560, alignSelf: 'center', borderRadius: radius.lg, overflow: 'hidden', backgroundColor: c.surface2 }}>
        <VideoView player={player} style={{ flex: 1 }} nativeControls contentFit="contain" fullscreenOptions={{ enable: true }}
          accessibilityLabel={t('Lecteur vidéo')} />
      </View>
      {err || status === 'error' ? <Msg kind="err">{t('Lecture impossible pour l’instant. Réessayez plus tard.')}</Msg> : null}
    </View>
  )
}

/** Sans vidéo d'origine : la vignette ouvre la plateforme (YouTube, TikTok, Instagram) dans le navigateur. */
function OpenOnPlatform({ v }: { v: SheetVideo }) {
  const { c } = useTheme()
  const url = v.url || v.embed
  const wide = !!appPlatform(v.platform)?.landscape?.(v)      // YouTube au-delà de 3 min : vignette paysage
  if (!url) return <Txt small muted center style={{ paddingVertical: space.xl }}>{t('Lecteur indisponible pour cette plateforme')}</Txt>
  return (
    <Pressable onPress={() => openWeb(url)} accessibilityRole="button" accessibilityLabel={t('Lire sur {platform}', { platform: PLATFORM_LABEL[v.platform] })}
      style={({ pressed }) => ({ alignSelf: 'center', opacity: pressed ? 0.7 : 1 })}>
      <Thumb uri={v.thumbnail_url} w={wide ? 320 : 220} h={wide ? 180 : 390} />
      <View style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center', justifyContent: 'center' }}>
        <View style={{ backgroundColor: c.ink, borderRadius: 999, paddingHorizontal: 16, minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <PlatformLogo platform={v.platform} size={18} />
          <Txt bold color={c.onInk}>{t('Lire sur {platform}', { platform: PLATFORM_LABEL[v.platform] })}</Txt>
        </View>
      </View>
    </Pressable>
  )
}

export default function VideoSheetScreen() {
  const { c } = useTheme()
  const router = useRouter()
  const { id } = useLocalSearchParams<{ id: string }>()
  const { org, spaces } = useSession()
  const { canEdit } = useRole()
  // Vidéo d'un groupe partagé : son espace n'est pas forcément l'espace courant ; on essaie les autres.
  const sheet = useLoad(async () => {
    const tries = [org, ...spaces.map(s => s.org_id).filter(o => o !== org)]
    let last: unknown = null
    for (const o of tries) {
      try { return await getVideoSheet(o, Number(id)) } catch (e) { last = e; const { status } = errorInfo(e); if (status !== 404 && status !== 403) throw e }
    }
    throw last
  }, [id, org], 'video-sheet')
  const [p, setP] = useState<'all' | Platform>('all')
  const d = sheet.data
  const shown = d ? d.videos.filter(v => p === 'all' || v.platform === p) : []
  // Chiffres que donnent les plateformes affichées (un podcast n'a que des écoutes).
  const fields = videoFields(shown.map(v => v.platform))
  const ids = shown.map(v => v.id).join(',')
  const pages = usePages((s, cursor) => (ids && FEATURES.comments ? getCommentsPage(org, { status: 'all', videos: ids, cursor }) : Promise.resolve({ items: [] as Comment[], next: null })),
    [ids, org], 'video-sheet-comments')
  const [changed, setChanged] = useState<Record<number, Comment | null>>({})
  const commentsPart = appPart('comments')
  const comments = commentsPart.applyChanges(pages.items || [], changed, 'all')
  const data = d && FEATURES.comments ? comments : []
  const drafts = commentsPart.useDrafts()
  const scopeLabel = p === 'all' ? t('toutes plateformes') : PLATFORM_LABEL[p]
  const stream = d?.asset?.stream ? absoluteUrl(API_URL, d.asset.stream) : null
  const asset = d?.asset
  const folderUrl = asset?.folder_url
  const ratio = d?.asset?.width && d.asset.height ? d.asset.width / d.asset.height : 9 / 16

  const header = (
    <View style={{ gap: space.lg, paddingBottom: space.sm }}>
      <Txt size={22} bold accessibilityRole="header" numberOfLines={3}>{d?.title || (sheet.loading ? '…' : t('Vidéo'))}</Txt>
      {sheet.error ? <Msg kind="err">{sheet.error}</Msg> : null}
      {!d && sheet.loading ? <Skeleton h={300} /> : null}
      {d ? (
        <>
          {d.videos.length > 1 ? (
            <ChipRow label={t('Plateforme')}>
              <Chip label={t('Toutes')} selected={p === 'all'} onPress={() => setP('all')} />
              {d.videos.map(v => (
                <Chip key={v.id} label={PLATFORM_LABEL[v.platform]} selected={p === v.platform} onPress={() => setP(v.platform)}
                  left={<PlatformLogo platform={v.platform} size={14} />} />
              ))}
            </ChipRow>
          ) : null}
          {stream ? <StreamPlayer url={stream} ratio={ratio} /> : shown[0] ? <OpenOnPlatform v={shown.find(v => v.url) || shown[0]} /> : null}
          <Row wrap style={{ justifyContent: 'center' }}>
            {shown.map(({ id, platform, url }) => (url ? (
              <Button key={id} small title={t('Voir sur {platform}', { platform: PLATFORM_LABEL[platform] })} icon="external" onPress={() => openWeb(url)} />
            ) : null))}
            {folderUrl ? <Button small title={t('Dossier Drive')} icon="layers" onPress={() => openWeb(folderUrl)} /> : null}
            {asset ? <Button small title={t('Bibliothèque')} icon="folder" onPress={() => router.push(`/asset/${asset.id}`)} /> : null}
          </Row>

          <View style={{ gap: space.sm }}>
            <Txt size={18} bold accessibilityRole="header">{t('Chiffres')} <Txt small muted>· {scopeLabel}</Txt></Txt>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
              {fields.map(([f, l]) => (
                <Card key={f} style={{ flexBasis: '47%', flexGrow: 1, padding: space.md, gap: 2 }}>
                  <Txt small muted>{t(l)}</Txt>
                  <Txt size={22} bold>{num(sumField(shown, v => v[f]))}</Txt>
                </Card>
              ))}
            </View>
            {d.videos.length > 1 && p === 'all' ? (
              <Card style={{ paddingVertical: space.sm, gap: 0 }}>
                {d.videos.map((v, i) => (
                  <View key={v.id}>
                    {i ? <Divider /> : null}
                    <View accessible accessibilityLabel={`${PLATFORM_LABEL[v.platform]}, ${v.account_name || ''} : ${videoFields([v.platform]).map(([f, l]) => `${t(l)} ${num(v[f])}`).join(', ')}`}
                      style={{ paddingVertical: space.sm, gap: 4 }}>
                      <Row gap={6}><PlatformLogo platform={v.platform} size={14} /><Txt small bold numberOfLines={1} style={{ flex: 1 }}>{v.account_name}</Txt></Row>
                      <Row gap={12} wrap>
                        {videoFields([v.platform]).map(([f, l]) => <Txt key={f} small muted>{t(l)} <Txt small bold>{num(v[f])}</Txt></Txt>)}
                      </Row>
                    </View>
                  </View>
                ))}
              </Card>
            ) : null}
          </View>

          {d.caption || shown[0]?.published_at ? (
            <View style={{ gap: 6 }}>
              <Txt size={18} bold accessibilityRole="header">{t('Légende')}</Txt>
              {d.caption ? <Txt selectable>{d.caption}</Txt> : null}
              <Txt small muted>{shown[0]?.published_at ? t('Publiée le {date}', { date: fmtDate(shown[0].published_at) }) : ''}{d.post_id ? ` · ${t('depuis Chapote')}` : ''}</Txt>
            </View>
          ) : null}

          {FEATURES.comments ? <SectionHead title={t('Commentaires · {scope}', { scope: scopeLabel })} action={t('Tous')} onAction={() => openHref(router, '/comments', false)} /> : null}
        </>
      ) : null}
    </View>
  )

  return (
    <List
      style={{ flex: 1, backgroundColor: c.bg }}
      data={data}
      keyExtractor={x => String(x.id)}
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" automaticallyAdjustKeyboardInsets
      contentContainerStyle={{ padding: space.lg, paddingBottom: 48, width: '100%', maxWidth: 820, alignSelf: 'center' }}
      onEndReached={pages.more} onEndReachedThreshold={0.6}
      refreshControl={<RefreshControl refreshing={sheet.loading && !!d} onRefresh={() => { sheet.reload(); setChanged({}); pages.reload() }} tintColor={c.muted} />}
      renderItem={({ item, index }) => (
        <>
          <commentsPart.Card c={item} canEdit={canEdit} drafts={drafts} onChanged={n => setChanged(m => ({ ...m, [item.id]: n }))} />
          <CellDivider last={index === data.length - 1} />
        </>
      )}
      ListHeaderComponent={header}
      ListEmptyComponent={
        !d ? undefined
          : !pages.items ? <View style={{ gap: space.md }}><Skeleton h={70} n={2} /></View>
          : <Empty title={t('Pas de commentaire relevé')} icon="comment">
              {shown.some(v => v.comments) ? t('Les commentaires de cette vidéo apparaîtront ici dès que la plateforme permet à Chapote de les lire.') : t('Aucun commentaire pour l’instant.')}

            </Empty>
      }
      ListFooterComponent={pages.busy ? <View style={{ paddingTop: space.md }}><Skeleton h={70} /></View>
        : pages.error ? <Msg kind="err">{pages.error}</Msg> : undefined}
    />
  )
}
